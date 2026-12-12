import datetime as dt
import math
import unittest
from india_trader.core import Bar,IST
from india_trader.all_strategies_research import prepare,replay,DETECTORS,INTRADAY,RISK,LOSS_RULES
from india_trader.utmacd_research import replay as ut_replay
from india_trader.strategies import three_candle


class AllResearchTests(unittest.TestCase):
    def test_registry_and_risk_coverage(self):
        self.assertEqual(len(DETECTORS),10)
        self.assertEqual(len(INTRADAY),9)
        self.assertTrue(set(INTRADAY)<=set(RISK)&set(LOSS_RULES))
        self.assertNotIn('S6_equity_rsima_scanner',INTRADAY)

    def test_ut_matches_existing_run_and_prior_state_restored(self):
        start=dt.datetime(2026,12,11,9,15,tzinfo=IST)
        bars=[Bar(start+dt.timedelta(minutes=5*i),25000+80*math.sin(i/4),25005+80*math.sin(i/4),24995+80*math.sin(i/4),25002+80*math.sin(i/4),1) for i in range(75)]
        days={start.date():bars}
        signals=prepare(days,'S3_utbot_macd')
        self.assertEqual(replay(days,'S3_utbot_macd',signals,.15),ut_replay(days,.15))
        original=dict(three_candle._prior_bars)
        prepare(days,'S9_three_candle_v2')
        self.assertEqual(three_candle._prior_bars,original)
