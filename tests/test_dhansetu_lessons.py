"""Dhansetu 1-Dec-2026 lessons applied to the paper engine + common utils.

Covers:
  - PERCENTAGE SL/TP mode (Dhansetu stock-option configs: HEROMOTOCO 20%/60%)
  - Cooldown after SL blocks fresh entries within the window
  - Max consecutive-losses circuit breaker pauses the strategy
  - Chop filter correctly flags whipsaw ranges and lets trends through
No synthetic profitability claims; these are rule-shape unit tests only.
"""
import datetime as dt
import unittest

from india_trader.strategies.common import (CLOSE, LONG, OPEN, SignalEvent,
                                            is_chop)
from india_trader.strategies.paper_exec import (OptionQuote,
                                                PaperExecutionEngine,
                                                RiskParams)

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def T(h, m):
    return dt.datetime(2026, 12, 1, h, m, tzinfo=IST)


class Provider:
    def __init__(self, atm, bids):
        self._atm = atm
        self._bids = bids
        self.i = 0

    def atm(self, underlying, side, price, now):
        return self._atm

    def quote(self, symbol, now):
        v = self._bids[min(self.i, len(self._bids) - 1)]
        self.i += 1
        return OptionQuote(symbol, bid=v, ask=v + 1, exchange=self._atm.exchange)


def open_evt(h, m, strat="S2", side=LONG):
    return SignalEvent(T(h, m).isoformat(), OPEN, side, 25000.0, "ENTRY", strat)


KEY = "S2|NIFTY"


class PercentageSLTP(unittest.TestCase):
    """20%/60% on a 200 premium entry → SL=160, TP=320 (Dhansetu stock style)."""
    def _eng(self, bids):
        atm = OptionQuote("NIFTY2026CE", bid=199.0, ask=200.0, exchange="NFO")
        return PaperExecutionEngine(Provider(atm, bids))

    def test_percent_overrides_points(self):
        # Bids: hit TP at 320
        eng = self._eng(bids=[320.0])
        risk = RiskParams(sl_points=30, tp_points=50, max_trades=5, qty=150,
                          exchange="NFO", sl_percent=20.0, tp_percent=60.0)
        eng.on_signal(open_evt(10, 0), "NIFTY", risk, T(10, 0))
        pos = eng.book("S2", "NIFTY").position
        self.assertAlmostEqual(pos.sl, 160.0, places=4)
        self.assertAlmostEqual(pos.tp, 320.0, places=4)
        eng.on_tick(T(10, 5), {KEY: risk})
        closed = [r for r in eng.audit if r["action"] == "CLOSE"]
        self.assertEqual(len(closed), 1)
        self.assertEqual(closed[0]["exit_type"], "TP")


class CooldownAfterSL(unittest.TestCase):
    """After an SL exit, the next signal within cooldown is blocked."""
    def test_cooldown_blocks_reentry(self):
        atm = OptionQuote("NIFTY2026CE", bid=99.0, ask=100.0, exchange="NFO")
        # Second bid is the SL hit (<= 70 = entry 100 - sl 30)
        eng = PaperExecutionEngine(Provider(atm, bids=[70.0]))
        eng.set_rules("S2", "NIFTY", cooldown_bars_after_sl=3, bar_seconds=300)
        risk = RiskParams(sl_points=30, tp_points=50, max_trades=5, qty=65,
                          exchange="NFO")
        eng.on_signal(open_evt(10, 0), "NIFTY", risk, T(10, 0))
        eng.on_tick(T(10, 5), {KEY: risk})  # SL hit
        # Fresh signal 10 min later: within 15-min cooldown → must be blocked
        eng.on_signal(open_evt(10, 15), "NIFTY", risk, T(10, 15))
        blocked = [r for r in eng.audit
                   if r["action"] == "OPEN_BLOCKED" and r["reason"] == "COOLDOWN_AFTER_SL"]
        self.assertEqual(len(blocked), 1)
        # After the window expires, signals go through again
        eng.on_signal(open_evt(10, 20), "NIFTY", risk, T(10, 20))
        opens = [r for r in eng.audit if r["action"] == "OPEN"]
        self.assertEqual(len(opens), 2)


