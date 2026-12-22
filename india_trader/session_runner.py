"""Unified single-process session runner for Algobani paper trading.

Replaces the 11-process bash orchestration (run_paper_session.sh) with one
Python process using threads:

    python -m india_trader.session_runner

Architecture:
    Main Thread     — orchestrates startup, shutdown, signal handling
    DataHub Thread  — single Upstox connection, fetches candles for all markets
    Strategy Loop   — runs in main thread: on each new bar set, runs all S1-S10
    Publisher Thread — retries native transactional outbox -> authenticated D1

Benefits over bash orchestration:
    - Single Upstox API connection (was 6+ duplicate connections)
    - No duplicate strategy execution (S8/S9 ran twice before)
    - No PID management or zombie processes
    - Instant data delivery to monitor app (was 5-min timer)
    - SQLite WAL storage (concurrent reads, single writer)
    - Graceful shutdown on SIGTERM/SIGINT

Standing rules (NEVER override):
    - PAPER ONLY. No live orders. No fabricated prices/fills/results.
    - All 9+ strategies ON by default. Never disable unless owner says so.
    - 1 lot per trade. Each strategy uses its native R:R ratio.
    - No secrets in source.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import signal
import sqlite3
import sys
import time
import uuid
import urllib.parse
from pathlib import Path
from dataclasses import asdict
from typing import Optional

from india_trader.core import IST, env_time
from india_trader.db import AlgobaniDB
from india_trader.data_hub import MarketDataHub
from india_trader.live_publisher import LivePublisher
from india_trader.strategies.paper_exec import OptionQuote, PaperExecutionEngine, RiskParams
from india_trader.strategies.common import LONG
from india_trader.strategies.suite_runner import ONE_MINUTE, SuiteRunner, resolve_enabled
from india_trader.strategies import reversal_1000
from india_trader.upstox import INDICES, UpstoxError, UpstoxReader, load_today_master, select_atm, sync_instruments

# ---- Configuration (matches suite_live_sidecar.py) ----
MARKETS = ("NIFTY", "SENSEX", "BANKNIFTY")
# The data hub returns only today's closed 5-min bars. The old gate (21 bars)
# meant no 5-min strategy ran before 11:00 and S11 (10:00) could never fire.
# Detectors already handle short bar lists (5-yr replay, 17 Dec 2026).
MIN_5M_BARS = 2

RISK = {
    "S1_orb":                  RiskParams(30, 70, 4, 65, "NFO", trail_start=25, trail_step=15),
    "S2_supertrend_sma":       RiskParams(30, 50, 5, 65, "NFO", trail_start=20, trail_step=18),
    "S3_utbot_macd":           RiskParams(30, 50, 4, 65, "NFO", trail_start=20, trail_step=18),
    "S4_buffer_breakout":      RiskParams(30, 60, 4, 65, "NFO", trail_start=25, trail_step=15),
    "S5_sma_rsi":              RiskParams(30, 50, 4, 65, "NFO", trail_start=20, trail_step=18),
    "S6_equity_rsima_scanner": RiskParams(30, 50, 1, 65, "NFO", trail_start=25, trail_step=20),
    "S7_reversal_v1":          RiskParams(30, 60, 3, 65, "NFO", trail_start=20, trail_step=12),
    # 17 Dec 2026: no trailing (5-yr replay NIFTY PF 1.04 -> 1.20; SENSEX unchanged).
    "S8_ema9_ema15_v2":        RiskParams(30, 60, 4, 65, "NFO"),
    "S9_three_candle_v2":      RiskParams(30, 60, 2, 65, "NFO", trail_start=20, trail_step=12),
    "S10_st1_approx":          RiskParams(25, 50, 6, 65, "NFO", trail_start=15, trail_step=10),
    # S11 exits on an INDEX stop emitted by the detector (or flat time); the wide
    # premium SL/TP here are a catastrophe guard only, matching the research.
    "S11_nifty_1000_reversal": RiskParams(200, 1000, 1, 65, "NFO"),
    # S12 research exits: +60 / -45 premium points, one trade per day.
    "S12_st1_v2":              RiskParams(45, 60, 1, 65, "NFO"),
}

LOSS_RULES = {
    "S1_orb":                  {"max_consec": 4, "cooldown_bars": 2},
    "S2_supertrend_sma":       {"max_consec": 3, "cooldown_bars": 3},
    "S3_utbot_macd":           {"max_consec": 3, "cooldown_bars": 3},
    "S4_buffer_breakout":      {"max_consec": 3, "cooldown_bars": 3},
    "S5_sma_rsi":              {"max_consec": 3, "cooldown_bars": 3},
    "S6_equity_rsima_scanner": {"max_consec": 2, "cooldown_bars": 0},
    "S7_reversal_v1":          {"max_consec": 3, "cooldown_bars": 2},
    "S8_ema9_ema15_v2":        {"max_consec": 3, "cooldown_bars": 2},
    "S9_three_candle_v2":      {"max_consec": 2, "cooldown_bars": 3},
    "S10_st1_approx":          {"max_consec": 3, "cooldown_bars": 8},
    "S11_nifty_1000_reversal": {"max_consec": 1, "cooldown_bars": 0},
    "S12_st1_v2":              {"max_consec": 1, "cooldown_bars": 0},
}
# Mid-day restarts (afternoon job) must not open the morning's old signals late.
MAX_SIGNAL_AGE = dt.timedelta(minutes=15)

# Legacy JSONL output dir (backward compat with monitor_feed.py)
JOURNAL_DIR = Path("trader/strategy_suite_live")

# CF Worker for manual exit polling
CF_WORKER_BASE = "https://algobani-monitor-api.ambani5204.workers.dev"


class LiveUpstoxProvider:
    """Adapts UpstoxReader to PaperExecutionEngine's provider interface."""

    def __init__(self, api: UpstoxReader, records, today: dt.date):
        self.api = api
        self.records = records
        self.today = today
        self._keys = {}

    def atm(self, underlying, side, price, now):
        want = "BUY" if side == LONG else "SELL"
        try:
            c = select_atm(self.records, underlying, want, float(price), self.today)
            q = self.api.full_quote(c["instrument_key"])
        except (UpstoxError, KeyError, ValueError):
            return None
        lot = int(c["lot_size"])
        if (lot <= 0 or abs((now - q.timestamp).total_seconds()) > 20
                or q.bid <= 0 or q.ask <= 0
                or q.ask_qty < lot or q.bid_qty < lot):
            return None
        self._keys[c["symbol"]] = c["instrument_key"]
        return OptionQuote(c["symbol"], q.bid, q.ask, c["exchange"], lot_size=lot)

    def quote(self, symbol, now):
        key = self._keys.get(symbol)
        if not key:
            return None
        try:
            q = self.api.full_quote(key)
        except (UpstoxError, KeyError, ValueError):
            return None
        if (abs((now - q.timestamp).total_seconds()) > 20
                or q.bid <= 0 or q.ask <= 0):
            return None
        return OptionQuote(symbol, q.bid, q.ask, symbol.split(":")[0])


