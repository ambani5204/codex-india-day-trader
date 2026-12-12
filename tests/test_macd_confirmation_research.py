import datetime as dt
import math
import random
import unittest
from india_trader.core import Bar,IST
from india_trader.macd_confirmation_research import confirmed,replay


class ConfirmationTests(unittest.TestCase):
    def test_price_momentum_and_strength_independent(self):
        now=dt.datetime(2026,12,11,11,tzinfo=IST)
        previous=Bar(now,100,101,99,100,1)
        bull=Bar(now,101,103,100,102.9,1)
        bear=Bar(now,99,100,97,97.1,1)
        for side,bar in ((1,bull),(-1,bear)):
            self.assertTrue(confirmed(bar,previous,side,0,side,'strength'))
            self.assertFalse(confirmed(bar,previous,-side,0,side,'momentum'))
            self.assertTrue(confirmed(bar,previous,None,None,side,'price'))
        weak=Bar(now,100,120,90,102,1)
        self.assertTrue(confirmed(weak,previous,1,0,1,'momentum'))
        self.assertFalse(confirmed(weak,previous,1,0,1,'strength'))

    def test_future_sessions_do_not_change_existing_trades(self):
        days={}
        rng=random.Random(42)
        p=25000
        for d in range(20):
            start=dt.datetime(2026,11,2,9,15,tzinfo=IST)+dt.timedelta(days=d)
            bars=[]
            for i in range(75):
                end=p+rng.uniform(-30,30)
                bars.append(Bar(start+dt.timedelta(minutes=5*i),p,max(p,end)+1,min(p,end)-1,end,1))
                p=end
            days[start.date()]=bars
        early=dict(list(days.items())[:15])
        for rule in ('price','momentum','strength'):
            for exit_minutes in (5,10):
                first=replay(early,rule,exit_minutes)
                full=replay(days,rule,exit_minutes)
                self.assertTrue(first)
                self.assertEqual(first,[t for t in full if t['day']<=str(max(early))])
