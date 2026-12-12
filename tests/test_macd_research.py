import datetime as dt
import unittest
from india_trader.core import Bar, IST
from india_trader.macd_research import aggregate, close, metrics


class ResearchTests(unittest.TestCase):
    def test_complete_aggregation_only(self):
        start = dt.datetime(2026,12,11,9,15,tzinfo=IST)
        bars = [Bar(start+dt.timedelta(minutes=5*i),100+i,102+i,99+i,101+i,1) for i in range(5)]
        result = aggregate(bars,15)
        self.assertEqual(len(result),1)
        self.assertEqual((result[0].open,result[0].close,result[0].volume),(100,103,3))

    def test_unchanged_spot_loses_costs_and_theta(self):
        start = dt.datetime(2026,12,11,11,tzinfo=IST)
        row = close(dict(side=1,spot=25000,at=start),25000,start+dt.timedelta(hours=1),'2026-12-11')
        self.assertLess(row['net'],0)
        self.assertLess(row['stressed'],row['net'])

    def test_metrics_do_not_multiply_rupees_by_quantity(self):
        result = metrics([dict(net=100,stressed=50),dict(net=-40,stressed=-90)])
        self.assertEqual(result['proxy_net'],60)
        self.assertEqual(result['win_pct'],50)
        self.assertEqual(result['profit_factor'],2.5)
