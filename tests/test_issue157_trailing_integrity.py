"""Synthetic quote regressions; these are not performance results."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_paper_exec import Provider, T, open_evt, KEY
from india_trader.strategies.paper_exec import OptionQuote, PaperExecutionEngine, RiskParams


class TrailingIntegrity(unittest.TestCase):
    def setUp(self):
        self.risk = RiskParams(30, 100, 5, 65, "NFO", trail_start=20, trail_step=10)
        self.engine = PaperExecutionEngine(Provider(OptionQuote("NFO:TEST", 99, 100, "NFO"), [130, 140, 129]))
        self.engine.on_signal(open_evt(), "NIFTY", self.risk, T(10, 0))

    def test_invalid_quote_never_moves_stop_or_executes(self):
        for quote in (OptionQuote("WRONG", 1, 2, "NFO"),
                      OptionQuote("NFO:TEST", 200, 100, "NFO"),
                      OptionQuote("NFO:TEST", float("inf"), float("inf"), "NFO"),
                      OptionQuote("NFO:TEST", float("nan"), 100, "NFO"),
                      OptionQuote("NFO:TEST", -1, 100, "NFO")):
            self.setUp()
            with self.subTest(quote=quote), patch.object(self.engine.provider, "quote", return_value=quote):
                position = self.engine.books[KEY].position
                before = (position.sl, position.high_watermark, position.trail_armed)
                self.engine.on_tick(T(10, 1), {KEY: self.risk})
                self.assertIs(self.engine.books[KEY].position, position)
                self.assertEqual((position.sl, position.high_watermark, position.trail_armed), before)

    def test_stop_updates_share_identity_and_charge_only_once_on_close(self):
        position = self.engine.books[KEY].position
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "ledger.jsonl"
            self.engine.set_ledger(ledger)
            self.engine.on_tick(T(10, 1), {KEY: self.risk})
            self.engine.on_tick(T(10, 2), {KEY: self.risk})
            updates = [e for e in self.engine.audit if e["action"] == "SL_UPDATE"]
            self.assertEqual(len(updates), 2)
            self.assertTrue(all(e["trade_id"] == position.trade_id for e in updates))
            self.assertTrue(all("fees" not in e and "net_pnl" not in e for e in updates))
            self.assertEqual(self.engine.books[KEY].trades_today, 1)
            self.assertEqual(self.engine.books[KEY].realized_pnl, 0)
            self.engine.on_tick(T(10, 3), {KEY: self.risk})
            self.engine.on_tick(T(10, 4), {KEY: self.risk})
            rows = [json.loads(line) for line in ledger.read_text().splitlines()]
            self.assertEqual([e["type"] for e in rows], ["SL_UPDATE", "SL_UPDATE", "CLOSE"])
            self.assertEqual(len([e for e in self.engine.audit if e["action"] == "CLOSE"]), 1)
