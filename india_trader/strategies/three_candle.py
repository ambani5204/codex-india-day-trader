"""S9 — Three-Candle Top-Down V2 (suite adapter).

Wraps the existing three_candle_top_down_v2.evaluate_day() into the standard
signals(bars) -> List[SignalEvent] interface. This strategy needs the
previous session's bars for the daily sweep/reclaim setup, so we pass
them through module-level state set by the suite sidecar before each
session. PAPER ONLY.
"""
from __future__ import annotations

import datetime as dt
from typing import List, Optional, Sequence

from .common import CLOSE, LONG, OPEN, SHORT, SignalEvent

NAME = "S9_three_candle_v2"

# Set by the sidecar before the session starts; maps market -> prior-day bars.
_prior_bars: dict = {}


def set_prior_bars(market: str, bars: list) -> None:
    """Called by the live sidecar to supply previous-day bars."""
    _prior_bars[market] = bars


def signals(bars: Sequence, market: str = "NIFTY",
            rr: float = 2.0,
            square_off_ist: str = "1505") -> List[SignalEvent]:
    """Walk forward through today's bars and emit OPEN/CLOSE events.

    The underlying evaluate_day() returns at most one trade per day (single
    setup: daily sweep → hourly rejection → order-block retest).
    """
    from india_trader.three_candle_top_down_v2 import evaluate_day as _evaluate_day

    bars = sorted(bars, key=lambda b: b.time)
    if not bars:
        return []

    day = bars[0].time.date()
    prior = _prior_bars.get(market, [])
    sq_off = dt.time(int(square_off_ist[:2]), int(square_off_ist[2:]))

    out: List[SignalEvent] = []
    opened = False

    # Walk forward bar-by-bar so incremental dispatch works
    for i in range(1, len(bars) + 1):
        window = bars[:i]
        b = window[-1]
        t = b.time.time()

        if t >= sq_off:
            if opened:
                out.append(SignalEvent(b.time.isoformat(), CLOSE, out[-1].side
                                       if out else LONG, b.close, "EOD", NAME))
                opened = False
            break

        if opened:
            continue  # position management handled by engine SL/TP

        if not prior:
            continue

        try:
            status, signal, _stages = _evaluate_day(window, prior, market, day, rr,
                                                live_prefix=True)
        except Exception:
            continue

        if status == "OPEN_SIGNAL" and signal and not opened:
            side = LONG if signal.get("side", signal.get("direction", "")) in (1, "BULL") else SHORT
            entry_price = signal.get("entry", b.close)
            out.append(SignalEvent(b.time.isoformat(), OPEN, side, entry_price,
                                  "THREE_CANDLE_SETUP", NAME))
            opened = True

    return out
