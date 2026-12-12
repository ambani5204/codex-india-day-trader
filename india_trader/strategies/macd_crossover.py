"""S10 — standalone MACD crossover, paper/research only."""
from __future__ import annotations
from typing import List, Sequence
from .. import indicators as ind
from .common import CLOSE, LONG, OPEN, SHORT, SignalEvent, hhmm
NAME = "S10_macd_crossover"
def signals(bars: Sequence, macd_fast=12, macd_slow=26, macd_signal=9,
            square_off_ist="1505", no_new_entries_ist="1445") -> List[SignalEvent]:
    bars = sorted(bars, key=lambda b: b.time)
    line, sig, _ = ind.macd([b.close for b in bars], macd_fast, macd_slow, macd_signal)
    off, cutoff = hhmm(square_off_ist), hhmm(no_new_entries_ist)
    out, pos = [], 0
    for i, b in enumerate(bars):
        if i == 0 or line[i] is None or sig[i] is None: continue
        if b.time.time() >= off:
            if pos: out.append(SignalEvent(b.time.isoformat(), CLOSE, pos, b.close, "EOD", NAME)); pos = 0
            continue
        if b.time.time() >= cutoff or line[i-1] is None or sig[i-1] is None: continue
        side = LONG if line[i-1] <= sig[i-1] < line[i] else SHORT if line[i-1] >= sig[i-1] > line[i] else 0
        if not side: continue
        if pos and pos != side: out.append(SignalEvent(b.time.isoformat(), CLOSE, pos, b.close, "REVERSE", NAME)); pos = 0
        if not pos: out.append(SignalEvent(b.time.isoformat(), OPEN, side, b.close, "ENTRY", NAME)); pos = side
    return out
