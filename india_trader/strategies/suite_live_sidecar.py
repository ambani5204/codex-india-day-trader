"""Live PAPER sidecar that runs the whole implemented strategy suite (S1–S10).

Owner mandate: run all strategies always (paper). This is the live wiring for
SuiteRunner. It is ENV-GATED: it only runs when RUN_STRATEGY_SUITE=1, so it does
NOT touch the Monday two-job validation unless explicitly switched on. Isolated
journal (trader/strategy_suite_live/<date>.jsonl); never submits broker orders.

The pure routing is tested in tests/test_suite_runner.py. This file is the thin,
offline-untestable Upstox glue (real candles + ATM selection + fresh quotes).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time
import urllib.parse
from pathlib import Path

from india_trader.core import IST, env_time
from india_trader.strategies.paper_exec import OptionQuote, PaperExecutionEngine, RiskParams
from india_trader.strategies.common import LONG
from india_trader.strategies.suite_runner import ONE_MINUTE, SuiteRunner, resolve_enabled
from india_trader.upstox import INDICES, UpstoxError, UpstoxReader, load_today_master, select_atm

OUT = Path("trader/strategy_suite_live")

# ---- Manual exit request polling (CF KV) ----
CF_WORKER_BASE = "https://algobani-monitor-api.ambani5204.workers.dev"


def _poll_exit_requests():
    """Fetch pending manual exit requests from CF KV. Returns list of dicts."""
    import urllib.request
    import urllib.error
    try:
        req = urllib.request.Request(f"{CF_WORKER_BASE}/exits", method="GET")
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read())
            return data.get("exits", [])
    except Exception:
        return []


def _clear_exit_request(key: str):
    """Delete a processed exit request from CF KV."""
    import urllib.request
    import urllib.error
    try:
        encoded = urllib.parse.quote(key, safe="")
        req = urllib.request.Request(
            f"{CF_WORKER_BASE}/exit/{encoded}", method="DELETE")
        urllib.request.urlopen(req, timeout=5)
    except Exception:
        pass
MARKETS = ("NIFTY", "SENSEX")
# Conservative defaults mirroring the Dhansetu-mapped client settings.
RISK = {
    # All 7 detectors need a RiskParams, or SuiteRunner.step() hits KeyError when
    # a strategy's signal reaches the engine. (Fixed CHG-20261201-1230.)
    # ORB trade cap lifted 3→4 to match Dhansetu client_trade_settings (1 Dec).
    # Trailing SL params: trail_start = premium profit (pts) to arm trailing,
    # trail_step = pts behind high watermark for the ratcheting stop.
    # Principle: trail_start ≈ SL so you lock in once you've recovered risk;
    # trail_step < SL to keep the trailing stop tighter than the initial stop.
    # Trend strategies (S2,S3,S5,S8) get wider trail_step to ride trends;
    # breakout strategies (S1,S4,S10) get medium trail_step;
    # reversal/setup (S7,S9) get tight trail_step.
    "S1_orb":                  RiskParams(30, 70, 4, 65, "NFO",
                                          trail_start=25, trail_step=15),    # breakout: arm at 25, trail 15 behind
    "S2_supertrend_sma":       RiskParams(30, 50, 5, 65, "NFO",
                                          trail_start=20, trail_step=18),    # trend: wider step to ride
    "S3_utbot_macd":           RiskParams(30, 50, 4, 65, "NFO",
                                          trail_start=20, trail_step=18),    # trend: wider step
    "S4_buffer_breakout":      RiskParams(30, 60, 4, 65, "NFO",
                                          trail_start=25, trail_step=15),    # breakout: medium trail
    "S5_sma_rsi":              RiskParams(30, 50, 4, 65, "NFO",
                                          trail_start=20, trail_step=18),    # trend: wider step
    "S6_equity_rsima_scanner": RiskParams(30, 50, 1, 65, "NFO",
                                          trail_start=25, trail_step=20),    # daily: widest trail
    "S7_reversal_v1":          RiskParams(30, 60, 3, 65, "NFO",
                                          trail_start=25, trail_step=15),    # 29 Dec: 5-yr replay, small gain
    "S8_ema9_ema15_v2":        RiskParams(30, 60, 4, 65, "NFO",
                                          trail_start=20, trail_step=18),    # trend: wider step
    "S9_three_candle_v2":      RiskParams(30, 60, 2, 65, "NFO",
                                          trail_start=20, trail_step=12),    # setup: tighter trail
    "S10_st1_approx":          RiskParams(25, 50, 6, 65, "NFO",
                                          trail_start=25, trail_step=15),    # 29 Dec: 5-yr replay, small gain
    "S11_nifty_1000_reversal": RiskParams(200, 1000, 1, 65, "NFO"),   # index-stop exit in detector
    "S12_st1_v2":              RiskParams(45, 60, 1, 65, "NFO"),      # +60 / -45 premium, 1/day
}

# Dhansetu 1-Dec-2026 lesson: 5 of 6 real trades were whipsaw losers.
# Pause a strategy after 3 losers in a row, and block fresh entries for 3 bars
# (15 min) after any SL. Applies per (strategy, market). Trend strategies get
# the stricter cap; ORB (intrabar breakouts) keeps the cooldown but a higher
# consec cap since legitimate ORB re-entries can look like losers in a row.
LOSS_RULES = {
    "S1_orb":                  {"max_consec": 4, "cooldown_bars": 2},
    "S2_supertrend_sma":       {"max_consec": 3, "cooldown_bars": 3},
    "S3_utbot_macd":           {"max_consec": 3, "cooldown_bars": 3},
    "S4_buffer_breakout":      {"max_consec": 3, "cooldown_bars": 3},
    "S5_sma_rsi":              {"max_consec": 3, "cooldown_bars": 3},
    "S6_equity_rsima_scanner": {"max_consec": 2, "cooldown_bars": 0},  # daily cadence
    "S7_reversal_v1":          {"max_consec": 3, "cooldown_bars": 2},
    "S8_ema9_ema15_v2":        {"max_consec": 3, "cooldown_bars": 2},
    "S9_three_candle_v2":      {"max_consec": 2, "cooldown_bars": 3},  # rare setup; strict cap
    "S10_st1_approx":          {"max_consec": 3, "cooldown_bars": 8},  # 1-min bars; built-in cooldown
    "S11_nifty_1000_reversal": {"max_consec": 1, "cooldown_bars": 0},
    "S12_st1_v2":              {"max_consec": 1, "cooldown_bars": 0},
}


class LiveUpstoxProvider:
    """Adapts UpstoxReader to PaperExecutionEngine's provider interface."""

    def __init__(self, api: UpstoxReader, records, today: dt.date):
        self.api, self.records, self.today = api, records, today
        self._keys = {}   # symbol -> instrument_key, for re-quoting

    def atm(self, underlying, side, price, now):
        want = "BUY" if side == LONG else "SELL"
        try:
            c = select_atm(self.records, underlying, want, float(price), self.today)
            q = self.api.full_quote(c["instrument_key"])
        except (UpstoxError, KeyError, ValueError):
            return None
        lot = int(c['lot_size'])
        if lot <= 0 or abs((now - q.timestamp).total_seconds()) > 20 or q.bid <= 0 or q.ask <= 0 or q.ask_qty < lot or q.bid_qty < lot:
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
        if abs((now - q.timestamp).total_seconds()) > 20 or q.bid <= 0 or q.ask <= 0:
            return None
        return OptionQuote(symbol, q.bid, q.ask, symbol.split(":")[0])


