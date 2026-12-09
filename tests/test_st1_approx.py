"""Tests for S10 — ST1-approx 1-minute momentum breakout detector."""
from __future__ import annotations

import datetime as dt
from collections import namedtuple

import pytest

from india_trader.core import IST
from india_trader.strategies.st1_approx import NAME, signals
from india_trader.strategies.common import OPEN, CLOSE, LONG, SHORT

Bar = namedtuple("Bar", "time open high low close volume")


def _bar(hh, mm, o, h, l, c, day=dt.date(2026, 12, 8)):
    t = dt.datetime.combine(day, dt.time(hh, mm), IST)
    return Bar(t, o, h, l, c, 0)


def _make_flat_bars(start_hh=9, start_mm=20, n=50, base=25800.0, day=dt.date(2026, 12, 8)):
    """Generate n 1-min flat bars starting at start_hh:start_mm."""
    bars = []
    for i in range(n):
        mm = start_mm + i
        hh = start_hh + mm // 60
        mm = mm % 60
        bars.append(_bar(hh, mm, base, base + 2, base - 2, base, day))
    return bars


def _make_trending_bars(direction="up", start_hh=9, start_mm=20, n=30,
                        base=25800.0, step=8.0, day=dt.date(2026, 12, 8)):
    """Generate bars with a clear trend for signal detection."""
    bars = []
    for i in range(n):
        mm = start_mm + i
        hh = start_hh + mm // 60
        mm = mm % 60
        if direction == "up":
            price = base + i * step
        else:
            price = base - i * step
        bars.append(_bar(hh, mm, price - 2, price + 5, price - 5, price, day))
    return bars


class TestS10Name:
    def test_name(self):
        assert NAME == "S10_st1_approx"


class TestNoSignalOnFlat:
    def test_flat_market_no_signals(self):
        bars = _make_flat_bars(n=60, base=25800.0)
        evts = signals(bars)
        # Flat market should produce no signals (no breakout, no impulse)
        opens = [e for e in evts if e.action == OPEN]
        assert len(opens) == 0


class TestBullishBreakout:
    def test_ce_signal_on_uptrend(self):
        # Build bars: 20 flat warmup, then strong uptrend
        warmup = _make_flat_bars(start_hh=9, start_mm=20, n=25, base=25800.0)
        trend = _make_trending_bars("up", start_hh=9, start_mm=45, n=25,
                                     base=25810.0, step=10.0)
        bars = warmup + trend
        evts = signals(bars)
        opens = [e for e in evts if e.action == OPEN]
        # Should get at least one CE (LONG) signal during uptrend
        ce_signals = [e for e in opens if e.side == LONG]
        assert len(ce_signals) >= 1
        assert ce_signals[0].strategy == NAME
        assert ce_signals[0].reason == "MOMENTUM_BREAKOUT_HIGH"


class TestBearishBreakout:
    def test_pe_signal_on_downtrend(self):
        warmup = _make_flat_bars(start_hh=9, start_mm=20, n=25, base=25800.0)
        trend = _make_trending_bars("down", start_hh=9, start_mm=45, n=25,
                                     base=25790.0, step=10.0)
        bars = warmup + trend
        evts = signals(bars)
        opens = [e for e in evts if e.action == OPEN]
        pe_signals = [e for e in opens if e.side == SHORT]
        assert len(pe_signals) >= 1
        assert pe_signals[0].reason == "MOMENTUM_BREAKOUT_LOW"


class TestTradingWindows:
    def test_no_signal_outside_windows(self):
        """Signals should only fire in 09:25-11:30 and 13:55-15:00 windows."""
        # Build bars in the lunch gap (12:00-13:30) with strong trend
        bars = _make_trending_bars("up", start_hh=11, start_mm=35, n=50,
                                   base=25800.0, step=10.0)
        evts = signals(bars)
        opens = [e for e in evts if e.action == OPEN]
        # Filter to only signals in the gap (11:30-13:55)
        gap_signals = []
        for e in opens:
            t = dt.datetime.fromisoformat(e.bar_time).time()
            if dt.time(11, 30) <= t < dt.time(13, 55):
                gap_signals.append(e)
        assert len(gap_signals) == 0


class TestEODSquareOff:
    def test_eod_closes_position(self):
        warmup = _make_flat_bars(start_hh=9, start_mm=20, n=25, base=25800.0)
        trend = _make_trending_bars("up", start_hh=9, start_mm=45, n=20,
                                     base=25810.0, step=10.0)
        # Extend to 15:05+ for EOD
        late_bars = []
        for mm in range(0, 10):
            t = dt.datetime.combine(dt.date(2026, 12, 8), dt.time(15, mm), IST)
            late_bars.append(Bar(t, 26000, 26005, 25995, 26000, 0))
        bars = warmup + trend + late_bars
        evts = signals(bars)
        # If any position was opened, there should be an EOD close
        opens = [e for e in evts if e.action == OPEN]
        closes = [e for e in evts if e.action == CLOSE]
        if opens:
            eod_closes = [e for e in closes if e.reason == "EOD"]
            assert len(eod_closes) >= 1


class TestCooldown:
    def test_cooldown_respected(self):
        """Two signals should be at least cooldown_bars apart."""
        # Strong saw-tooth up trend to trigger multiple signals
        bars = []
        base = 25800.0
        for i in range(80):
            mm = 20 + i
            hh = 9 + mm // 60
            mm = mm % 60
            # Strong upward trend with oscillation
            price = base + i * 5 + (10 if i % 3 == 0 else 0)
            t = dt.datetime.combine(dt.date(2026, 12, 8), dt.time(hh, mm), IST)
            bars.append(Bar(t, price - 3, price + 8, price - 8, price, 0))

        evts = signals(bars, cooldown_bars=8)
        opens = [e for e in evts if e.action == OPEN]
        # Check consecutive opens are at least 8 bars apart
        for j in range(1, len(opens)):
            t1 = dt.datetime.fromisoformat(opens[j - 1].bar_time)
            t2 = dt.datetime.fromisoformat(opens[j].bar_time)
            diff = (t2 - t1).total_seconds() / 60
            assert diff >= 8, f"Signals {j-1} and {j} only {diff}min apart"


class TestMaxTrades:
    def test_max_trades_cap(self):
        # Long trend to trigger many signals
        bars = _make_trending_bars("up", start_hh=9, start_mm=20, n=60,
                                   base=25800.0, step=8.0)
        evts = signals(bars, max_trades=2, cooldown_bars=3)
        opens = [e for e in evts if e.action == OPEN]
        assert len(opens) <= 2


class TestInSuiteRunner:
    def test_s10_in_detectors(self):
        from india_trader.strategies.suite_runner import DETECTORS
        assert "S10_st1_approx" in DETECTORS

    def test_s10_in_available(self):
        from india_trader.strategies.suite_runner import AVAILABLE
        assert "S10_st1_approx" in AVAILABLE
