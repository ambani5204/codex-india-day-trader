"""S8 — EMA 9/15 crossover with angle + body filter (suite adapter).

Wraps the existing ema9_ema15_live_rules.detect() into the standard
signals(bars) -> List[SignalEvent] interface so the suite runner can
dispatch it alongside S1–S7. PAPER ONLY.
"""
from __future__ import annotations

from typing import List, Sequence

from .common import CLOSE, LONG, OPEN, SHORT, SignalEvent

NAME = "S8_ema9_ema15_v2"


def signals(bars: Sequence, angle_min: float = 20.0, body_min: float = 0.85,
            square_off_ist: str = "1505", no_new_entries_ist: str = "1445") -> List[SignalEvent]:
    """Evaluate the full bar series and emit OPEN/CLOSE events.

    The underlying detect() only looks at the last bar, but in a replay we
    need to walk forward bar-by-bar so the suite runner's incremental
    dispatch (events[start:]) works correctly.
    """
    from india_trader.ema9_ema15_live_rules import detect as _detect
    import datetime as dt

    bars = sorted(bars, key=lambda b: b.time)
    out: List[SignalEvent] = []
    pos = 0  # 0=flat, LONG=1, SHORT=-1
    trades = 0
    max_trades = 4

    sq_off = dt.time(int(square_off_ist[:2]), int(square_off_ist[2:]))
    no_entry = dt.time(int(no_new_entries_ist[:2]), int(no_new_entries_ist[2:]))

    for i in range(21, len(bars) + 1):
        window = bars[:i]
        b = window[-1]
        t = b.time.time()

        # EOD square-off
        if t >= sq_off:
            if pos != 0:
                out.append(SignalEvent(b.time.isoformat(), CLOSE, pos, b.close, "EOD", NAME))
                pos = 0
            continue

        # No new entries late in day
        if t >= no_entry:
            continue

        sig = _detect(window, angle_min=angle_min, body_min=body_min)
        if sig is None:
            continue

        side = LONG if sig.side == 1 else SHORT

        if pos == 0 and trades < max_trades:
            out.append(SignalEvent(b.time.isoformat(), OPEN, side, b.close,
                                  f"EMA_CROSS_ANGLE_{sig.angle:.0f}", NAME))
            pos = side
            trades += 1
        elif pos != 0 and side != pos and trades < max_trades:
            # Reverse: close current, open opposite
            out.append(SignalEvent(b.time.isoformat(), CLOSE, pos, b.close, "REVERSE", NAME))
            out.append(SignalEvent(b.time.isoformat(), OPEN, side, b.close,
                                  f"EMA_CROSS_ANGLE_{sig.angle:.0f}", NAME))
            pos = side
            trades += 1

    return out