class ConsecutiveLossesBreaker(unittest.TestCase):
    """Three losers in a row → strategy paused for the rest of the day."""
    def test_three_losses_stop_strategy(self):
        atm = OptionQuote("NIFTY2026CE", bid=99.0, ask=100.0, exchange="NFO")
        # Each tick is an SL hit; 3 losses = stop
        eng = PaperExecutionEngine(Provider(atm, bids=[70.0, 70.0, 70.0]))
        eng.set_rules("S2", "NIFTY", max_consecutive_losses=3,
                      cooldown_bars_after_sl=0)
        risk = RiskParams(sl_points=30, tp_points=50, max_trades=10, qty=65,
                          exchange="NFO")
        for i in range(3):
            eng.on_signal(open_evt(10 + i, 0), "NIFTY", risk, T(10 + i, 0))
            eng.on_tick(T(10 + i, 5), {KEY: risk})
        stopped = [r for r in eng.audit
                   if r["action"] == "STRATEGY_STOPPED" and r["reason"] == "CONSECUTIVE_LOSSES"]
        self.assertEqual(len(stopped), 1)
        self.assertEqual(stopped[0]["consecutive_losses"], 3)
        # Fourth signal is blocked by the stop
        eng.on_signal(open_evt(13, 0), "NIFTY", risk, T(13, 0))
        blocked = [r for r in eng.audit
                   if r["action"] == "OPEN_BLOCKED"
                   and r["reason"] == "CONSECUTIVE_LOSSES"]
        self.assertEqual(len(blocked), 1)

    def test_winner_resets_streak(self):
        atm = OptionQuote("NIFTY2026CE", bid=99.0, ask=100.0, exchange="NFO")
        # loss, loss, WIN, loss, loss, loss → streaks are 2, 0, 3
        eng = PaperExecutionEngine(Provider(atm, bids=[70.0, 70.0, 160.0,
                                                       70.0, 70.0, 70.0]))
        eng.set_rules("S2", "NIFTY", max_consecutive_losses=3,
                      cooldown_bars_after_sl=0)
        risk = RiskParams(sl_points=30, tp_points=50, max_trades=10, qty=65,
                          exchange="NFO")
        for i in range(6):
            eng.on_signal(open_evt(10 + i, 0), "NIFTY", risk, T(10 + i, 0))
            eng.on_tick(T(10 + i, 5), {KEY: risk})
        stopped = [r for r in eng.audit
                   if r["action"] == "STRATEGY_STOPPED" and r["reason"] == "CONSECUTIVE_LOSSES"]
        # Stop fires only AFTER the final 3 losses, not during the first 2
        self.assertEqual(len(stopped), 1)


class ChopFilter(unittest.TestCase):
    def test_trending_day_not_chop(self):
        # 14 bars climbing steadily: high trends up, each bar closes near its own high
        highs = [100 + i for i in range(14)]
        lows = [h - 0.3 for h in highs]
        closes = [h - 0.05 for h in highs]  # close near the top
        self.assertFalse(is_chop(highs, lows, closes))

    def test_whipsaw_day_is_chop(self):
        # 14 bars oscillating inside a tight range, last close near midpoint
        highs = [100.5, 100.0, 100.4, 100.1, 100.5, 100.0,
                 100.4, 100.1, 100.5, 100.0, 100.4, 100.1, 100.5, 100.0]
        lows = [h - 0.5 for h in highs]
        closes = [99.95] * 14  # near the mid of [99.5, 100.5]
        self.assertTrue(is_chop(highs, lows, closes))

    def test_insufficient_bars_passes_through(self):
        # Fewer than lookback → return False, do NOT block (honest default)
        self.assertFalse(is_chop([1, 2], [0, 1], [0.5, 1.5]))


if __name__ == "__main__":
    unittest.main()
