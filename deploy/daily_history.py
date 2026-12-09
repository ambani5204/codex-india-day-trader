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
import re
from collections import defaultdict
from pathlib import Path

from deploy.monitor_feed import build

_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")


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


def day_record(journal_dir: str, date: str) -> dict:
    """One per-day KPI record derived from that date's journals."""
    d = build(journal_dir, date, all_trade_history=True)
    rows = d.get("history", []) or []   # [time, strat, symbol, in, out, reason, pnl]
    wins = losses = 0
    gross_profit = gross_loss = 0.0
    per_strat = defaultdict(lambda: {"trades": 0, "wins": 0, "pnl": 0.0})
    for r in rows:
        strat = r[1] if len(r) > 1 else "?"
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
    return {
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


def build_history(journal_dir: str) -> dict:
    """Full per-day archive across every date present in journal_dir."""
    days = []
    for date in _dates_in(journal_dir):
        rec = day_record(journal_dir, date)
        # Keep days that actually had a session (trades or a recorded net).
        if rec["trades"] or rec["net_pnl"] or rec["unresolved_positions"]:
            days.append(rec)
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
    data = build_history(a.journal_dir)
    Path(a.out).write_text(json.dumps(data, indent=2))
    print(f"wrote {a.out}: {len(data['days'])} day(s)")


if __name__ == "__main__":
    main()
