"""A manual request is not an execution; synthetic paper fixture only."""
import unittest
from unittest.mock import patch

from test_manual_exit import FakeProvider, NOW, _open_position
from india_trader.strategies.paper_exec import OptionQuote, PaperExecutionEngine


class ExitConfirmation(unittest.TestCase):
    def test_unfilled_exit_keeps_position_and_capital(self):
        engine = PaperExecutionEngine(FakeProvider(), capital_inr=50000)
        book = _open_position(engine)
        position = book.position
        capital = engine._committed_inr
        with patch.object(engine.provider, "quote", return_value=None):
            self.assertFalse(engine.manual_exit(position.strategy, position.symbol, NOW))
        self.assertIs(book.position, position)
        self.assertEqual(engine._committed_inr, capital)
        self.assertEqual(book.realized_pnl, 0)
        self.assertEqual(engine.audit[-1]["action"], "EXIT_UNFILLED")
        self.assertFalse(any(row["action"] == "CLOSE" for row in engine.audit))

    def test_wrong_contract_quote_cannot_confirm_exit(self):
        engine = PaperExecutionEngine(FakeProvider())
        book = _open_position(engine)
        position = book.position
        wrong = OptionQuote(symbol="NFO:WRONG", bid=100, ask=102, exchange="NFO")
        with patch.object(engine.provider, "quote", return_value=wrong):
            self.assertFalse(engine.manual_exit(position.strategy, position.symbol, NOW))
        self.assertIs(book.position, position)

    def test_retry_closes_once_when_quote_recovers(self):
        engine = PaperExecutionEngine(FakeProvider())
        book = _open_position(engine)
        position = book.position
        with patch.object(engine.provider, "quote", return_value=None):
            self.assertFalse(engine.manual_exit(position.strategy, position.symbol, NOW))
        self.assertTrue(engine.manual_exit(position.strategy, position.symbol, NOW))
        self.assertFalse(engine.manual_exit(position.strategy, position.symbol, NOW))
        closes = [row for row in engine.audit if row["action"] == "CLOSE"]
        self.assertEqual(len(closes), 1)
        self.assertEqual(closes[0]["trade_id"], position.trade_id)
