"""Offline synthetic fixtures only; no production data or credentials."""
import json,tempfile,unittest
from pathlib import Path
from deploy.history_recovery import recover,package

def lifecycle(trade_id='one',strategy='S1',entry='2026-12-09T10:00:00+05:30',exit='2026-12-09T10:10:00+05:30'):
    return [
      {'event':'SESSION_START','session':'test','capital':50000,'mode':'PAPER_ONLY_NO_ORDERS'},
      {'type':'OPEN','trade_id':trade_id,'ts':entry,'strategy':strategy,'underlying':'NIFTY','symbol':'NFO:TEST_PE','buy_price':100,'qty':20,'sl':90,'tp':120},
      {'type':'SL_UPDATE','trade_id':trade_id,'ts':'2026-12-09T10:05:00+05:30','strategy':strategy,'symbol':'NFO:TEST_PE','old_sl':90,'new_sl':105},
      {'type':'CLOSE','trade_id':trade_id,'ts':exit,'strategy':strategy,'underlying':'NIFTY','symbol':'NFO:TEST_PE','buy_price':100,'sell_price':110,'qty':20,'exit_reason':'TRAIL','gross_pnl':200,'fees':10,'net_pnl':190}]

class HistoryRecoveryTests(unittest.TestCase):
    def run_recovery(self,documents,current=()):
        with tempfile.TemporaryDirectory() as td:
            files=[]
            for index,rows in enumerate(documents):
                p=Path(td)/f'{index}.jsonl';p.write_text('\n'.join(json.dumps(x) if isinstance(x,dict) else x for x in rows),encoding='utf-8');files.append((str(index),p))
            return recover(files,current)

    def test_trail_is_one_trade_with_child_update_and_close(self):
        r=self.run_recovery([lifecycle()]);self.assertEqual(len(r['trades']),1)
        t=r['trades'][0];self.assertEqual([e['action'] for e in t['events']],['OPEN','SL_UPDATE','CLOSE'])
        self.assertEqual(t['record']['exit_reason'],'TRAIL');self.assertEqual(t['record']['net_pnl'],190)
        self.assertFalse(t['record']['realized_pnl_eligible'])

    def test_repeated_journal_copy_counts_once(self):
        r=self.run_recovery([lifecycle(),lifecycle()]);self.assertEqual(len(r['trades']),1);self.assertEqual(len(r['trades'][0]['events']),3)

    def test_distinct_same_strategy_overlapping_ids_are_not_arbitrarily_merged(self):
        second=lifecycle('two',entry='2026-12-09T10:01:00+05:30',exit='2026-12-09T10:11:00+05:30')
        r=self.run_recovery([lifecycle(),second]);self.assertEqual(r['trades'],[])
        self.assertEqual(len(r['quarantine']),2)

    def test_reentry_after_close_remains_distinct(self):
        second=lifecycle('two',entry='2026-12-09T10:20:00+05:30',exit='2026-12-09T10:30:00+05:30')
        second[2]['ts']='2026-12-09T10:25:00+05:30'
        r=self.run_recovery([lifecycle(),second]);self.assertEqual(len(r['trades']),2)

    def test_missing_exit_is_not_fabricated(self):
        r=self.run_recovery([lifecycle()[:-1]]);self.assertEqual(r['trades'],[])
        self.assertIn('MISSING_OR_CONFLICTING_ENDPOINTS',r['quarantine'][0]['reasons'])

    def test_accounting_mismatch_rejects_profitable_and_losing_rows(self):
        rows=lifecycle();rows[-1]['net_pnl']=900
        self.assertEqual(self.run_recovery([rows])['trades'],[])
        rows[-1]['net_pnl']=-900
        self.assertEqual(self.run_recovery([rows])['trades'],[])

    def test_current_native_execution_is_never_restored_again(self):
        t=self.run_recovery([lifecycle()])['trades'][0]['record'];t['trade_id']='one'
        r=self.run_recovery([lifecycle()],current=[t]);self.assertEqual(r['trades'],[]);self.assertEqual(r['already_native'],1)

    def test_malformed_line_does_not_erase_neighbouring_executions(self):
        rows=lifecycle();rows.insert(2,'"}')
        r=self.run_recovery([rows]);self.assertEqual(len(r['trades']),1);self.assertEqual(r['issues'][0]['reason'],'MALFORMED_JSON')

    def test_packaging_is_deterministic_and_rollback_only_changes_batch_visibility(self):
        r=self.run_recovery([lifecycle()]);a=package(r,'2026-12-09');b=package(r,'2026-12-09')
        self.assertEqual(a,b);self.assertEqual(a['trades'],1);self.assertEqual(a['events'],3)
        self.assertIn("status='REVERSED'",a['rollback']);self.assertNotIn('DELETE',a['rollback'])

    def test_demo_data_and_decreasing_stop_are_not_admitted(self):
        rows=lifecycle();rows[0]['mode']='SYNTHETIC_DEMO'
        self.assertEqual(self.run_recovery([rows])['trades'],[])
        rows=lifecycle();rows[2]['new_sl']=85
        self.assertEqual(self.run_recovery([rows])['trades'],[])

if __name__=='__main__':unittest.main()
