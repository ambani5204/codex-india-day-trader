"""Build the Algobani monitor's data.json from paper-session journals.

Reads the day's *.jsonl journals (any sidecar/ledger shape) and emits the JSON
the monitor UI consumes. Tolerant: unknown events are ignored, and a missing
P&L/field never raises. PAPER only — reports what the journals contain, never
invents trades or prices.

Monitor JSON schema (v1):
{
  "generated_at": iso, "session_date": "YYYY-MM-DD",
  "status": "RUNNING|COMPLETE|NO_SESSION",
  "source": "LIVE|SAMPLE",
  "day": {"net_pnl": float, "trades": int, "win_rate": "NN%"},
  "strategies": [{"name","pnl","trades","win"}],
  "signals": [["time","symbol","strike","type","px"]],
  "history": [["time","strategy","symbol","in","out","exit","pnl"]]
}
"""
from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path
from typing import Iterable

CLOSED_EVENTS = {"PAPER_TRADE_CLOSED", "OPTION_PAPER_CLOSED"}
OPEN_EVENTS = {"PAPER_BUY_FILLED", "OPTION_PAPER_OPENED"}
PNL_FIELDS = ("net_pnl_inr", "net_pnl", "Total", "total")
# Per-trade entry/exit premium can arrive under different keys depending on the
# emitter: the suite engine uses entry_premium/exit_premium, the main CE/PE
# worker (paper_sim) uses buy_price/sell_price, the ORB path uses entry_price.
ENTRY_PX_FIELDS = ("entry_premium", "entry_price", "buy_price", "price", "avg_price")
EXIT_PX_FIELDS = ("exit_premium", "exit_price", "sell_price")
SIGNAL_EVENTS = {"INDEX_SIGNAL"}


def _first(d: dict, keys, default=None):
    for k in keys:
        if k in d and d[k] is not None:
            return d[k]
    return default


def _pnl(d: dict):
    v = _first(d, PNL_FIELDS)
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _pnl_components(e: dict):
    """Explicit, internally consistent paper option close amounts only."""
    gross = e.get("gross_pnl")
    net = _first(e, ("net_pnl", "net_pnl_inr"))
    fees = e.get("fees")
    charges = e.get("options_charges", fees.get("total") if isinstance(fees, dict) else fees)
    values = (gross, charges, net)
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool)
               and math.isfinite(v) for v in values):
        return None
    if charges < 0 or abs(gross - charges - net) > 0.011:
        return None
    return values


def _iter_events(paths: Iterable[Path]):
    for p in paths:
        try:
            lines = p.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                e = json.loads(line)
            except (ValueError, TypeError):
                continue
            if isinstance(e, dict) and e.get("event"):
                yield e


