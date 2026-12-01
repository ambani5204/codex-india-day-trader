"""Shared capital gate across strategies: block, never fabricate."""
import datetime as dt
import unittest

from india_trader.strategies.common import LONG, OPEN, SignalEvent
from india_trader.strategies.paper_exec import OptionQuote, PaperExecutionEngine, RiskParams

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def T(h, m):
    return dt.datetime(2026, 12, 1, h, m, tzinfo=IST)


class Provider:
    """Always-available 100-ask 99-bid ATM option on NFO."""
    def atm(self, underlying, side, price, now):
        return OptionQuote(f"{underlying}CE", 99.0, 100.0, "NFO")
    def quote(self, symbol, now):
        return OptionQuote(symbol, 99.0, 100.0, "NFO")


OPEN_EVT = lambda strat: SignalEvent(T(10, 0).isoformat(), OPEN, LONG, 25000.0, "ENTRY", strat)
RISK_NIFTY = RiskParams(sl_points=30, tp_points=50, max_trades=5, qty=65, exchange="NFO")
RISK_SENSEX = RiskParams(sl_points=30, tp_points=70, max_trades=5, qty=20, exchange="NFO")


class CapitalGate(unittest.TestCase):

    def test_zero_capital_means_no_cap_enforcement(self):
        eng = PaperExecutionEngine(Provider(), capital_inr=0)
        for s in ("A", "B", "C"):
            eng.on_signal(OPEN_EVT(s), "NIFTY", RISK_NIFTY, T(10, 0))
        opens = [a for a in eng.audit if a["action"] == "OPEN"]
        self.assertEqual(len(opens), 3)   # none blocked

    def test_rs15k_cap_blocks_after_capacity(self):
        # Entry cost per NIFTY trade = 100 * 65 = Rs 6,500. With Rs 15,000 cap
        # exactly 2 NIFTY opens fit (13,000 committed, 15,000 cap), the 3rd blocks.
        eng = PaperExecutionEngine(Provider(), capital_inr=15000)
        for s in ("A", "B", "C"):
            eng.on_signal(OPEN_EVT(s), "NIFTY", RISK_NIFTY, T(10, 0))
        opens = [a for a in eng.audit if a["action"] == "OPEN"]
        blocks = [a for a in eng.audit if a["action"] == "OPEN_BLOCKED"]
        self.assertEqual(len(opens), 2)
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["reason"], "INSUFFICIENT_CAPITAL")
        self.assertEqual(blocks[0]["strategy"], "C")
        self.assertAlmostEqual(blocks[0]["committed_inr"], 13000.0)
        self.assertAlmostEqual(blocks[0]["required_inr"], 6500.0)

    def test_closing_a_position_frees_capital_for_the_next(self):
        eng = PaperExecutionEngine(Provider(), capital_inr=15000)
        eng.on_signal(OPEN_EVT("A"), "NIFTY", RISK_NIFTY, T(10, 0))
        eng.on_signal(OPEN_EVT("B"), "NIFTY", RISK_NIFTY, T(10, 0))
        # Third is blocked
        eng.on_signal(OPEN_EVT("C"), "NIFTY", RISK_NIFTY, T(10, 0))
        # Close A — frees 6,500 — then C should now fit
        from india_trader.strategies.common import CLOSE
        eng.on_signal(SignalEvent(T(10, 5).isoformat(), CLOSE, LONG, 25000.0, "USER", "A"),
                      "NIFTY", RISK_NIFTY, T(10, 5))
        eng.on_signal(OPEN_EVT("C"), "NIFTY", RISK_NIFTY, T(10, 5))
        opens = [a for a in eng.audit if a["action"] == "OPEN"]
        strategies_opened = [o["strategy"] for o in opens]
        self.assertIn("C", strategies_opened)   # retry succeeded after capital freed

    def test_small_capital_blocks_everything_cleanly(self):
        # Rs 5,000 < one NIFTY lot cost (6,500); every open rejected explicitly,
        # no fabricated fills, no silent skips.
        eng = PaperExecutionEngine(Provider(), capital_inr=5000)
        eng.on_signal(OPEN_EVT("A"), "NIFTY", RISK_NIFTY, T(10, 0))
        self.assertEqual([a["action"] for a in eng.audit], ["OPEN_BLOCKED"])
        self.assertEqual(eng.audit[0]["reason"], "INSUFFICIENT_CAPITAL")

    def test_sensex_is_affordable_on_rs15k(self):
        # SENSEX lot 20 * Rs 100 = Rs 2,000 per trade. Rs 15k fits 7 SENSEX positions.
        eng = PaperExecutionEngine(Provider(), capital_inr=15000)
        for i in range(10):
            eng.on_signal(OPEN_EVT(f"S{i}"), "SENSEX", RISK_SENSEX, T(10, 0))
        opens = [a for a in eng.audit if a["action"] == "OPEN"]
        self.assertEqual(len(opens), 7)   # floor(15000/2000)


if __name__ == "__main__":
    unittest.main()
