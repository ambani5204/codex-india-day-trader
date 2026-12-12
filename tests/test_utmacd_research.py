import datetime as dt
import unittest
from india_trader.core import IST
from india_trader.utmacd_research import ScenarioQuotes,schedule,summarize
from india_trader.strategies.common import SignalEvent,OPEN,LONG


class UTResearchTests(unittest.TestCase):
    def test_entry_uses_current_spot_not_obsolete_signal_price(self):
        q=ScenarioQuotes(.15)
        now=dt.datetime(2026,12,11,11,tzinfo=IST)
        q.set(25000,now)
        first=q.atm('NIFTY',LONG,100,now)
        self.assertEqual(q.contracts[first.symbol][0],25000)
        self.assertGreater(first.ask,first.bid)
        later=q.quote(first.symbol,now+dt.timedelta(hours=1))
        self.assertLess(later.bid,first.bid)

    def test_signal_only_available_after_close_and_cutoff(self):
        start=dt.datetime(2026,12,11,11,tzinfo=IST)
        events=[SignalEvent(t.isoformat(),OPEN,LONG,25000,'ENTRY','S3_utbot_macd') for t in (start,start.replace(hour=14,minute=40))]
        result=schedule(events)
        self.assertNotIn(start,result)
        self.assertIn(start+dt.timedelta(minutes=5),result)
        self.assertEqual(len(result),1)

    def test_rupee_accounting_does_not_repeat_lot(self):
        result=summarize([dict(net_pnl=100,fees=20,gross_pnl=120,qty=65,exit_type='TP')])
        self.assertEqual(result['proxy_net'],100)
        self.assertEqual(result['gross'],120)
        self.assertEqual(result['doubled_cost_net'],-50)
