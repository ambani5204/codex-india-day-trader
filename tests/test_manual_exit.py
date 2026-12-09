"""Tests for the per-trade manual exit feature.

Covers:
1. PaperExecutionEngine.manual_exit() — closes a specific position by strategy+symbol
2. Manual exit records proper audit event with reason=MANUAL_EXIT
3. manual_exit returns False when no matching position exists
4. manual_exit releases committed capital correctly
"""
from __future__ import annotations

import datetime as dt

import pytest

from india_trader.strategies.paper_exec import (
    Book,
    OptionQuote,
    PaperExecutionEngine,
    Position,
    RiskParams,
)
from india_trader.strategies.common import LONG, SHORT, SignalEvent


class FakeProvider:
    """Minimal quote provider for testing."""

    def __init__(self, bid=100.0, ask=102.0):
        self._bid = bid
        self._ask = ask

    def atm(self, underlying, side, price, now):
        return OptionQuote(
            symbol=f"NSE:{underlying}24DEC50000{'CE' if side == LONG else 'PE'}",
            bid=self._bid,
            ask=self._ask,
            exchange="NFO",
            lot_size=50,
        )

    def quote(self, symbol, now):
        return OptionQuote(symbol=symbol, bid=self._bid, ask=self._ask, exchange="NFO")


IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
NOW = dt.datetime(2026, 12, 9, 10, 30, tzinfo=IST)
RISK = RiskParams(sl_points=25, tp_points=50, max_trades=6, qty=50, exchange="NFO")


def _open_position(engine, strategy="S1_orb", underlying="NIFTY"):
    """Helper: open a position via on_signal and return the book."""
    sig = SignalEvent(
        strategy=strategy,
        bar_time=NOW.isoformat(),
        action=1,  # OPEN
        side=LONG,
        price=50000.0,
        reason="TEST",
    )
    engine.on_signal(sig, underlying, RISK, NOW)
    return engine.book(strategy, underlying)


class TestManualExit:
    def test_manual_exit_closes_position(self):
        engine = PaperExecutionEngine(FakeProvider())
        b = _open_position(engine)
        assert b.position is not None

        symbol = b.position.symbol
        result = engine.manual_exit("S1_orb", symbol, NOW)
        assert result is True
        assert b.position is None

    def test_manual_exit_audit_reason(self):
        engine = PaperExecutionEngine(FakeProvider())
        b = _open_position(engine)
        symbol = b.position.symbol

        engine.manual_exit("S1_orb", symbol, NOW)
        close_events = [a for a in engine.audit if a.get("action") == "CLOSE"]
        assert len(close_events) == 1
        assert close_events[0]["exit_type"] == "MANUAL_EXIT"

    def test_manual_exit_no_match_returns_false(self):
        engine = PaperExecutionEngine(FakeProvider())
        _open_position(engine)

        # Wrong strategy name
        result = engine.manual_exit("S99_nonexistent", "FAKE_SYMBOL", NOW)
        assert result is False

    def test_manual_exit_no_open_position_returns_false(self):
        engine = PaperExecutionEngine(FakeProvider())
        result = engine.manual_exit("S1_orb", "FAKE_SYMBOL", NOW)
        assert result is False

    def test_manual_exit_releases_capital(self):
        engine = PaperExecutionEngine(FakeProvider(), capital_inr=100000.0)
        b = _open_position(engine)
        assert engine._committed_inr > 0

        symbol = b.position.symbol
        engine.manual_exit("S1_orb", symbol, NOW)
        assert engine._committed_inr == 0.0

    def test_manual_exit_updates_realized_pnl(self):
        engine = PaperExecutionEngine(FakeProvider(bid=110.0, ask=112.0))
        b = _open_position(engine)
        symbol = b.position.symbol
        assert b.realized_pnl == 0.0

        engine.manual_exit("S1_orb", symbol, NOW)
        # Exit at bid=110, entry at ask=112 => gross = (110-112)*50 = -100
        # minus fees — realized_pnl should be nonzero
        assert b.realized_pnl != 0.0

    def test_manual_exit_multiple_positions_only_closes_matching(self):
        engine = PaperExecutionEngine(FakeProvider())
        b1 = _open_position(engine, strategy="S1_orb", underlying="NIFTY")
        b2 = _open_position(engine, strategy="S2_supertrend_sma", underlying="NIFTY")
        sym1 = b1.position.symbol
        sym2 = b2.position.symbol

        engine.manual_exit("S1_orb", sym1, NOW)
        assert b1.position is None
        assert b2.position is not None  # S2 should still be open
