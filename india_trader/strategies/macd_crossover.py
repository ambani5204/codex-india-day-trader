"""S10 — standalone MACD crossover, paper/research only."""
from __future__ import annotations
from typing import List, Sequence
from .. import indicators as ind
from .common import CLOSE, LONG, OPEN, SHORT, SignalEvent, hhmm
NAME = "S10_macd_crossover"
def signals(bars: Sequence, macd_fast=12, macd_slow=26, macd_signal=9,
            ma_length=200, entry_start_ist="1100", entry_end_ist="1430",
            square_off_ist="1505") -> List[SignalEvent]:
    bars = sorted(bars, key=lambda b: b.time)
    closes = [b.close for b in bars]
    line, sig, _ = ind.macd(closes, macd_fast, macd_slow, macd_signal)
    ma = ind.sma(closes, ma_length)
    off, start, end = hhmm(square_off_ist), hhmm(entry_start_ist), hhmm(entry_end_ist)
    out, pos = [], 0
    for i, b in enumerate(bars):
        if i == 0 or line[i] is None or sig[i] is None: continue
        if b.time.time() >= off:
            if pos: out.append(SignalEvent(b.time.isoformat(), CLOSE, pos, b.close, "EOD", NAME)); pos = 0
            continue
        if not (start <= b.time.time() < end) or line[i-1] is None or sig[i-1] is None or ma[i] is None: continue
        bullish = line[i-1] <= sig[i-1] < line[i] and b.close < ma[i]
        bearish = line[i-1] >= sig[i-1] > line[i] and b.close > ma[i]
        side = LONG if bullish else SHORT if bearish else 0
        if not side: continue
        if pos and pos != side: out.append(SignalEvent(b.time.isoformat(), CLOSE, pos, b.close, "REVERSE", NAME)); pos = 0
        if not pos: out.append(SignalEvent(b.time.isoformat(), OPEN, side, b.close, "ENTRY", NAME)); pos = side
    return out