def _poll_exit_requests():
    """Fetch pending manual exit requests from CF KV."""
    import urllib.request as _req
    try:
        req = _req.Request(f"{CF_WORKER_BASE}/exits", method="GET")
        with _req.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read())
            return data.get("exits", [])
    except Exception:
        return []


def _clear_exit_request(key: str):
    """Delete a processed exit request from CF KV."""
    import urllib.request as _req
    try:
        encoded = urllib.parse.quote(key, safe="")
        req = _req.Request(f"{CF_WORKER_BASE}/exit/{encoded}", method="DELETE")
        _req.urlopen(req, timeout=5)
    except Exception:
        pass


def paper_capital() -> float:
    """Paper-session default matches the baseline; invalid/unbounded values refuse."""
    try:
        capital = float(os.environ.get("ALGOBANI_CAPITAL_INR", "50000"))
    except (ValueError, TypeError):
        raise ValueError("PAPER_CAPITAL_INVALID: finite positive capital required") from None
    if not math.isfinite(capital) or capital <= 0:
        raise ValueError("PAPER_CAPITAL_INVALID: finite positive capital required")
    return capital


class SessionRunner:
    """Unified session runner — single process, multi-threaded."""

    def __init__(self):
        self._stop = False
        self.engine_instance_id = uuid.uuid4().hex
        self.db: Optional[AlgobaniDB] = None
        self.hub: Optional[MarketDataHub] = None
        self.publisher: Optional[LivePublisher] = None
        self.engine: Optional[PaperExecutionEngine] = None
        self.suite: Optional[SuiteRunner] = None
        self.suite_1m: Optional[SuiteRunner] = None
        self._api = None
        self.session_id: Optional[int] = None
        self._journal_file = None
        self.canonical_source_path = Path("trader/algobani.db")
        self._session_status = "RUNNING"

    def run(self):
        """Main entry point."""
        signal.signal(signal.SIGTERM, self._handle_signal)
        signal.signal(signal.SIGINT, self._handle_signal)

        now = dt.datetime.now(IST)
        print(f"[session-runner] Starting at {now.strftime('%H:%M:%S')} IST", flush=True)

        # Gate checks
        if now.weekday() > 4:
            print("[session-runner] Weekend — no session", flush=True)
            return
        if now.time() >= dt.time(15, 30):
            print("[session-runner] Past market close — no session", flush=True)
            return
        if not os.environ.get("UPSTOX_ACCESS_TOKEN"):
            raise RuntimeError("Missing read-only Upstox token")

        # Initialize components
        self._init_components(now)

        try:
            self._run_session(now)
        finally:
            self._shutdown(now)

    def _check_startup_admission(self):
        blockers = self.db.startup_blockers()
        if not blockers:
            return
        # A hard kill (taskkill /f, power loss) leaves the session row RUNNING
        # forever, which wedges every later session until someone edits the
        # database by hand. Retire such a row automatically, but only when it
        # is genuinely an orphan with nothing to reconcile:
        #   * dated before today  - a row dated today may belong to a process
        #     that is still live, and two concurrent sessions must never run;
        #   * carrying no trades  - the moment a prior session holds trade rows,
        #     reconciliation is a human decision and startup stays blocked.
        # Integrity is untouched: every identity check in startup_blockers()
        # still runs, and a session with trades still blocks exactly as before.
        import logging
        log = logging.getLogger("session-runner")
        today = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).strftime("%Y-%m-%d")
        healed = False
        for b in blockers:
            sid, date = b.get("session_id"), b.get("date")
            if b.get("reason") != "UNFINISHED_SESSION" or sid is None or not date or date >= today:
                continue
            try:
                if self.db.get_trades(sid):
                    continue  # has trades: a person must reconcile this one
            except Exception:
                continue  # cannot prove it is clean, so leave it blocking
            now_str = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).strftime("%H:%M:%S")
            self.db.end_session(sid, now_str, status="STOPPED")
            log.warning("Retired orphan session %s (date=%s, no trades) → STOPPED", sid, date)
            healed = True
        if healed:
            blockers = self.db.startup_blockers()
        if blockers:
            raise RuntimeError("RECONCILIATION_REQUIRED: prior sessions block paper startup")

    def _check_original_source_admission(self):
        """A fresh spool cannot bypass any original orphan/open/schema issue."""
        source = self.canonical_source_path
        if not source.exists() or source.resolve() == self.db.path.resolve():
            return
        try:
            with AlgobaniDB(source, read_only=True) as prior:
                prior._check_engine_schema()
                if prior.startup_blockers():
                    raise RuntimeError("RECONCILIATION_REQUIRED")
        except (RuntimeError, sqlite3.DatabaseError):
            raise RuntimeError("ENGINE_SOURCE_RECONCILIATION_REQUIRED: separate spool does not clear original sessions/schema") from None

    def _init_components(self, now: dt.datetime):
        """Initialize all components."""
        today = now.date()
        date_str = today.isoformat()

        # 1. Database
        # An operator must explicitly name a separate admitted engine store.
        # With no configuration, the original DB schema/admission guard remains.
        engine_path = os.environ.get("ALGOBANI_ENGINE_DB_PATH")
        self.db = AlgobaniDB(engine_path) if engine_path else AlgobaniDB()
        try:
            self._check_startup_admission()
            self._check_original_source_admission()
            capital = paper_capital()
            self.publisher = LivePublisher(outbox=self.db.engine_outbox, session_date=date_str)
        except Exception:
            self.db.close()
            raise
        print("[session-runner] SQLite database ready (WAL mode)", flush=True)

        # 2. Upstox API + instruments (auto-sync if missing or stale)
        api = UpstoxReader()
        inst_path = "trader/upstox_instruments.json"
        try:
            records = load_today_master(inst_path, today)
        except UpstoxError:
            print("[session-runner] Instrument master missing/stale — downloading...", flush=True)
            info = sync_instruments(inst_path, today)
            print(f"[session-runner] Downloaded {info['records']} instruments for {info['date']}", flush=True)
            records = load_today_master(inst_path, today)
        print(f"[session-runner] Upstox connected, {len(records)} instruments loaded", flush=True)

        # 3. Strategy configuration
        enabled = resolve_enabled(os.environ.get("ALGOBANI_ENABLE_STRATEGIES", "ALL"))
        self._api = api
        if reversal_1000.NAME in enabled:
            self._load_daily_history(api, today)

        # 4. Paper execution engine
        provider = LiveUpstoxProvider(api, records, today)
        self.engine = PaperExecutionEngine(provider, capital_inr=capital)

        # Apply loss rules
        for strat, rules in LOSS_RULES.items():
            for market in MARKETS:
                self.engine.set_rules(
                    strat, market,
                    max_consecutive_losses=rules["max_consec"],
                    cooldown_bars_after_sl=rules["cooldown_bars"],
                    bar_seconds=60 if strat in ONE_MINUTE else 300,
                )

        # 5. Suite runners: 5-minute bars for most strategies, 1-minute for ONE_MINUTE
        self.suite = SuiteRunner(self.engine, [s for s in enabled if s not in ONE_MINUTE], RISK,
                                 max_signal_age=MAX_SIGNAL_AGE)
        one_min = [s for s in enabled if s in ONE_MINUTE]
        self.suite_1m = SuiteRunner(self.engine, one_min, RISK, max_signal_age=MAX_SIGNAL_AGE) if one_min else None
        print(f"[session-runner] {len(enabled)} strategies enabled: {', '.join(enabled)}", flush=True)

        # 6. Start session in DB
        self.session_id = self.db.start_session(
            date_str, now.isoformat(), enabled,
            str(capital) if capital > 0 else "UNCAPPED_PAPER_RESEARCH",
        )

        # 7. Legacy JSONL journal (backward compat with monitor_feed.py)
        JOURNAL_DIR.mkdir(parents=True, exist_ok=True)
        journal_path = JOURNAL_DIR / f"{date_str}.jsonl"
        if journal_path.exists():
            print(f"[session-runner] WARNING: Journal {journal_path} already exists, appending", flush=True)
            self._journal_file = journal_path.open("a")
        else:
            self._journal_file = journal_path.open("x")

        # Wire journal to engine for real-time event streaming
        self.engine._live_journal = self._journal_file
        # Append-only trade ledger — one file per day, never overwritten
        LEDGER_DIR = Path("trader/trade_ledger")
        LEDGER_DIR.mkdir(parents=True, exist_ok=True)
        self.engine.set_ledger(LEDGER_DIR / f"{date_str}.jsonl")
        self._write_journal({
            "event": "SESSION_START",
            "session": "strategy_suite",
            "runner": "unified_session_runner",
            "engine_instance_id": self.engine_instance_id,
            "session_id": self.session_id,
            "market": "BOTH",
            "capital": capital if capital > 0 else "UNCAPPED_PAPER_RESEARCH",
            "mode": "PAPER_ONLY_NO_ORDERS",
            "enabled": enabled,
            "signal_observation_version": 1,
            "timestamp": now.isoformat(),
        })

        # 8. Data hub (single Upstox connection)
        self.hub = MarketDataHub(api, self.db, self.session_id, MARKETS, poll_interval=15.0)

        self._install_engine_audit()
        self.publisher.heartbeat = self._heartbeat

    def _heartbeat(self):
        now = dt.datetime.now(IST)
        health = self.hub.health_snapshot(now)
        phase = ("STOPPED" if self._session_status != "RUNNING" else
                 "DATA_UNAVAILABLE" if not health["data_healthy"] else
                 "WARMING_UP" if health["warming_up"] else "SCANNING")
        # The ingest contract accepts last_candle_at with exactly NIFTY and
        # SENSEX (D1 holds one column for each). MARKETS also carries BANKNIFTY
        # since CHG-0169, and passing health_snapshot's map straight through
        # added a third key, so every heartbeat was rejected as
        # INVALID_CANDLE_TIMES and the error was swallowed into a counter.
        # BANKNIFTY still trades; it simply has no column to report into.
        candles = health["last_candle_at"] or {}
        return {"schema_version": 1, "paper_only": True,
                "engine_instance_id": self.engine_instance_id, "session_id": str(self.session_id),
                "session_date": now.date().isoformat(), "observed_at": now.isoformat(),
                "status": self._session_status, "phase": phase,
                "last_candle_at": {m: candles.get(m) for m in ("NIFTY", "SENSEX")},
                "data_healthy": health["data_healthy"]}

    def _install_engine_audit(self):
        """Connect audit sinks without allowing notification failures to abort exits."""
        original_record = self.engine._record
        def _record_and_publish(**row):
            row.setdefault("session_id", self.session_id)
            row.setdefault("engine_instance_id", self.engine_instance_id)
            original_record(**row)
            self._persist_engine_audit(row)
            if row.get("action") in ("OPEN", "CLOSE", "SL_UPDATE"):
                try:
                    self.publisher.notify("trade_" + row["action"])
                except Exception as exc:
                    self.engine.persistence_unsafe = True
                    self._write_journal({"event": "PUBLISH_NOTIFY_ERROR",
                                         "timestamp": row.get("ts"),
                                         "trade_id": row.get("trade_id"),
                                         "error_type": type(exc).__name__})
        self.engine._record = _record_and_publish

    def _persist_engine_audit(self, row: dict) -> bool:
        """Keep stop changes in audit; persistence errors block entries, not exits."""
        action = row.get("action", "")
        try:
            if action in ("OPEN", "CLOSE", "SL_UPDATE"):
                self.db.record_engine_observation(self.session_id, row)
            elif action in ("OPEN_BLOCKED", "OPEN_SKIPPED"):
                allowed = ("strategy", "action", "symbol", "exchange", "side",
                           "entry_premium", "exit_premium", "qty", "sl", "tp",
                           "exit_type", "gross_pnl", "fees", "net_pnl", "reason",
                           "signal_time", "trade_id", "entry_time", "engine_instance_id")
                self.db.record_trade(self.session_id,
                    **{k: v for k, v in row.items() if k in allowed and v is not None},
                    ts=row["ts"], market=row.get("underlying", ""))
            return True
        except Exception as exc:
            self.engine.persistence_unsafe = True
            self._write_journal({"event": "PERSISTENCE_ERROR", "operation": action,
                                 "error_type": type(exc).__name__, "timestamp": row.get("ts"),
                                 "trade_id": row.get("trade_id"), "session_id": self.session_id})
            return False

    def _run_session(self, start_now: dt.datetime):
        """Main trading loop."""
        end_time = env_time("PAPER_SESSION_END", dt.time(15, 30))
        flat_time = env_time("PAPER_FLAT_BY", dt.time(15, 25))

        # Start background threads
        self.hub.start()
        self.publisher.start()
        print(f"[session-runner] Data hub and publisher started. "
              f"Session ends at {end_time.strftime('%H:%M')}, flat by {flat_time.strftime('%H:%M')}",
              flush=True)

        last_bar_times = {}

        while not self._stop and dt.datetime.now(IST).time() < end_time:
            now = dt.datetime.now(IST)

            # Process each market's new bars
            for market in MARKETS:
                bars = self.hub.bars(market)
                if len(bars) < MIN_5M_BARS:
                    continue

                latest = bars[-1].time
                if last_bar_times.get(market) == latest:
                    continue
                last_bar_times[market] = latest

                # Log scan event
                self._write_journal({
                    "event": "STRATEGY_SCAN",
                    "market": market,
                    "bars_count": len(bars),
                    "latest_bar": latest.isoformat(),
                    "timestamp": now.isoformat(),
                })

                # Run all strategies on this market's bars
                self.suite.step(market, bars, now)

            if self.suite_1m is not None:
                self._step_one_minute(now)

            # Poll for manual exit requests from monitor app
            self._poll_manual_exits(now)

            # Check for flat time
            if now.time() >= flat_time:
                print(f"[session-runner] Flat time reached ({flat_time.strftime('%H:%M')}), closing all positions", flush=True)
                self.suite.close_all(now)
                if self.suite_1m is not None:
                    self.suite_1m.close_all(now)
                self.publisher.notify("flat_time")
                break

            # Wait for new data or timeout
            self.hub.wait_for_data(timeout=15.0)

    def _load_daily_history(self, api, today: dt.date):
        """S11 needs ~135 prior daily bars for its volatility regime. Read-only;
        on failure S11 simply emits nothing (fails closed, never guesses)."""
        for market in MARKETS:
            try:
                rows = api.daily_index_candles(INDICES[market], today - dt.timedelta(days=330),
                                               today - dt.timedelta(days=1))
                reversal_1000.set_daily_history(market, rows)
                print(f"[session-runner] S11 daily history: {len(rows)} {market} days", flush=True)
            except (UpstoxError, OSError, ValueError) as exc:
                print(f"[session-runner] S11 daily history unavailable for {market} ({type(exc).__name__}); "
                      f"S11 inactive there today", flush=True)

    def _step_one_minute(self, now: dt.datetime):
        """Feed closed 1-minute NIFTY bars to the ONE_MINUTE strategies (S12)."""
        try:
            raw = self._api.candles(INDICES["NIFTY"], minutes=1)
        except UpstoxError:
            return
        bars = sorted((b for b in raw if b.time.date() == now.date()
                       and b.time + dt.timedelta(minutes=1) <= now), key=lambda b: b.time)
        if len(bars) < 6 or getattr(self, "_last_1m", None) == bars[-1].time:
            return
        self._last_1m = bars[-1].time
        self.suite_1m.step("NIFTY", bars, now)

    def _poll_manual_exits(self, now: dt.datetime):
        """Poll CF KV for manual exit requests from the monitor app."""
        try:
            for ereq in _poll_exit_requests():
                strat = ereq.get("strategy", "")
                sym = ereq.get("symbol", "")
                kv_key = ereq.get("key", "")
                if self.engine.manual_exit(strat, sym, now):
                    self._write_journal({
                        "event": "MANUAL_EXIT",
                        "strategy": strat,
                        "symbol": sym,
                        "timestamp": now.isoformat(),
                    })
                    self.publisher.notify("manual_exit")
                if kv_key:
                    _clear_exit_request(kv_key)
        except Exception as exc:
            self._write_journal({
                "event": "EXIT_POLL_ERROR",
                "error": str(exc),
                "timestamp": now.isoformat(),
            })

    def _shutdown(self, start_now: dt.datetime):
        """Clean shutdown of all components."""
        now = dt.datetime.now(IST)
        print(f"[session-runner] Shutting down at {now.strftime('%H:%M:%S')} IST", flush=True)

        unresolved = [asdict(book.position) for book in self.engine.books.values()
                      if book.position is not None]
        status = "RECOVERY_REQUIRED" if unresolved or self.engine.persistence_unsafe else "COMPLETE"
        self._session_status = status
        for position in unresolved:
            self._write_journal({"event": "UNRESOLVED_POSITION", **position,
                                 "timestamp": now.isoformat(), "session_id": self.session_id,
                                 "engine_instance_id": self.engine_instance_id,
                                 "status": "RECOVERY_REQUIRED"})
        # Write session summary
        summary = {
            "opens": sum(1 for a in self.engine.audit if a.get("action") == "OPEN"),
            "closes": sum(1 for a in self.engine.audit if a.get("action") == "CLOSE"),
        }
        self._write_journal({
            "event": "SESSION_SUMMARY",
            "session": "strategy_suite",
            "runner": "unified_session_runner",
            "market": "BOTH",
            "status": status,
            "summary": {**summary, "open_positions": unresolved},
            "session_end_ist": now.strftime("%H:%M"),
            "timestamp": now.isoformat(),
        })

        # Final publish
        if self.publisher:
            self.publisher.notify("session_end")
            self.publisher.stop()

        # Stop data hub
        if self.hub:
            self.hub.stop()

        # Close JSONL journal
        if self._journal_file:
            self._journal_file.close()

        # Update session in DB
        if self.db and self.session_id:
            self.db.end_session(self.session_id, now.isoformat(), status)
            self.db.close()

        print(f"[session-runner] Session stopped ({status}). "
              f"Opens: {summary['opens']}, Closes: {summary['closes']}", flush=True)

    def _build_monitor_feed(self) -> dict:
        """Build the data.json feed for the monitor app.

        Uses the existing monitor_feed.build() for backward compatibility,
        reading from the JSONL journal that the engine streams to.
        """
        try:
            from deploy.monitor_feed import build
            from deploy.strategy_coverage import coverage

            journal_dirs = [str(JOURNAL_DIR)]
            # Also include legacy dirs if they exist
            for d in ["trader/paper_upstox", "trader/three_candle_live",
                       "trader/ema9_ema15_live"]:
                if Path(d).exists():
                    journal_dirs.append(d)

            session_date = dt.datetime.now(IST).date().isoformat()
            feed = build(journal_dirs, session_date, public=True)
            feed["strategy_coverage"] = coverage(session_date, main_feed=feed)
            feed["runner"] = "unified_session_runner"
            return feed
        except Exception as exc:
            print(f"[session-runner] feed build error: {exc}", flush=True)
            return None

    def _write_journal(self, event: dict):
        """Write event to JSONL journal (backward compat)."""
        if self._journal_file:
            try:
                self._journal_file.write(json.dumps(event, default=str) + "\n")
                self._journal_file.flush()
            except (OSError, ValueError):
                pass

    def _handle_signal(self, signum, frame):
        """Handle SIGTERM/SIGINT gracefully."""
        print(f"[session-runner] Received signal {signum}, stopping...", flush=True)
        self._stop = True


def main():
    from india_trader.engine_lock import paper_engine_lock
    with paper_engine_lock():
        runner = SessionRunner()
        runner.run()


if __name__ == "__main__":
    main()
