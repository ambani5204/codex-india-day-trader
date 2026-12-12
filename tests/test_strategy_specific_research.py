import datetime as dt
import unittest
from unittest.mock import patch
from india_trader.core import Bar,IST
from india_trader.strategy_specific_research import VARIANTS,INTRADAY,corrected_macd
from india_trader.strategies.common import OPEN,CLOSE


class SpecificTests(unittest.TestCase):
    def test_every_intraday_strategy_has_two_targeted_variants(self):
        self.assertEqual(set(VARIANTS),set(INTRADAY))
        self.assertTrue(all(len(v)==2 for v in VARIANTS.values()))

    def test_corrected_macd_can_exit_outside_entry_window(self):
        times=[dt.datetime(2026,12,11,h,m,tzinfo=IST) for h,m in ((10,55),(11,0),(14,35),(15,5))]
        bars=[Bar(t,90,91,89,90,1) for t in times]
        with patch('india_trader.strategy_specific_research.macd',return_value=([-1,1,-1,-1],[0]*4,[0]*4)),patch('india_trader.strategy_specific_research.sma',return_value=[100]*4):
            events=corrected_macd(bars)
        self.assertEqual([e.action for e in events],[OPEN,CLOSE])
        self.assertEqual(events[-1].bar_time,times[2].isoformat())
