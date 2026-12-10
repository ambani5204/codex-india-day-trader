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
import hashlib
import json
import math
from pathlib import Path
from typing import Iterable
from deploy.journal_identity import phase, reduce_events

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
        result = float(v)
        return result if not isinstance(v, bool) and math.isfinite(result) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _has_nonfinite(value):
    if type(value) is float:
        return not math.isfinite(value)
    if isinstance(value, dict):
        return any(_has_nonfinite(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return any(_has_nonfinite(v) for v in value)
    return False


def _finite_json(value):
    """Return JSON-safe values without changing original evidence or inventing zero."""
    if type(value) is float and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: _finite_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_finite_json(v) for v in value]
    return value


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


# Only execution evidence needed by the pure projection may survive in feeds.
_REPORT_FIELDS = frozenset("""event action trade_id session session_id engine_instance_id
strategy underlying market symbol mode side timestamp ts time buy_time entry_time open_time
signal_id event_sequence buy_price entry_premium entry_price price avg_price sell_price
exit_premium exit_price quantity qty net_pnl net_pnl_inr Total total gross_pnl
options_charges reason exit_type sl stop stop_price tp target target_price
old_sl new_sl identity_source receipt_digest _conflict _source_numeric_invalid _source_id""".split())
_REPORT_METADATA = ("report_schema_version", "report_revision", "report_scope",
                    "trade_records", "reconciliation", "report_digest", "summary_basis")


def report_events(events):
    """Copy scalar allowlisted execution evidence; never publish raw journal blobs."""
    result = []
    for original in events:
        if not isinstance(original, dict) or phase(original) not in ("OPEN", "CLOSE", "SL_UPDATE"):
            continue
        row = {key: value for key, value in original.items() if key in _REPORT_FIELDS
               and (value is None or type(value) in (str, int, float, bool))}
        fee = original.get("fees")
        if type(fee) in (int, float) or (fee is None and "fees" in original):
            row["fees"] = fee
        elif isinstance(fee, dict) and "total" in fee and (fee["total"] is None or type(fee["total"]) in (int, float)):
            row["fees"] = {"total": fee["total"]}
        if _has_nonfinite(row):
            row = _finite_json(row)
            row.update(_conflict=True, _source_numeric_invalid=True)
        result.append(row)
    return result


def execution_metadata(events, date, status="RUNNING", source_exists=True, source_errors=False,
                       source_reasons=()):
    """Pure journal projection: no DB construction, connections or writes."""
    from india_trader.trade_read_model import project
    safe = report_events(events)
    session_ids = sorted({row["session_id"] for row in safe
                          if type(row.get("session_id")) is int})
    sessions = ([{"id": sid, "status": status} for sid in session_ids]
                if session_ids else [{"status": status}] if source_exists else [])
    report = project(safe, sessions,
                     {"kind": "DAY", "date": date, "session_ids": session_ids}, len(safe))
    numeric_invalid = _has_nonfinite(report) or any(row.get("_source_numeric_invalid") for row in safe)
    report = _finite_json(report)
    metadata = {key: report[key] for key in _REPORT_METADATA}
    metadata.update(report_events=safe, report_day=report["day"], report_status=report["status"],
                    report_source_status=status)
    warnings = {reason for reason in source_reasons if isinstance(reason, str)}
    if source_errors or numeric_invalid:
        warnings.add("INVALID_SOURCE_RECORDS")
    if numeric_invalid:
        warnings.add("NONFINITE_SOURCE_VALUES")
    if safe and any(type(row.get("session_id")) is not int for row in safe):
        warnings.add("SESSION_COVERAGE_UNCONFIRMED")
    if warnings:
        rec = metadata["reconciliation"]
        rec["reasons"] = sorted(set(rec["reasons"]) | warnings)
        if rec["status"] != "CONFLICT":
            rec["status"] = "REQUIRED"
        metadata["report_status"] = "RECOVERY_REQUIRED" if source_exists else "NO_SESSION"
    # Include warnings and retained evidence in the metadata integrity digest.
    metadata["report_digest"] = hashlib.sha256(json.dumps(
        {k: v for k, v in metadata.items() if k != "report_digest"},
        sort_keys=True, default=str).encode()).hexdigest()
    return metadata


def _iter_events(paths: Iterable[Path], errors=None, ledger=False):
    for p in paths:
        try:
            lines = p.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError):
            if errors is not None:
                errors.append("UNREADABLE_SOURCE")
            continue
        for index, line in enumerate(lines):
            try:
                e = json.loads(line)
            except (ValueError, TypeError):
                if errors is not None:
                    errors.append("INVALID_SOURCE_RECORD")
                continue
            if ledger and isinstance(e, dict) and e.get("type") in ("OPEN", "CLOSE", "SL_UPDATE"):
                if e["type"] != "SL_UPDATE":
                    continue  # companion fills never supply financial values
                e.update(event="SUITE_AUDIT", action="SL_UPDATE")
            if isinstance(e, dict) and e.get("event"):
                if _has_nonfinite(e) and errors is not None:
                    errors.append("NONFINITE_SOURCE_VALUES")
                # Distinguish directories and rewrites; publish digests only.
                content = hashlib.sha256(line.encode()).hexdigest()
                source = f"{p.resolve()}:{index}:{content}"
                e["_source_id"] = "journal:" + hashlib.sha256(source.encode()).hexdigest()
                yield e
            elif errors is not None:
                errors.append("INVALID_SOURCE_RECORD")


