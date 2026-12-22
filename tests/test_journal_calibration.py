import unittest
from deploy.journal_calibration import evaluate,apply_filter,FILTERS,STRATEGIES,MARKETS
class Calibration(unittest.TestCase):
    def test_insufficient_and_holdout_isolation(self):
        days=["2026-12-01","2026-12-02","2026-12-03"]
        k=("EMA_8_21_CROSS","NIFTY")
        rows=[{"date":days[0],"time":days[0],"net":-1,"rr":1.2,"spread":.2},{"date":days[2],"time":days[2],"net":99999,"rr":2.,"spread":.1}]
        r=evaluate(days,{k:rows})
        a=next(x for x in r["strategies"] if (x["strategy"],x["market"])==k)
        self.assertEqual(a["train_baseline"]["net_pnl"],-1)
        self.assertEqual(a["holdout_baseline"]["net_pnl"],99999)
        self.assertIsNone(a["selected"]);self.assertFalse(a["deployment_eligible"])
        # One row per strategy-market pair. Derived, not a literal: the roster
        # grows (S10-S12 were added and this assertion silently pinned the old
        # size), and the invariant being tested is the pairing, not the count.
        self.assertEqual(len(r["strategies"]),len(STRATEGIES)*len(MARKETS))
    def test_missing_features_do_not_pass_filter(self):
        self.assertEqual(apply_filter([{"rr":None,"spread":.1}],FILTERS[1]),[])
