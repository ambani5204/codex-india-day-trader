"""Shared types for ALGOBANI strategy signal detection (strategy-spec-dhansetu-v1).

Detectors are PURE functions over CLOSED bars: they emit ordered signal events
and never fetch quotes, size positions or place orders. The paper execution
layer consumes these events, prices the ATM option, and manages SL/TP/trail/
EOD/kill with full audit — keeping signal logic testable in isolation.

Signal grammar (options BUYING only): a reversal is emitted as a CLOSE event
then an OPEN event on the same bar, which composes the spec's sell-C_O / buy-C_O.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

OPEN = "OPEN"
CLOSE = "CLOSE"
LONG = 1
SHORT = -1


@dataclass(frozen=True)
class SignalEvent:
    bar_time: str      # ISO timestamp of the closed bar that produced it
    action: str        # OPEN | CLOSE
    side: int          # LONG(+1) = CE, SHORT(-1) = PE
    price: float       # underlying signal price (bar close)
    reason: str        # e.g. ENTRY, REVERSE, EOD, SIGNAL
    strategy: str

    def grammar(self) -> str:
        if self.action == OPEN:
            return "buy-O" if self.side == LONG else "sell-O"
        return "sell-C" if self.side == LONG else "buy-C"  # close of a long / short


def hhmm(t: str) -> dt.time:
    return dt.time(int(t[:2]), int(t[2:]))


# ----------------------------------------------------------- chop / range filter
# Dhansetu lesson (1 Dec 2026): 5 of 6 real trades were whipsaw losers on a
# range-bound day. A trend strategy should refuse to trade when the market is
# chopping. Two cheap, real measures (no ADX library needed):
#   * ATR-to-range ratio: realised ATR over last N bars divided by the
#     high-low range of the same window. On a trending day a few big bars
#     dominate the range so ratio is small; on a chop day every bar bounces
#     the full range so ratio is high.
#   * Close-to-range position: |last_close - mid| / (0.5 * range). Trends
#     close near extremes (close to 1); chop closes near mid (close to 0).
def is_chop(highs, lows, closes, lookback: int = 14,
            atr_to_range_max: float = 0.35,
            close_pos_min: float = 0.25) -> bool:
    """Return True when the last `lookback` bars look like chop and a trend
    entry should be skipped. Honest fallback: if we don't have enough bars,
    return False (don't block — let the signal through, don't fabricate).
    Thresholds come from eyeballing 1 Dec NIFTY 5-min bars; grid-search
    later during the S2 calibration task."""
    if len(highs) < lookback or len(lows) < lookback or len(closes) < lookback:
        return False
    hs = list(highs)[-lookback:]
    ls = list(lows)[-lookback:]
    cs = list(closes)[-lookback:]
    rng = max(hs) - min(ls)
    if rng <= 0:
        return False
    # True-range per bar (no prior-close dependency; good enough intraday)
    tr_sum = sum(hs[i] - ls[i] for i in range(lookback))
    atr = tr_sum / lookback
    atr_ratio = atr / rng
    mid = (max(hs) + min(ls)) / 2.0
    close_pos = abs(cs[-1] - mid) / (0.5 * rng)
    return atr_ratio > atr_to_range_max and close_pos < close_pos_min
