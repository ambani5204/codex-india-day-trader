"""Multi-strategy paper suite runner (owner mandate: run all strategies always).

Routes each enabled closed-bar detector's signals into one shared
PaperExecutionEngine, so all strategies trade the same session in paper, each
on its own (strategy, market) book. The core `step()` loop is pure and fully
testable with a fake quote provider; the live Upstox adapter is a thin wrapper
built separately (suite_live_sidecar). PAPER ONLY — never places real orders.

All 10 detectors (S1–S10) are implemented and wired.
"""
from __future__ import annotations

import datetime as dt
from typing import Dict, List, Sequence

from india_trader.strategies import (buffer_breakout, ema9_ema15, orb, reversal_1000,
                                      reversal_v1, rsima_scanner, sma_rsi, st1_approx,
                                      st1_v2, supertrend_sma, three_candle, utbot_macd)
from india_trader.strategies.common import CLOSE, OPEN
from india_trader.strategies.paper_exec import PaperExecutionEngine, RiskParams

# All seven spec strategies now have detectors. Maps strategy key -> signal fn.
DETECTORS = {
    orb.NAME: orb.signals,                      # S1
    supertrend_sma.NAME: supertrend_sma.signals,  # S2
    utbot_macd.NAME: utbot_macd.signals,        # S3
    buffer_breakout.NAME: buffer_breakout.signals,  # S4
    sma_rsi.NAME: sma_rsi.signals,              # S5
    rsima_scanner.NAME: rsima_scanner.signals,  # S6 (daily scanner)
    reversal_v1.NAME: reversal_v1.signals,      # S7
    ema9_ema15.NAME: ema9_ema15.signals,        # S8
    three_candle.NAME: three_candle.signals,    # S9
    st1_approx.NAME: st1_approx.signals,        # S10
    reversal_1000.NAME: reversal_1000.signals,  # S11 (NIFTY only, needs daily history)
    st1_v2.NAME: st1_v2.signals,                # S12 (NIFTY only, 1-minute bars)
}
# Markets each strategy may trade. Unlisted strategies: DEFAULT_MARKETS.
# BANKNIFTY was added 17 Dec 2026 for S11 only (5-yr replay: S1-S10 lose there).
DEFAULT_MARKETS = ("NIFTY", "SENSEX")
MARKET_ONLY = {reversal_1000.NAME: ("NIFTY", "SENSEX", "BANKNIFTY"), st1_v2.NAME: ("NIFTY",)}
# Detectors that need the market name (per-index daily history).
MARKET_AWARE = (reversal_1000.NAME,)
# Strategies that must be fed 1-minute bars by the runner (separate SuiteRunner).
ONE_MINUTE = (st1_v2.NAME,)
AVAILABLE = tuple(DETECTORS)
NO_DETECTOR_YET = ()  # all S1-S10 implemented
# S6 is a daily positional scanner; S10 uses 1-min bars (separate feed).
# The intraday suite enables S1-S5,S7-S9 on 5-min bars; S10 runs on its own
# 1-min feed but is included in the INTRADAY set for routing purposes.
INTRADAY = tuple(n for n in DETECTORS if n != rsima_scanner.NAME)


class SuiteRunner:
    """Feed growing bars per market; dispatch each enabled detector's NEW events."""

    def __init__(self, engine: PaperExecutionEngine, enabled: Sequence[str],
                 risk_by_strategy: Dict[str, RiskParams], max_signal_age=None):
        """max_signal_age (timedelta, optional): skip OPEN events whose bar is
        older than this relative to `now`. A session restarted mid-day (the
        afternoon job) re-runs detectors over the whole day; without this the
        morning's old signals would be opened late at current prices."""
        unknown = set(enabled) - set(DETECTORS)
        if unknown:
            raise ValueError(f"no detector implemented for: {sorted(unknown)} "
                             f"(available: {sorted(DETECTORS)})")
        self.engine = engine
        self.enabled = list(enabled)
        self.risk_by_strategy = risk_by_strategy
        self._seen: Dict[str, int] = {}   # per (strategy,market) count of dispatched events
        self.max_signal_age = max_signal_age

    def step(self, market: str, bars: Sequence, now) -> None:
        """Dispatch any signals newly produced by the closed bars seen so far."""
        risk_tick = {}
        for strat in self.enabled:
            if market not in MARKET_ONLY.get(strat, DEFAULT_MARKETS):
                continue
            events = DETECTORS[strat](bars, market=market) if strat in MARKET_AWARE else DETECTORS[strat](bars)
            key = f"{strat}|{market}"
            start = self._seen.get(key, 0)
            for ev in events[start:]:
                if ev.action == OPEN and self.max_signal_age is not None:
                    age = now - dt.datetime.fromisoformat(ev.bar_time)
                    if age > self.max_signal_age:
                        self.engine._record(ts=now.isoformat(), strategy=strat, underlying=market,
                                            action="SIGNAL_STALE_SKIPPED", signal_time=ev.bar_time)
                        continue
                if ev.action == OPEN:
                    self.engine._record(ts=now.isoformat(), strategy=strat, underlying=market,
                                        action="SIGNAL_OBSERVED", signal_time=ev.bar_time)
                self.engine.on_signal(ev, market, self.risk_by_strategy[strat], now)
            self._seen[key] = len(events)
            risk_tick[f"{strat}|{market}"] = self.risk_by_strategy[strat]
        # SL/TP/trail/EOD housekeeping for every open book in this market.
        self.engine.on_tick(now, risk_tick)

    def close_all(self, now) -> None:
        """EOD flat: emit a CLOSE for any still-open book."""
        for key, book in list(self.engine.books.items()):
            if book.position is not None:
                strat, market = key.split("|")
                from india_trader.strategies.common import SignalEvent
                self.engine.on_signal(
                    SignalEvent(now.isoformat(), CLOSE, book.position.side,
                                book.position.entry, "EOD", strat),
                    market, self.risk_by_strategy[strat], now)


def resolve_enabled(raw: str) -> List[str]:
    """Parse ALGOBANI_ENABLE_STRATEGIES. 'ALL'/'' -> every INTRADAY detector.

    S6 is a daily scanner and is excluded from the intraday live suite; name it
    explicitly to include it, or run it via the daily-scan path.
    """
    raw = (raw or "").strip()
    if raw.upper() in ("", "ALL"):
        return list(INTRADAY)
    wanted = [x.strip() for x in raw.split(",") if x.strip()]
    return [w for w in wanted if w in DETECTORS]
