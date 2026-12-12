import datetime as dt
import unittest
from india_trader.core import Bar,IST
from india_trader.strategy_training import transform,select
from india_trader.strategies.common import OPEN,CLOSE,LONG,SignalEvent


class TrainingTests(unittest.TestCase):
    def test_selection_rejects_cost_failure_and_uses_training_only(self):
        base=dict(trades=100,profit_factor=1.3,proxy_net=100,doubled_cost_net=-1)
        self.assertIsNone(select([dict(rule='bad',training=base)]))
        good=dict(rule='good',training={**base,'doubled_cost_net':10})
        other=dict(rule='other',training={**good['training'],'profit_factor':1.2},validation={'profit_factor':999})
        self.assertEqual(select([other,good]),good)

    def test_confirmation_delayed_and_exit_cancels_pending(self):
        at=dt.datetime(2026,12,11,11,tzinfo=IST)
        day=at.date()
        bars=[Bar(at+dt.timedelta(minutes=5*i),100,101+i*5,99,100+i*5,1) for i in range(5)]
        event=SignalEvent((at-dt.timedelta(minutes=5)).isoformat(),OPEN,LONG,100,'ENTRY','test')
        setup=at+dt.timedelta(minutes=5)
        signals={day:{setup:[event]}}
        transformed=transform({day:bars},signals,'confirm_price')[day]
        self.assertEqual(transformed[setup],[])
        self.assertEqual(transformed[setup+dt.timedelta(minutes=5)],[event])
        exit=SignalEvent(setup.isoformat(),CLOSE,LONG,100,'REVERSE','test')
        signals[day][setup+dt.timedelta(minutes=5)]=[exit]
        self.assertEqual(transform({day:bars},signals,'confirm_price')[day][setup+dt.timedelta(minutes=5)],[exit])
