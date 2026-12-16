"""S11 — NIFTY 10:00 opening-drive reversal (research 16 Dec 2026).

Rule (NIFTY only, options BUYING only):
  * Only on high-volatility days: 14-day ATR% (from prior daily bars) is above
    its own 120-day median.
  * At the bar that closes at 10:00 IST, measure the move from the day's open.
    If |move| > k x ATR% (k = 0.35), buy the OPPOSITE side ATM option
    (up -> PE, down -> CE). One trade per day.
  * Exit (CLOSE) when NIFTY moves stop_pct (0.2 %) further against the
    position, measured on later bars' high/low; otherwise the engine squares
    off (session flat time).

5-year research (2022-2026, Black-Scholes greeks, 1 lot): exit 15:10 ->
PF 1.60, +Rs 91k; exit 12:15 (morning job flat) -> PF 1.37, +Rs 45k, no
losing year. Real option prices Nov 2025 - Oct 2026: PF 2.68. Research only;
paper only; never places orders.

Daily history is injected with ``set_daily_history`` (the live runner loads it
from Upstox once per session). Without enough history the detector emits
nothing (fails closed, never guesses).
"""
from __future__ import annotations

import datetime as dt
import statistics
from typing import Dict, List, Sequence, Tuple

from .common import CLOSE, LONG, OPEN, SHORT, SignalEvent, hhmm

NAME = "S11_nifty_1000_reversal"
ATR_N = 14
HV_LOOKBACK = 120

# market -> list of (date, open, high, low, close), oldest first
_daily: Dict[str, List[Tuple[dt.date, float, float, float, float]]] = {}


def set_daily_history(market: str, rows: Sequence[Tuple[dt.date, float, float, float, float]]) -> None:
    _daily[market] = sorted((r for r in rows), key=lambda r: r[0])


def _atr_pct_series(rows) -> List[float]:
    """atr[i] = mean(TR/close) over the ATR_N days BEFORE day i (i = len(rows) is 'today')."""
    tr = []
    for i, (_, o, h, l, c) in enumerate(rows):
        pc = rows[i - 1][4] if i else None
        t = h - l if pc is None else max(h - l, abs(h - pc), abs(l - pc))
        tr.append(t / c)
    out = []
    for i in range(len(rows) + 1):
        out.append(None if i < ATR_N + 1 else sum(tr[i - ATR_N:i]) / ATR_N)
    return out


def regime(market: str, day: dt.date):
    """Return (atr_pct_today, is_high_vol) from daily bars strictly before `day`, or None."""
    rows = [r for r in _daily.get(market, []) if r[0] < day]
    if len(rows) < ATR_N + 1 + HV_LOOKBACK:
        return None
    atr = _atr_pct_series(rows)
    today = atr[-1]
    prior = [a for a in atr[-1 - HV_LOOKBACK:-1] if a is not None]
    if today is None or len(prior) < HV_LOOKBACK:
        return None
    return today, today > statistics.median(prior)


def signals(bars: Sequence, market: str = "NIFTY", at_ist: str = "1000", k: float = 0.35,
            stop_pct: float = 0.002, require_high_vol: bool = True) -> List[SignalEvent]:
    bars = sorted(bars, key=lambda b: b.time)
    if len(bars) < 2:
        return []
    reg = regime(market, bars[0].time.date())
    if reg is None:
        return []
    atr_pct, high_vol = reg
    if require_high_vol and not high_vol:
        return []
    tf = bars[1].time - bars[0].time
    target = hhmm(at_ist)
    day_open = bars[0].open
    out: List[SignalEvent] = []
    entry_i = None
    for i, b in enumerate(bars):
        if (b.time + tf).time() == target:
            move = (b.close - day_open) / day_open
            if abs(move) > k * atr_pct:
                side = SHORT if move > 0 else LONG
                out.append(SignalEvent(b.time.isoformat(), OPEN, side, b.close,
                                       f"REVERSAL_{'UP' if move > 0 else 'DOWN'}_{move*100:.2f}%", NAME))
                entry_i = i
            break
    if entry_i is None:
        return out
    side, px = out[0].side, out[0].price
    stop = px * stop_pct
    for b in bars[entry_i + 1:]:
        if (side == LONG and b.low <= px - stop) or (side == SHORT and b.high >= px + stop):
            out.append(SignalEvent(b.time.isoformat(), CLOSE, side, b.close, "INDEX_STOP", NAME))
            break
    return out