def build(journal_dir: str | list[str], session_date: str | None = None,
          public: bool = False, all_trade_history: bool = False,
          report_evidence_paths: Iterable[str | Path] | None = None) -> dict:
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
    source_errors = []
    raw_events = list(_iter_events(paths, source_errors))
    try:
        events = reduce_events(raw_events)
    except (ValueError, TypeError):
        # Keep the legacy view available; canonical metadata quarantines conflicts.
        events = raw_events
        source_errors.append("CONFLICTING_SOURCE_RECORDS")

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
    def position_key(e, sess):
        return (str(e.get("trade_id")),) if e.get("trade_id") else (
            sess, str(e.get("strategy") or last_signal_strat_by_session.get(sess, "?")),
            e.get("symbol", ""))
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
            open_positions[position_key(e, sess)] = {
                "strategy": strat, "symbol": sym, "trade_id": e.get("trade_id"),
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
            open_positions[position_key(e, sess)] = {
                "strategy": strat, "symbol": sym, "trade_id": e.get("trade_id"),
                "entry": _first(e, ENTRY_PX_FIELDS, ""),
                "sl": _first(e, ("sl", "stop"), ""), "tp": _first(e, ("tp", "target"), ""),
                "qty": _first(e, ("qty", "quantity"), ""),
                "time": _short_time(_first(e, ("ts", "timestamp"), "")),
                "status": "OPEN", "ltp": None, "unrealized_pnl": None,
            }
        if ev == "SUITE_AUDIT" and e.get("action") == "SL_UPDATE":
            position = open_positions.get(position_key(e, sess))
            stop = e.get("new_sl")
            if position is not None and type(stop) in (int, float) and math.isfinite(stop):
                previous = position.get("sl")
                if previous in (None, "") or stop >= float(previous):
                    position["sl"] = stop
                    position["trail_armed"] = True
                    position["stop_updated_at"] = e.get("timestamp")
        # Remove from open when closed
        if ev in CLOSED_EVENTS:
            sym = e.get("symbol", "")
            open_positions.pop(position_key(e, sess), None)
        if ev == "SUITE_AUDIT" and e.get("action") == "CLOSE":
            sym = e.get("symbol", "")
            open_positions.pop(position_key(e, sess), None)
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
                           _short_time(_first(e, ("entry_time", "buy_time", "signal_time"), "")),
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
            if sym and type(ltp) in (int, float) and math.isfinite(ltp) and ltp > 0:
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
    if status == "COMPLETE" and (open_positions or
            events[last_summary_idx].get("status") == "RECOVERY_REQUIRED"):
        status = "RECOVERY_REQUIRED"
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
    canonical_events = list(raw_events)
    known_ids = {e["trade_id"] for e in report_events(raw_events)
                 if isinstance(e.get("trade_id"), str) and e["trade_id"].strip()}
    if report_evidence_paths is not None:
        for evidence in _iter_events([Path(p) for p in report_evidence_paths], source_errors, ledger=True):
            identity = evidence.get("trade_id")
            if phase(evidence) == "SL_UPDATE" and isinstance(identity, str) and identity in known_ids:
                canonical_events.append({key: value for key, value in evidence.items() if key in {
                    "event", "action", "trade_id", "session", "session_id", "engine_instance_id",
                    "strategy", "underlying", "market", "symbol", "mode", "side", "timestamp", "ts",
                    "time", "event_sequence", "old_sl", "new_sl", "_source_id", "_conflict"}})
    out.update(execution_metadata(canonical_events, session_date, status,
                                  source_exists=bool(raw_events), source_errors=bool(source_errors)))
    if public:
        # Public feed: per-trade PAPER detail (history + open positions) is
        # published for the monitor app's Trades view, per owner decision
        # (2026-12-03). PAPER ONLY — these rows carry time, strategy, symbol,
        # entry/exit premium, exit reason and P&L. No real orders, no account
        # IDs, no tokens, and no raw per-tick quote journals are ever included.
        # The raw per-signal log stays out (noise); strategy-level counts remain.
        out["signals"] = []
        out["detail_private"] = False
    return _finite_json(out)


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
