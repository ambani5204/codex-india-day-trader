"""S10 — ST1-approx 1-minute momentum breakout detector.

Reverse-engineered from NextEra ST1 signal history (see nextera-st1-signals.md).
Best mechanical approximation: EMA 5/15 on 1-min NIFTY, 15-bar breakout +
15-pt/3-bar impulse (both required), with TWAP + EMA-gap filter.
Precision ~32% / Recall ~55% vs original ST1 (which uses additional
discretionary filtering). Refined via grid search over Dec 2026 1-min candles.

Operating on 1-MINUTE bars (unlike S1-S9 which use 5-min). The live sidecar
must feed 1-min candles to this detector.

Trading windows: 09:25-11:30 and 13:55-15:00 IST.
Options buying only (CE for LONG, PE for SHORT).
"""
from __future__ import annotations

from typing import List, Sequence

from india_trader.indicators import ema
from .common import CLOSE, LONG, OPEN, SHORT, SignalEvent, hhmm

NAME = "S10_st1_approx"

# Refined parameters from grid search over Dec 2026 1-min candle data
_FAST_EMA = 5
_SLOW_EMA = 15
_BREAKOUT_BARS = 15      # highest-high / lowest-low lookback
_IMPULSE_PTS = 15.0      # minimum move in points
_IMPULSE_BARS = 3        # over how many bars
_COOLDOWN_BARS = 8       # minimum bars between signals
_USE_TWAP = True         # close must be above/below session TWAP
_EMA_GAP_MIN = 10.0      # minimum gap between fast/slow EMA (trend strength)


def _twap(bars: Sequence, up_to_idx: int) -> float:
    """Time-weighted average price: mean of closes from session start."""
    if up_to_idx < 0:
        return 0.0
    total = sum(b.close for b in bars[:up_to_idx + 1])
    return total / (up_to_idx + 1)


def signals(bars: Sequence,
            fast_n: int = _FAST_EMA,
            slow_n: int = _SLOW_EMA,
            breakout_bars: int = _BREAKOUT_BARS,
            impulse_pts: float = _IMPULSE_PTS,
            impulse_bars: int = _IMPULSE_BARS,
            cooldown_bars: int = _COOLDOWN_BARS,
            use_twap: bool = _USE_TWAP,
            ema_gap_min: float = _EMA_GAP_MIN,
            max_trades: int = 6,
            window1_start: str = "0925", window1_end: str = "1130",
            window2_start: str = "1355", window2_end: str = "1500",
            square_off_ist: str = "1505") -> List[SignalEvent]:
    """Detect ST1-approx momentum breakout signals on 1-minute bars.

    Returns SignalEvent list. Pure function over closed bars.
    """
    bars = sorted(bars, key=lambda b: b.time)
    if len(bars) < max(slow_n, breakout_bars, impulse_bars) + 2:
        return []

    w1s, w1e = hhmm(window1_start), hhmm(window1_end)
    w2s, w2e = hhmm(window2_start), hhmm(window2_end)
    sq = hhmm(square_off_ist)

    closes = [b.close for b in bars]
    highs = [b.high for b in bars]
    lows = [b.low for b in bars]

    ema_fast = ema(closes, fast_n)
    ema_slow = ema(closes, slow_n)

    out: List[SignalEvent] = []
    pos = 0          # 0=flat, LONG=1, SHORT=-1
    trades = 0
    last_signal_idx = -cooldown_bars - 1  # allow first signal immediately

    def ev(b, action, side, reason):
        out.append(SignalEvent(b.time.isoformat(), action, side, b.close, reason, NAME))

    for i, b in enumerate(bars):
        t = b.time.time()

        # EOD square-off
        if t >= sq:
            if pos != 0:
                ev(b, CLOSE, pos, "EOD")
                pos = 0
            continue

        # Check trading windows
        in_window = (w1s <= t < w1e) or (w2s <= t < w2e)

        # Not enough history yet
        if ema_fast[i] is None or ema_slow[i] is None:
            continue
        if i < breakout_bars:
            continue

        # Close existing position on opposite signal
        # (checked inside the signal logic below)

        if not in_window or trades >= max_trades:
            continue

        # Cooldown check
        if i - last_signal_idx < cooldown_bars:
            continue

        # EMA gap filter — trend must be strong enough
        gap = abs(ema_fast[i] - ema_slow[i])
        if gap < ema_gap_min:
            continue

        # --- CE (LONG) signal ---
        ema_bull = ema_fast[i] > ema_slow[i]
        # Close breaks highest high of prior N bars
        prev_high = max(highs[i - breakout_bars:i])
        breakout_high = closes[i] > prev_high
        # Impulse: close moved up >= impulse_pts in last impulse_bars
        impulse_up = (closes[i] - closes[max(0, i - impulse_bars)]) >= impulse_pts
        # Close must be above fast EMA
        close_above_ema = closes[i] > ema_fast[i]

        # --- PE (SHORT) signal ---
        ema_bear = ema_fast[i] < ema_slow[i]
        prev_low = min(lows[i - breakout_bars:i])
        breakout_low = closes[i] < prev_low
        impulse_down = (closes[max(0, i - impulse_bars)] - closes[i]) >= impulse_pts
        # Close must be below fast EMA
        close_below_ema = closes[i] < ema_fast[i]

        # TWAP filter
        if use_twap:
            twap_val = _twap(bars, i)
            twap_bull = closes[i] > twap_val
            twap_bear = closes[i] < twap_val
        else:
            twap_bull = twap_bear = True

        ce_signal = (ema_bull and breakout_high and impulse_up
                     and twap_bull and close_above_ema)
        pe_signal = (ema_bear and breakout_low and impulse_down
                     and twap_bear and close_below_ema)

        if ce_signal:
            if pos == SHORT:
                ev(b, CLOSE, SHORT, "REVERSE_TO_LONG")
            if pos != LONG:
                ev(b, OPEN, LONG, "MOMENTUM_BREAKOUT_HIGH")
                pos = LONG
                trades += 1
                last_signal_idx = i

        elif pe_signal:
            if pos == LONG:
                ev(b, CLOSE, LONG, "REVERSE_TO_SHORT")
            if pos != SHORT:
                ev(b, OPEN, SHORT, "MOMENTUM_BREAKOUT_LOW")
                pos = SHORT
                trades += 1
                last_signal_idx = i

    return out
