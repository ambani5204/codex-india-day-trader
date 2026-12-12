import unittest
from deploy.recovery_strategy_review import review,metrics

CONTRACT={'min_independent_dates':35,'min_train_trades_per_strategy_market':30,'min_holdout_trades_per_strategy_market':20,'candidates':['BASELINE','AVOID_FIRST_15_MINUTES','AVOID_LAST_30_MINUTES']}
def row(i,net=10):return {'trade_id':str(i),'strategy':'S1','market':'NIFTY','entry_at':f'2026-12-{i:02d}T04:00:00Z','exit_at':f'2026-12-{i:02d}T04:15:00Z','status':'CLOSED','net_pnl':net,'charges':2,'gross_pnl':net+2,'provenance':{'capital_basis':'UNKNOWN'}}
class StrategyReviewTests(unittest.TestCase):
    def test_small_profitable_sample_never_promotes(self):
        r=review({'trades':[{'record':row(i,10000)} for i in range(1,8)],'quarantine':[{}]}, {'trade_records':[]},CONTRACT)
        self.assertEqual(r['qualified_strategies'],0);self.assertFalse(r['strategy_settings_changed'])
        self.assertEqual(r['results'][0]['status'],'INSUFFICIENT_INDEPENDENT_DATES')
        self.assertIsNone(r['results'][0]['selected_candidate']);self.assertEqual(r['quarantined_groups_excluded'],1)
    def test_holdout_changes_do_not_select_a_different_candidate(self):
        def run(net):return review({'trades':[{'record':row(i,net if i>=6 else 10)} for i in range(1,8)],'quarantine':[]},{'trade_records':[]},CONTRACT)
        a,b=run(10000),run(-10000)
        self.assertEqual(a['results'][0]['training_candidates'],b['results'][0]['training_candidates'])
        self.assertIsNone(a['results'][0]['selected_candidate']);self.assertIsNone(b['results'][0]['selected_candidate'])
    def test_stress_uses_additional_recorded_charges_not_invented_prices(self):
        m=metrics([row(1,10),row(2,-3)])
        self.assertEqual(m['recorded_net_pnl'],7);self.assertEqual(m['double_charge_stress_net'],3)
    def test_conflicting_training_identity_refuses(self):
        with self.assertRaises(ValueError):review({'trades':[{'record':row(1)},{'record':row(1)}],'quarantine':[]},{'trade_records':[]},CONTRACT)
if __name__=='__main__':unittest.main()