def run():
    if os.environ.get("RUN_STRATEGY_SUITE") != "1":
        print("strategy suite disabled (set RUN_STRATEGY_SUITE=1 to enable)")
        return
    now = dt.datetime.now(IST)
    if now.weekday() > 4 or now.time() >= dt.time(14, 45):
        print("outside market-day startup")
        return
    if not os.environ.get("UPSTOX_ACCESS_TOKEN"):
        raise RuntimeError("Missing read-only Upstox token")
    api = UpstoxReader()
    records = load_today_master("trader/upstox_instruments.json", now.date())
    enabled = resolve_enabled(os.environ.get("ALGOBANI_ENABLE_STRATEGIES", "ALL"))
    # Legacy sidecar only has 5-minute bars: 1-minute strategies run in session_runner.
    enabled = [s for s in enabled if s not in ONE_MINUTE]
    if os.environ.get("ALGOBANI_EXCLUDE_DEDICATED") == "1":
        enabled = [s for s in enabled if s not in ("S8_ema9_ema15_v2", "S9_three_candle_v2")]
    # Capital gate: OFF by default for paper research — owner's rule, so no
    # strategy is ever blocked from firing its signal during the 60-session
    # proof window (CHG-20261201-1200). Opt in for real-money runs by setting
    # ALGOBANI_CAPITAL_INR > 0; then PaperExecutionEngine enforces a shared
    # pool and OPEN_BLOCKS over-commitments with reason=INSUFFICIENT_CAPITAL.
    capital = float(os.environ.get("ALGOBANI_CAPITAL_INR", "0"))
    engine = PaperExecutionEngine(LiveUpstoxProvider(api, records, now.date()),
                                  capital_inr=capital)
    # Apply Dhansetu-lesson rules per (strategy, market).
    for strat, rules in LOSS_RULES.items():
        for market in MARKETS:
            engine.set_rules(strat, market,
                             max_consecutive_losses=rules["max_consec"],
                             cooldown_bars_after_sl=rules["cooldown_bars"],
                             bar_seconds=300)
    suite = SuiteRunner(engine, enabled, RISK)
    OUT.mkdir(parents=True, exist_ok=True)
    journal = OUT / (str(now.date()) + ".jsonl")
    if journal.exists():
        raise RuntimeError("Duplicate suite journal; refusing to restart")
    end = env_time("PAPER_SESSION_END", dt.time(15, 30))
    flat = env_time("PAPER_FLAT_BY", dt.time(15, 25))
    last = {}
    with journal.open("x") as f:
        engine._live_journal = f  # stream events for real-time Firestore updates
        f.write(json.dumps({"event": "SESSION_START", "session": "strategy_suite",
                            "market": "BOTH",
                            "capital": capital if capital > 0 else "UNCAPPED_PAPER_RESEARCH",
                            "mode": "PAPER_ONLY_NO_ORDERS",
                            "enabled": enabled, "signal_observation_version": 1, "timestamp": now.isoformat()}) + "\n")
        f.flush()
        while dt.datetime.now(IST).time() < end:
            now = dt.datetime.now(IST)
            for market in MARKETS:
                try:
                    raw = api.candles(INDICES[market])
                except UpstoxError:
                    f.write(json.dumps({"event":"DATA_ERROR","market":market,"timestamp":now.isoformat()})+"\n"); f.flush()
                    continue
                bars = sorted((b for b in raw if b.time.date() == now.date()
                               and b.time + dt.timedelta(minutes=5) <= now), key=lambda b: b.time)
                if len(bars) < 21 or last.get(market) == bars[-1].time:
                    continue
                last[market] = bars[-1].time
                f.write(json.dumps({"event":"STRATEGY_SCAN","market":market,"timestamp":now.isoformat()})+"\n"); f.flush()
                suite.step(market, bars, now)
            # Poll CF KV for manual exit requests from the monitor app.
            try:
                for ereq in _poll_exit_requests():
                    strat = ereq.get("strategy", "")
                    sym = ereq.get("symbol", "")
                    kv_key = ereq.get("key", "")
                    if engine.manual_exit(strat, sym, now):
                        f.write(json.dumps({"event": "MANUAL_EXIT", "strategy": strat,
                                            "symbol": sym, "timestamp": now.isoformat()}) + "\n")
                        f.flush()
                    if kv_key:
                        _clear_exit_request(kv_key)
            except Exception as exc:
                f.write(json.dumps({"event": "EXIT_POLL_ERROR",
                                    "error": str(exc),
                                    "timestamp": now.isoformat()}) + "\n")
                f.flush()
            if now.time() >= flat:
                suite.close_all(now)
                break
            time.sleep(20)
        # Audit events already streamed in real-time via _live_journal;
        # only write the summary.
        f.write(json.dumps({"event": "SESSION_SUMMARY", "session": "strategy_suite",
                            "market": "BOTH", "status": "COMPLETE",
                            "summary": {"opens": sum(1 for a in engine.audit if a["action"] == "OPEN"),
                                        "closes": sum(1 for a in engine.audit if a["action"] == "CLOSE")},
                            "session_end_ist": end.strftime("%H:%M"),
                            "timestamp": dt.datetime.now(IST).isoformat()}) + "\n")
        f.flush()


if __name__ == "__main__":
    run()
