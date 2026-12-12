import datetime as dt
import unittest
from types import SimpleNamespace

from india_trader.strategies import macd_crossover


def bars(values):
    start = dt.datetime(2026, 1, 1, 9, 15)
    return [SimpleNamespace(time=start + dt.timedelta(minutes=5 * i),
                            close=float(v), high=float(v) + 1,
                            low=float(v) - 1) for i, v in enumerate(values)]


class MacdCrossoverTests(unittest.TestCase):
    def test_distinct_strategy(self):
        self.assertEqual(macd_crossover.NAME, "S10_macd_crossover")
        events = macd_crossover.signals(bars([100 + i for i in range(40)]))
        self.assertTrue(all(e.strategy == macd_crossover.NAME for e in events))


    def test_no_signal_before_warmup(self):
        events = macd_crossover.signals(bars([100, 101, 99, 100, 98]))
        self.assertEqual(events, [])
