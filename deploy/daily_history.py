"""Per-day performance archive for the monitor app's date-range KPIs.

Builds ``daily_history.json`` — one record per trading day with the KPIs the
app needs to aggregate over any selected date range: net P&L, trades, win/loss
counts, gross profit/loss, and a per-strategy breakdown. Max-drawdown, profit
factor, best/worst day etc. are derived CLIENT-SIDE from this per-day series.

PAPER ONLY — reports exactly what the journals contain; never invents trades,
prices or results. Reuses deploy.monitor_feed.build so counts stay consistent
with the live feed.

Schema:
{
  "generated_at": "...",
  "days": [
    {"date","net_pnl","trades","wins","losses","win_rate",
     "gross_profit","gross_loss",
     "strategies":[{"name","trades","wins","pnl","win_rate"}]},
    ...
  ]
}
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
from collections import defaultdict
from pathlib import Path

from deploy.monitor_feed import (build, execution_metadata, report_events, _REPORT_METADATA,
                                 _finite_json, _has_nonfinite)

_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")

# Canonical strategy names: map every legacy/variant name to the official S1-S9
# so the monitor app never shows duplicates.
_CANONICAL = {
    "OPENING_RANGE_BREAKOUT": "S1_orb",
    "OPENING_RANGE_TRANSITION": "S1_orb",
    "OPENING_RANGE_TRAP": "S1_orb",
    "EMA_8_21_CROSS": "S8_ema9_ema15_v2",    # old EMA strategy, succeeded by S8
    "EMA9_EMA15_20DEG_85BODY": "S8_ema9_ema15_v2",
    "EMA9_EMA15": "S8_ema9_ema15_v2",
    "MEAN_REVERSION": "S7_reversal_v1",        # old reversal, succeeded by S7
    "THREE_CANDLE_TOP_DOWN_V2": "S9_three_candle_v2",
}


def _norm(name: str) -> str:
    """Map legacy/variant strategy names to canonical S1-S9 names."""
    return _CANONICAL.get(name, name)


def _dates_in(journal_dir: str | list[str]):
    """Distinct trading dates present as journal-file prefixes."""
    dirs = [journal_dir] if isinstance(journal_dir, str) else list(journal_dir)
    dates = set()
    for jd in dirs:
        d = Path(jd)
        if not d.exists():
            continue
        for f in d.glob("*.jsonl"):
            m = _DATE_RE.match(f.name)
            if m:
                dates.add(m.group(1))
    return sorted(dates)


def _pct(w, n):
    return f"{round(100 * w / n)}%" if n else "—"


def day_record(journal_dir: str, date: str, *, report_evidence_paths=None) -> dict:
    """One per-day KPI record derived from that date's journals."""
    d = build(journal_dir, date, all_trade_history=True, report_evidence_paths=report_evidence_paths)
    rows = d.get("history", []) or []   # [time, strat, symbol, in, out, reason, pnl]
    wins = losses = 0
    gross_profit = gross_loss = 0.0
    per_strat = defaultdict(lambda: {"trades": 0, "wins": 0, "pnl": 0.0})
    for r in rows:
        strat = _norm(r[1]) if len(r) > 1 else "?"
        # Also normalize the strategy name in the trade row itself
        if len(r) > 1:
            r[1] = strat
        pnl = r[6] if len(r) > 6 else None
        s = per_strat[strat]
        s["trades"] += 1
        if isinstance(pnl, (int, float)):
            s["pnl"] += pnl
            if pnl > 0:
                wins += 1
                gross_profit += pnl
                s["wins"] += 1
            elif pnl < 0:
                losses += 1
                gross_loss += abs(pnl)
    strategies = [
        {"name": k, "trades": v["trades"], "wins": v["wins"],
         "pnl": round(v["pnl"], 2), "win_rate": _pct(v["wins"], v["trades"])}
        for k, v in sorted(per_strat.items())
    ]
    day = d.get("day", {})
    unresolved = [{"strategy": p.get("strategy"), "symbol": p.get("symbol"),
                   "entry": p.get("entry"), "time": p.get("time"), "qty": p.get("qty"),
                   "sl": p.get("sl"), "tp": p.get("tp")}
                  for p in d.get("open_positions", [])]
    record = {
        "date": date,
        "net_pnl": day.get("net_pnl", round(gross_profit - gross_loss, 2)),
        "trades": day.get("trades", len(rows)),
        "wins": wins,
        "losses": losses,
        "win_rate": _pct(wins, wins + losses),
        "gross_profit": round(gross_profit, 2),
        "gross_loss": round(gross_loss, 2),
        "strategies": strategies,
        # Per-trade rows for the Excel export (same 10-field schema as the live
        # feed): [exit_time, strat, symbol, entry_px, exit_px, reason, pnl,
        # entry_time, qty, status].
        "trades_detail": rows,
        "unresolved_positions": unresolved,
        "opened_trades": len(rows) + len(unresolved),
    }
    for key in (*_REPORT_METADATA, "report_events", "report_day", "report_status", "report_source_status"):
        if key in d:
            record[key] = d[key]
    return _finite_json(record)