def build(journal_dir: str | list[str], session_date: str | None = None,
          public: bool = False, all_trade_history: bool = False) -> dict:
    # Accept a single dir (str) or multiple dirs (list of str).
    dirs = [journal_dir] if isinstance(journal_dir, str) else list(journal_dir)
    session_date = session_date or (dt.date.today().isoformat())
    # Filter journals by the session_date prefix so per-day aggregations
    # (used by deploy.first_goal_report) don't bleed yesterday's trades into
    # today's totals.  Journals are named either "<YYYY-MM-DD>_<market>.jsonl"
    # (paper_upstox) or "<YYYY-MM-DD>.jsonl" (strategy sidecar).  We match any
    # filename that starts with the date string.
    paths: list[Path] = []
    for jd in dirs:
        d = Path(jd)
        if not d.exists():
            continue
        for p in sorted(d.glob("*.jsonl")):
            if p.name.startswith(session_date):
                paths.append(p)
    events = list(_iter_events(paths))

    components = []
    closed = []          # (time, strategy, symbol, entry, exit, reason, pnl)
    signals = []         # [time, symbol, strike, type, px]
    by_strat = {}        # strategy -> [pnl,...]
    # Track open positions: keyed by (session, symbol) → position dict.
    # An OPEN event creates it; a CLOSE event removes it.
    open_positions = {}  # (session, symbol) -> {strategy, symbol, entry, sl, tp, qty, time}
    # Latest live mark per option symbol (from QUOTE_SNAPSHOT the live workers
    # already emit each loop) -> current price, for live open-trade P&L.
    quote_marks = {}     # symbol -> ltp
    # Aggregate-only per-strategy counts for the Signals/Orders tabs.
    # These are SAFE to publish publicly: counts + strategy name + market, no
    # per-trade prices/strikes/order IDs. Give the user a useful view without
    # leaking per-trade detail from a public GitHub repo.
    sig_counts = {}      # strategy -> {"count": int, "markets": set, "last_hhmm": str}
    order_counts = {}    # strategy -> {"opens": int, "closes": int, "blocked": int}
    # Track the most recent per-session signal strategy. When a CLOSED event
    # from the legacy CE/PE worker has no `strategy` field of its own, attribute
    # it to the strategy that fired the signal preceding it in the same session.
    last_signal_strat_by_session = {}  # session -> strategy name
    def _label_legacy(name):
        # Human-readable label for the fallback — "legacy" is confusing in UI.
        if name == "legacy":
            return "Legacy CE/PE worker"
        return name
    for e in events:
        ev = e.get("event")
        sess = e.get("session") or "default"
        if ev in SIGNAL_EVENTS and e.get("strategy"):
            last_signal_strat_by_session[sess] = str(e.get("strategy"))
            s = str(e.get("strategy"))
            row = sig_counts.setdefault(s, {"count": 0, "markets": set(), "last_hhmm": ""})
            row["count"] += 1
            if e.get("market"): row["markets"].add(str(e.get("market")))
            row["last_hhmm"] = _short_time(_first(e, ("time", "timestamp"), ""))[:5]
        if ev in ("STRATEGY_DECISION", "OPEN", "OPTION_PAPER_OPENED"):
            s = str(e.get("strategy") or last_signal_strat_by_session.get(sess, "?"))
            order_counts.setdefault(s, {"opens":0,"closes":0,"blocked":0})["opens"] += 1
        if ev == "STRUCTURE_REJECTED" or ev == "SIGNAL_REJECTED" or ev == "OPEN_BLOCKED":
            s = str(e.get("strategy") or last_signal_strat_by_session.get(sess, "?"))
            order_counts.setdefault(s, {"opens":0,"closes":0,"blocked":0})["blocked"] += 1
        # --- Open position tracking ---
        if ev in OPEN_EVENTS:
            sym = e.get("symbol", "")
            strat = str(e.get("strategy") or last_signal_strat_by_session.get(sess, "?"))
            open_positions[(sess, sym)] = {
                "strategy": strat, "symbol": sym,
                "entry": _first(e, ENTRY_PX_FIELDS, ""),
                "sl": _first(e, ("stop", "sl", "stop_price"), ""),
                "tp": _first(e, ("target", "tp", "target_price"), ""),
                "qty": _first(e, ("quantity", "qty"), ""),
                "time": _short_time(_first(e, ("timestamp", "time"), "")),
                "status": "OPEN", "ltp": None, "unrealized_pnl": None,
            }
        if ev == "SUITE_AUDIT" and e.get("action") == "OPEN":
            sym = e.get("symbol", "")
            strat = str(e.get("strategy", "?"))
            open_positions[(sess, sym)] = {
                "strategy": strat, "symbol": sym,
                "entry": _first(e, ENTRY_PX_FIELDS, ""),
                "sl": _first(e, ("sl", "stop"), ""), "tp": _first(e, ("tp", "target"), ""),
                "qty": _first(e, ("qty", "quantity"), ""),
                "time": _short_time(_first(e, ("ts", "timestamp"), "")),
                "status": "OPEN", "ltp": None, "unrealized_pnl": None,
            }
        # Remove from open when closed
        if ev in CLOSED_EVENTS:
            sym = e.get("symbol", "")
            open_positions.pop((sess, sym), None)
        if ev == "SUITE_AUDIT" and e.get("action") == "CLOSE":
            sym = e.get("symbol", "")
            open_positions.pop((sess, sym), None)
        # --- End open position tracking ---
        if ev in CLOSED_EVENTS or (ev == "SUITE_AUDIT" and e.get("action") == "CLOSE"):
            components.append(_pnl_components(e))
            s = str(e.get("strategy") or last_signal_strat_by_session.get(sess, "?"))
            order_counts.setdefault(s, {"opens":0,"closes":0,"blocked":0})["closes"] += 1
        if ev == "SUITE_AUDIT" and e.get("action") == "CLOSE":
            p = _pnl(e)
            strat = str(e.get("strategy", "?"))
            closed.append((_short_time(e.get("ts", "")), strat, e.get("symbol", ""),
                           _first(e, ENTRY_PX_FIELDS, ""), _first(e, EXIT_PX_FIELDS, ""),
                           e.get("exit_type", e.get("reason", "")), p,
                           _short_time(_first(e, ("signal_time", "entry_time"), "")),
                           _first(e, ("qty", "quantity"), "")))
            by_strat.setdefault(strat, []).append(p)
        elif ev in CLOSED_EVENTS:
            p = _pnl(e)
            raw_strat = _first(e, ("strategy",), None)
            if raw_strat is None:
                raw_strat = last_signal_strat_by_session.get(sess, "legacy")
            strat = _label_legacy(str(raw_strat))
            closed.append((_short_time(_first(e, ("time", "timestamp"), "")), strat,
                           e.get("symbol", ""), _first(e, ENTRY_PX_FIELDS, ""),
                           _first(e, EXIT_PX_FIELDS, ""), e.get("reason", ""), p,
                           _short_time(_first(e, ("buy_time", "signal_time", "entry_time"), "")),
                           _first(e, ("quantity", "qty"), "")))
            by_strat.setdefault(strat, []).append(p)
        elif ev in SIGNAL_EVENTS:
            signals.append([_short_time(_first(e, ("time", "timestamp"), "")),
                            e.get("market", ""), str(e.get("strike", e.get("direction", ""))),
                            e.get("direction", e.get("ordertype", "")),
                            str(_first(e, ("signal_close", "signal_price", "signalprice"), ""))])
        elif ev == "QUOTE_SNAPSHOT":
            sym = e.get("symbol", "")
            ltp = _first(e, ("last", "ltp", "bid"), None)
            if sym and isinstance(ltp, (int, float)) and ltp > 0:
                quote_marks[sym] = ltp   # keep latest (events are chronological)

    # Merge the latest live mark into each open position -> live price + P&L.
    for pos in open_positions.values():
        sym = pos.get("symbol", "")
        ltp = quote_marks.get(sym)
        if ltp is None:   # tolerate exchange-prefix mismatch (e.g. "BFO:...")
            tail = sym.split(":")[-1]
            for k, v in quote_marks.items():
                if k.split(":")[-1] == tail:
                    ltp = v
                    break
        entry = pos.get("entry")
        qty = pos.get("qty")
        if isinstance(ltp, (int, float)) and isinstance(entry, (int, float)) and isinstance(qty, (int, float)):
            pos["ltp"] = round(ltp, 2)
            pos["unrealized_pnl"] = round((ltp - entry) * qty, 2)

    # ── Merge REVERSE-chained trades ──────────────────────────────
    # When a strategy CLOSEs with exit_type=REVERSE it immediately
    # flips direction. The REVERSE close + the next close on the same
    # (strategy, underlying) form one logical "trade group."  We chain
    # consecutive REVERSE exits and merge them with the final non-REVERSE
    # close so the history shows one consolidated row per position cycle:
    #   entry = first leg's entry, exit = last leg's exit,
    #   pnl = sum of all legs, exit_type = final leg's exit type.
    # closed tuple: (exit_time, strat, symbol, entry_px, exit_px,
    #                exit_type, pnl, entry_time, qty)
    def _underlying(sym: str) -> str:
        """NFO:NIFTY_25950_2026-12-15_CE → NIFTY, BFO:SENSEX_84500_... → SENSEX"""
        s = sym.split(":")[-1] if ":" in sym else sym
        return s.split("_")[0] if "_" in s else s

    # Build a dict of pending REVERSE closes keyed by (strategy, underlying).
    # Walk in order: when we see a REVERSE, stash it. When the next trade
    # for that (strategy, underlying) closes, merge the chain.
    pending_reverses: dict[tuple, list] = {}  # key → [legs]
    merged_closed: list = []
    for row in closed:
        key = (row[1], _underlying(row[2]))
        exit_type = str(row[5]).upper()
        if exit_type == "REVERSE":
            pending_reverses.setdefault(key, []).append(row)
        else:
            prev = pending_reverses.pop(key, None)
            if prev:
                # Merge: REVERSE leg(s) + this final close
                chain = prev + [row]
                first = chain[0]
                last = chain[-1]
                total_pnl = sum(c[6] for c in chain if c[6] is not None)
                total_pnl = round(total_pnl, 2) if any(c[6] is not None for c in chain) else None
                merged_closed.append((
                    last[0], first[1], last[2], first[3], last[4],
                    f"{last[5]}({len(chain)})",  # e.g. SL(2)
                    total_pnl, first[7], first[8],
                ))
            else:
                merged_closed.append(row)
    # Flush any trailing REVERSE closes that never got a final close
    for legs in pending_reverses.values():
        merged_closed.extend(legs)
    # Sort by exit_time for consistent ordering
    merged_closed.sort(key=lambda r: r[0])
    closed = merged_closed
    # Rebuild by_strat from merged trades so strategy stats are consistent
    by_strat.clear()
    for c in closed:
        strat = c[1]
        by_strat.setdefault(strat, []).append(c[6])

    # ── Deduplicate closed trades ──────────────────────────────────
    # When journals are restored from overlapping phase archives
    # (morning + full) or the trading engine writes duplicate events,
    # exact-duplicate trade rows can appear. Remove them.
    seen_trades: set[tuple] = set()
    deduped: list = []
    for row in closed:
        key = tuple(str(x) for x in row)
        if key not in seen_trades:
            seen_trades.add(key)
            deduped.append(row)
    if len(deduped) < len(closed):
        closed = deduped
        # Rebuild by_strat after dedup
        by_strat.clear()
        for c in closed:
            strat = c[1]
            by_strat.setdefault(strat, []).append(c[6])

    pnls = [c[6] for c in closed if c[6] is not None]
    wins = [p for p in pnls if p > 0]
    complete_components = bool(components) and all(c is not None for c in components)
    # Status: a split schedule (morning + afternoon) may have a SESSION_SUMMARY
    # from the morning while the afternoon is still RUNNING. Check whether a
    # SESSION_START exists AFTER the last SESSION_SUMMARY — that means a new
    # session picked up and is still going.
    status = "NO_SESSION"
    last_summary_idx = -1
    last_start_idx = -1
    for i, e in enumerate(events):
        if e.get("event") == "SESSION_SUMMARY":
            last_summary_idx = i
        if e.get("event") == "SESSION_START":
            last_start_idx = i
    if last_summary_idx >= 0 and last_start_idx <= last_summary_idx:
        status = "COMPLETE"
    elif events:
        status = "RUNNING"
    # Diagnostic when a COMPLETE session produced zero trades. Honest short
    # reason the UI can show, so 0-trade days don't look like "app is broken".
    zero_reason = None
    if status == "COMPLETE" and not closed:
        summary = next((e for e in reversed(events) if e.get("event") == "SESSION_SUMMARY"), {})
        summ_status = (summary.get("status") or "").upper()
        if any(e.get("event") == "UNRESOLVED_POSITION" for e in events):
            zero_reason = "UNRESOLVED_POSITION"
        elif "FAILED" in summ_status or "INCOMPLETE" in summ_status:
            # Worker reported failure (e.g. token expired, data error, exit code != 0)
            zero_reason = "WORKER_ERROR"
        elif any(e.get("event") in SIGNAL_EVENTS for e in events):
            # Signals were produced but none converted to a filled trade
            zero_reason = "SIGNALS_BLOCKED"
        else:
            # Session ran its full course but no detector fired a signal
            zero_reason = "NO_SIGNAL"

    strategies = []
    for strat, ps in sorted(by_strat.items()):
        good = [x for x in ps if x is not None]
        w = [x for x in good if x > 0]
        strategies.append({
            "name": strat,
            "pnl": round(sum(good), 2),
            "trades": len(ps),
            "win": f"{round(100*len(w)/len(good))}%" if good else "—",
        })

    out = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "session_date": session_date,
        "status": status,
        "source": "LIVE",
        "day": {
            "net_pnl": round(sum(pnls), 2),
            "gross_pnl": round(sum(c[0] for c in components), 2) if complete_components else None,
            "options_charges": round(sum(c[1] for c in components), 2) if complete_components else None,
            "pnl_coverage": sum(c is not None for c in components),
            "trades": len(closed),
            "win_rate": f"{round(100*len(wins)/len(pnls))}%" if pnls else "—",
            "trades_zero_reason": zero_reason,
        },
        "strategies": strategies,
        "signals": signals[-25:],
        "open_positions": list(open_positions.values()),
        # Per-trade rows (backward-compatible 7-field prefix + appended detail):
        # [exit_time, strategy, symbol, entry_px, exit_px, reason, pnl,
        #  entry_time, qty, status]
        "history": [[c[0], c[1], c[2], c[3], c[4], c[5],
                     (round(c[6], 2) if c[6] is not None else None),
                     c[7], c[8], "CLOSED"]
                    for c in (closed if all_trade_history else closed[-60:])],
        # SAFE-to-publish aggregate counts — per strategy only, no per-trade rows.
        # The Signals/Orders tabs consume these in public mode so they are useful
        # (not empty) without ever leaking per-trade detail to the public repo.
        "signals_by_strategy": [
            {"strategy": s, "count": r["count"],
             "markets": sorted(list(r["markets"])),
             "last_hhmm": r["last_hhmm"]}
            for s, r in sorted(sig_counts.items())
        ],
        "orders_by_strategy": [
            {"strategy": s, "opens": r["opens"], "closes": r["closes"], "blocked": r["blocked"]}
            for s, r in sorted(order_counts.items())
        ],
    }
    if public:
        # Public feed: per-trade PAPER detail (history + open positions) is
        # published for the monitor app's Trades view, per owner decision
        # (2026-12-03). PAPER ONLY — these rows carry time, strategy, symbol,
        # entry/exit premium, exit reason and P&L. No real orders, no account
        # IDs, no tokens, and no raw per-tick quote journals are ever included.
        # The raw per-signal log stays out (noise); strategy-level counts remain.
        out["signals"] = []
        out["detail_private"] = False
    return out


def _short_time(ts: str) -> str:
    try:
        return dt.datetime.fromisoformat(str(ts)).strftime("%H:%M")
    except (ValueError, TypeError):
        return str(ts)[:5]


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--journal-dir", nargs="+", default=["trader/paper_upstox"])
    ap.add_argument("--out", default="trader/monitor_data.json")
    ap.add_argument("--date", default=None)
    ap.add_argument("--public", action="store_true", help="aggregate only (no per-trade rows)")
    ap.add_argument("--strategy-report", action="store_true")
    a = ap.parse_args()
    data = build(a.journal_dir, a.date, public=a.public)
    if a.strategy_report:
        from deploy.strategy_coverage import coverage
        data["strategy_coverage"] = coverage(data["session_date"], main_feed=data, include_local=False)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(data, indent=2))
    print(f"wrote {a.out}: status={data['status']} trades={data['day']['trades']} "
          f"net={data['day']['net_pnl']}")


if __name__ == "__main__":
    main()
