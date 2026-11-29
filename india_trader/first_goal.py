"""First-Goal scorecard: progress toward the 60-session proof-of-edge bar.

This encodes the Algobani company first goal:
  Prove ≥1 strategy is profitable in live paper over ≥60 real consecutive
  sessions, with:
    - net P&L (after fees+taxes) ≥ 0 across the window
    - ≥60% of sessions in GREEN or FLAT (Phase 11 classifier)
    - max drawdown ≤ configured weekly hard stop
    - OOS performance within ±30% of backtest expected band

Pure counting over a list of per-day verdict dicts (as produced by
india_trader.performance_targets.classify_day or deploy.daily_goal_check).
No market calls; safe to run on an empty session list.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List

from india_trader import performance_targets as pt

TARGET_SESSIONS = 60
MIN_GREEN_PLUS_FLAT_PCT = 60.0  # ≥60% sessions must be GREEN or FLAT
BACKTEST_EXPECTED_DAILY = pt.BANDS_15K["day"].expected  # Rs 75
OOS_TOLERANCE_PCT = 30.0                               # ±30% of backtest expected


@dataclass
class Scorecard:
    sessions_counted: int
    target_sessions: int = TARGET_SESSIONS
    green: int = 0
    flat: int = 0
    red: int = 0
    stop_hit: int = 0
    no_data: int = 0
    net_pnl: float = 0.0
    max_drawdown: float = 0.0
    oos_vs_backtest_pct: float | None = None  # how close live avg is to backtest avg
    bar_met: bool = False
    bar_detail: List[str] = field(default_factory=list)

    @property
    def sessions_remaining(self) -> int:
        return max(0, self.target_sessions - self.sessions_counted)

    @property
    def green_flat_pct(self) -> float:
        return round(100 * (self.green + self.flat) / self.sessions_counted, 1) \
            if self.sessions_counted else 0.0


def score(sessions: List[dict], weekly_hard_stop: float | None = None) -> Scorecard:
    """sessions: list of dicts shaped like deploy.daily_goal_check.check() output.
    Only non-NO_DATA sessions count toward the 60-session target.
    """
    counted = [s for s in sessions if s.get("verdict") not in (pt.NO_DATA, None)]
    sc = Scorecard(sessions_counted=len(counted))
    equity = 0.0
    peak = 0.0
    for s in counted:
        v = s.get("verdict")
        pnl = s.get("net_pnl") or 0.0
        if v == pt.GREEN:    sc.green += 1
        elif v == pt.FLAT:   sc.flat += 1
        elif v == pt.RED:    sc.red += 1
        elif v == pt.STOP_HIT: sc.stop_hit += 1
        else:                sc.no_data += 1
        sc.net_pnl += pnl
        equity += pnl
        peak = max(peak, equity)
        sc.max_drawdown = max(sc.max_drawdown, peak - equity)
    sc.net_pnl = round(sc.net_pnl, 2)
    sc.max_drawdown = round(sc.max_drawdown, 2)

    if sc.sessions_counted and BACKTEST_EXPECTED_DAILY:
        live_avg = sc.net_pnl / sc.sessions_counted
        sc.oos_vs_backtest_pct = round(
            100 * (live_avg - BACKTEST_EXPECTED_DAILY) / abs(BACKTEST_EXPECTED_DAILY), 1)

    # Check each bar explicitly so the detail lists the exact failing condition.
    bars = []
    if sc.sessions_counted < sc.target_sessions:
        bars.append(f"sessions<{sc.target_sessions} ({sc.sessions_counted}/{sc.target_sessions})")
    if sc.net_pnl < 0:
        bars.append(f"net_pnl<0 (₹{sc.net_pnl:+.0f})")
    if sc.green_flat_pct < MIN_GREEN_PLUS_FLAT_PCT:
        bars.append(f"green+flat<{MIN_GREEN_PLUS_FLAT_PCT}% ({sc.green_flat_pct}%)")
    if weekly_hard_stop is not None and sc.max_drawdown > abs(weekly_hard_stop):
        bars.append(f"drawdown>₹{abs(weekly_hard_stop):.0f} (₹{sc.max_drawdown:.0f})")
    if sc.oos_vs_backtest_pct is not None and abs(sc.oos_vs_backtest_pct) > OOS_TOLERANCE_PCT:
        bars.append(f"OOS vs backtest beyond ±{OOS_TOLERANCE_PCT}% ({sc.oos_vs_backtest_pct:+.1f}%)")

    sc.bar_detail = bars
    sc.bar_met = not bars
    return sc


def report(sc: Scorecard) -> str:
    """Human-readable one-block summary for the owner / monthly review."""
    lines = [
        f"First Goal: {sc.sessions_counted}/{sc.target_sessions} sessions "
        f"({sc.sessions_remaining} to go)",
        f"  mix: {sc.green} GREEN · {sc.flat} FLAT · {sc.red} RED · {sc.stop_hit} STOP",
        f"  net P&L: ₹{sc.net_pnl:+.0f}  ·  max drawdown: ₹{sc.max_drawdown:.0f}",
        f"  GREEN+FLAT: {sc.green_flat_pct}% (need ≥{MIN_GREEN_PLUS_FLAT_PCT}%)",
    ]
    if sc.oos_vs_backtest_pct is not None:
        lines.append(f"  OOS vs backtest: {sc.oos_vs_backtest_pct:+.1f}% "
                     f"(tolerance ±{OOS_TOLERANCE_PCT}%)")
    if sc.bar_met:
        lines.append("  Status: ✅ FIRST GOAL MET — Phase A exit criterion satisfied")
    else:
        lines.append("  Status: ⏳ IN PROGRESS")
        for b in sc.bar_detail:
            lines.append(f"    · bar not met: {b}")
    return "\n".join(lines)