def validate_history(value):
    """Reject unknown/corrupt snapshots instead of treating them as empty."""
    if not isinstance(value, dict) or not isinstance(value.get("days"), list):
        raise ValueError("HISTORY_INVALID: days must be a list")
    dates = set()
    for day in value["days"]:
        if not isinstance(day, dict):
            raise ValueError("HISTORY_INVALID: day must be an object")
        if _has_nonfinite(day):
            raise ValueError("HISTORY_INVALID: nonfinite numeric evidence")
        date = day.get("date")
        try:
            if dt.date.fromisoformat(date).isoformat() != date:
                raise ValueError()
        except (ValueError, TypeError):
            raise ValueError("HISTORY_INVALID: invalid session date") from None
        count = day.get("trades")
        if type(count) is not int or count < 0 or date in dates:
            raise ValueError("HISTORY_INVALID: duplicate date or invalid trade count")
        dates.add(date)
        pnl = day.get("net_pnl")
        if pnl is not None and (type(pnl) not in (int, float) or not math.isfinite(pnl)):
            raise ValueError("HISTORY_INVALID: invalid net P&L")
    return value


def _merge_day(previous, fresh):
    """Union proven identities and replay exact evidence; counts never choose a winner."""
    if previous.get("date") != fresh.get("date"):
        raise ValueError("HISTORY_SCOPE_INVALID: reconciliation required for differing dates")
    old_events, new_events = previous.get("report_events"), fresh.get("report_events")
    if not isinstance(old_events, list) or not isinstance(new_events, list):
        # An old count or aggregate cannot establish execution coverage.
        details = previous.get("trades_detail")
        if (isinstance(details, list) and len(details) == previous.get("trades")
                and all(key in fresh and fresh[key] == value for key, value in previous.items())):
            return fresh
        raise ValueError("HISTORY_COVERAGE_UNKNOWN: reconciliation required for legacy day")
    if report_events(old_events) != old_events or report_events(new_events) != new_events:
        raise ValueError("HISTORY_EVIDENCE_INVALID: reconciliation required")
    for record, events in ((previous, old_events), (fresh, new_events)):
        scope = record.get("report_scope")
        if (not isinstance(scope, dict) or scope.get("kind") != "DAY"
                or scope.get("date") != record["date"]):
            raise ValueError("HISTORY_SCOPE_INVALID: reconciliation required for day scope")
        checked = execution_metadata(events, record["date"], record.get("report_source_status", "RUNNING"),
                                     source_exists=record.get("report_status") != "NO_SESSION")
        if (record.get("report_schema_version") != 2
                or scope != checked["report_scope"]
                or record.get("trade_records") != checked["trade_records"]
                or record.get("report_day") != checked["report_day"]):
            raise ValueError("HISTORY_EVIDENCE_COVERAGE: reconciliation required")
    def fingerprint(row):
        identified = isinstance(row.get("trade_id"), str) and bool(row["trade_id"].strip())
        return json.dumps({k:v for k,v in row.items() if k != "_source_id" or not identified}, sort_keys=True)
    old_keys, new_keys = {fingerprint(e) for e in old_events}, {fingerprint(e) for e in new_events}
    for events, other in ((old_events, new_keys), (new_events, old_keys)):
        for row in events:
            if not (isinstance(row.get("trade_id"), str) and row["trade_id"].strip()) and fingerprint(row) not in other:
                raise ValueError("HISTORY_COVERAGE_UNKNOWN: reconciliation required for missing identities")
    combined, seen = [], set()
    for row in old_events + new_events:
        key = fingerprint(row)
        if key not in seen:
            combined.append(row)
            seen.add(key)
    source_reasons = {reason for record in (previous, fresh)
                      for reason in record.get("reconciliation", {}).get("reasons", [])
                      if isinstance(reason, str) and "SOURCE" in reason}
    metadata = execution_metadata(combined, fresh["date"], fresh.get("report_source_status", "RUNNING"),
                                  source_reasons=source_reasons)
    records = metadata["trade_records"]
    closed = [r for r in records if r["recorded_close"]]
    known = [r["net_pnl"] for r in closed if r["net_pnl"] is not None]
    complete = len(known) == len(closed)
    strategies = defaultdict(list)
    for r in closed:
        strategies[_norm(r["strategy"] or "Unknown")].append(r["net_pnl"])
    result = dict(fresh)
    result.update(metadata)
    result.update(net_pnl=metadata["report_day"]["net_pnl"], trades=len(closed),
                  wins=sum(p > 0 for p in known), losses=sum(p < 0 for p in known),
                  win_rate=_pct(sum(p > 0 for p in known), len(known)) if complete else "—",
                  gross_profit=round(sum(p for p in known if p > 0), 2) if complete else None,
                  gross_loss=round(-sum(p for p in known if p < 0), 2) if complete else None,
                  opened_trades=len(records))
    from india_trader.trade_read_model import _short
    result["trades_detail"] = [[_short(r["exit_at"]), _norm(r["strategy"] or "Unknown"), r["symbol"],
        r["entry_price"], r["exit_price"], r["exit_reason"], r["net_pnl"], _short(r["entry_at"]),
        r["quantity"], r["status"]] for r in closed]
    result["unresolved_positions"] = [{"trade_id":r["trade_id"], "strategy":r["strategy"],
        "symbol":r["symbol"], "entry":r["entry_price"], "time":_short(r["entry_at"]),
        "qty":r["quantity"], "sl":r["current_stop_loss"], "tp":r["target"], "status":r["status"]}
        for r in records if not r["recorded_close"]]
    result["strategies"] = [{"name":name, "trades":len(values),
        "wins":sum(v is not None and v > 0 for v in values),
        "pnl":round(sum(values), 2) if all(v is not None for v in values) else None,
        "win_rate":_pct(sum(v is not None and v > 0 for v in values),len(values))
            if all(v is not None for v in values) else "—"}
        for name, values in sorted(strategies.items())]
    return _finite_json(result)


