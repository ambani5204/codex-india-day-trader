"""Compute the running First-Goal scorecard from all paper-session journals.

Walks `trader/paper_upstox/` (and any sidecar journals passed in), aggregates
each session into a classified day verdict via deploy.daily_goal_check +
india_trader.performance_targets, scores against the First Goal bar, and writes
a markdown report. Safe on empty data (0/60 sessions).

Intended to run weekly (Friday) and monthly (end-of-month) after post-market.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path

from deploy import monitor_feed
from india_trader import first_goal, performance_targets as pt


def _session_dates(journal_dirs: list[Path]) -> list[dt.date]:
    dates = set()
    for jd in journal_dirs:
        if not jd.exists():
            continue
        for p in jd.glob("*.jsonl"):
            # journals named like 2026-11-30_NIFTY_<...>.jsonl or 2026-11-30.jsonl
            head = p.stem[:10]
            try:
                dates.add(dt.date.fromisoformat(head))
            except ValueError:
                continue
    return sorted(dates)


def _classify_one_day(journal_dirs: list[str], day: dt.date, capital: float) -> dict:
    payload = monitor_feed.build(journal_dirs, day.isoformat())
    d = payload.get("day") or {}
    net = d.get("net_pnl")
    trades = d.get("trades") or 0
    if payload.get("status") == "NO_SESSION":
        return {"date": day.isoformat(), **pt.classify_day(None)}
    return {"date": day.isoformat(),
            **pt.classify_day(net, trades=trades, capital=capital)}


def build(journal_dir: str | list[str] = "trader/paper_upstox",
          capital: float = 15000.0) -> dict:
    dirs_str = [journal_dir] if isinstance(journal_dir, str) else list(journal_dir)
    dirs_path = [Path(d) for d in dirs_str]
    sessions = []
    for day in _session_dates(dirs_path):
        sessions.append(_classify_one_day(dirs_str, day, capital))
    sc = first_goal.score(sessions,
                          weekly_hard_stop=pt.BANDS_15K["week"].hard_stop)
    return {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "capital": capital,
        "scorecard": sc.__dict__,
        "sessions": sessions,
        "report": first_goal.report(sc),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--journal-dir", nargs="+", default=["trader/paper_upstox"])
    ap.add_argument("--out", default="trader/first_goal_report.md")
    ap.add_argument("--json-out", default="trader/first_goal_report.json")
    ap.add_argument("--capital", type=float, default=15000.0)
    a = ap.parse_args()
    r = build(a.journal_dir, capital=a.capital)
    Path(a.json_out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.json_out).write_text(json.dumps(r, indent=2))
    md = ["# Algobani First-Goal scorecard",
          f"Generated: {r['generated_at']}  ·  Capital: ₹{r['capital']:.0f}",
          "",
          "```",
          r["report"],
          "```",
          "",
          "## Session log",
          "| Date | Verdict | Net P&L | Trades |",
          "|---|---|---:|---:|"]
    for s in r["sessions"]:
        md.append(f"| {s['date']} | {s['verdict']} | "
                  f"₹{(s.get('net_pnl') or 0):+.0f} | {s.get('trades', 0)} |")
    if not r["sessions"]:
        md.append("| — | NO_DATA | — | — |")
    Path(a.out).write_text("\n".join(md) + "\n")
    print(r["report"])


if __name__ == "__main__":
    main()
