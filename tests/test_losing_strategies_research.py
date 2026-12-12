import datetime as dt
import unittest
from dataclasses import asdict
from india_trader.core import IST
from india_trader.losing_strategies_research import ENTRIES,candidate_specs,RISK
from india_trader.strategies.paper_exec import PaperExecutionEngine,OptionQuote,RiskParams
from india_trader.strategies.common import SignalEvent,OPEN,LONG


class LosingTests(unittest.TestCase):
    def test_research_overrides_do_not_mutate_source_risk(self):
        before={n:asdict(RISK[n]) for n in ENTRIES}
        self.assertEqual(sum(len(candidate_specs(n)) for n in ENTRIES),38)
        for n in ENTRIES:
            for _,_,risk in candidate_specs(n):
                self.assertEqual(risk.qty,RISK[n].qty)
                self.assertEqual(risk.max_trades,RISK[n].max_trades)
                self.assertLessEqual(risk.sl_points,RISK[n].sl_points)
        self.assertEqual(before,{n:asdict(RISK[n]) for n in ENTRIES})

    def test_trailing_is_one_open_and_one_close(self):
        class Quotes:
            bid=99
            def atm(self,*args): return OptionQuote('TEST',99,100,'NFO')
            def quote(self,*args): return OptionQuote('TEST',self.bid,self.bid+1,'NFO')
        q=Quotes()
        engine=PaperExecutionEngine(q,'1505')
        now=dt.datetime(2026,12,11,11,tzinfo=IST)
        risk=RiskParams(30,60,4,65,'NFO',trail_start=15,trail_step=10)
        event=SignalEvent(now.isoformat(),OPEN,LONG,25000,'ENTRY','TEST')
        engine.on_signal(event,'NIFTY',risk,now)
        q.bid=120
        engine.on_tick(now+dt.timedelta(minutes=5),{'TEST|NIFTY':risk})
        q.bid=109
        engine.on_tick(now+dt.timedelta(minutes=10),{'TEST|NIFTY':risk})
        self.assertEqual(sum(r['action']=='OPEN' for r in engine.audit),1)
        closes=[r for r in engine.audit if r['action']=='CLOSE']
        self.assertEqual(len(closes),1)
        self.assertEqual(closes[0]['exit_type'],'TRAIL')
