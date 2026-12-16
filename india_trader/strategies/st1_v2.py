"""S12 — ST1-v2: selective trend-momentum scalper on 1-minute NIFTY bars.

Decoded from NextEra ST1 tick data (16 Dec 2026) and then made selective:
  * Direction: CE only when close > session TWAP and EMA9 > EMA21 (1-min);
    PE only when both are below.
  * Entry: 1-minute close-to-close move >= 30 NIFTY pts in the trend
    direction, bar start between 09:20 and 12:45 IST.
  * Skip if NIFTY is already > 120 pts from the day open in that direction.
  * One trade per day (enforced over the whole day's bars, so a restarted
    session cannot add a second trade).
  * Exits are premium based in the engine: target +60, stop -45 (RiskParams).

5-year research (2022-2026, Black-Scholes greeks, 1 lot): PF 1.13-1.18,
+Rs 47-62k, positive every year; with a 12:15 flat: PF 1.16, +Rs 52k.
Real option prices Nov 2025 - Oct 2026: PF 1.17-1.20, +Rs 10-11k.
Paper only; never places orders.
"""
from __future__ import annotations

from typing import List, Sequence

from .common import LONG, OPEN, SHORT, SignalEvent, hhmm

NAME = "S12_st1_v2"


def signals(bars: Sequence, momentum_pts: float = 30.0, max_extension_pts: float = 120.0,
            window_start: str = "0920", window_end: str = "1245",
            max_trades: int = 1) -> List[SignalEvent]:
    bars = sorted(bars, key=lambda b: b.time)
    if len(bars) < 6:
        return []
    w0, w1 = hhmm(window_start), hhmm(window_end)
    day_open = bars[0].open
    out: List[SignalEvent] = []
    total = 0.0
    e9 = e21 = bars[0].close
    for i, b in enumerate(bars):
        c = b.close
        total += c
        if i:
            e9 += 0.2 * (c - e9)
            e21 += (2.0 / 22.0) * (c - e21)
        if i < 5 or len(out) >= max_trades:
            continue
        if not (w0 <= b.time.time() < w1):
            continue
        twap = total / (i + 1)
        if c > twap and e9 > e21:
            side = LONG
        elif c < twap and e9 < e21:
            side = SHORT
        else:
            continue
        if side * (c - bars[i - 1].close) < momentum_pts:
            continue
        if side * (c - day_open) > max_extension_pts:
            continue
        out.append(SignalEvent(b.time.isoformat(), OPEN, side, c, "TREND_MOMENTUM", NAME))
    return out