def build_history(journal_dir: str, existing_path: str | Path | None = None, *,
                  report_evidence_paths=None) -> dict:
    """Append-only per-day archive. Loads existing history first, then merges
    new days from journals. Old days are NEVER dropped — only updated if
    journals for that date still exist (fresher data wins)."""
    # 1. Load existing history
    existing_days: dict[str, dict] = {}  # date → record
    if existing_path:
        ep = Path(existing_path)
        if ep.exists():
            old = validate_history(json.loads(ep.read_text(encoding="utf-8")))
            for d in old["days"]:
                existing_days[d["date"]] = d

    # 2. Build fresh records from whatever journals are present now
    for date in _dates_in(journal_dir):
        rec = (day_record(journal_dir, date, report_evidence_paths=report_evidence_paths)
               if report_evidence_paths is not None else day_record(journal_dir, date))
        previous = existing_days.get(date)
        if previous:
            rec = _merge_day(previous, rec)
        if rec["trades"] or rec["net_pnl"] or rec["unresolved_positions"] or rec.get("trade_records"):
            existing_days[date] = rec  # update/add

    # 3. Merge: all days sorted by date, old ones preserved
    days = [existing_days[d] for d in sorted(existing_days)]
    return {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "days": days,
    }


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--journal-dir", nargs="+", default=["trader/paper_upstox"])
    ap.add_argument("--out", default="daily_history.json")
    a = ap.parse_args()
    # Pass existing file so old days are preserved (append-only)
    data = build_history(a.journal_dir, existing_path=a.out)
    Path(a.out).write_text(json.dumps(data, indent=2))
    print(f"wrote {a.out}: {len(data['days'])} day(s)")


if __name__ == "__main__":
    main()
