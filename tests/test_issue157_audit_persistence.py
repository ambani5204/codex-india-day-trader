import unittest
from unittest.mock import Mock
from test_paper_exec import T, open_evt, RISK, KEY, Provider
from india_trader.session_runner import SessionRunner
from india_trader.strategies.paper_exec import OptionQuote, PaperExecutionEngine


class AuditPersistence(unittest.TestCase):
    def runner(self):
        runner=SessionRunner()
        runner.session_id=1
        runner.db=Mock()
        runner.engine=PaperExecutionEngine(Provider(OptionQuote("NFO:TEST",99,100,"NFO"),[150]))
        return runner

    def test_stop_update_is_audit_only(self):
        runner=self.runner()
        row={"action":"SL_UPDATE","trade_id":"one","ts":T(10,1).isoformat(),"new_sl":110}
        self.assertTrue(runner._persist_engine_audit(row))
        runner.db.record_trade.assert_not_called()
        runner.db.record_engine_observation.assert_called_once_with(1,row)

    def test_failure_blocks_new_entries_but_existing_exit_runs(self):
        runner=self.runner()
        engine=runner.engine
        engine.on_signal(open_evt(),"NIFTY",RISK,T(10,0))
        runner.db.record_engine_observation.side_effect=OSError("simulated disk failure")
        self.assertFalse(runner._persist_engine_audit({"action":"CLOSE","ts":T(10,1).isoformat()}))
        self.assertTrue(engine.persistence_unsafe)
        engine.on_tick(T(10,1),{KEY:RISK})
        self.assertIsNone(engine.books[KEY].position)
        engine.on_signal(open_evt(),"NIFTY",RISK,T(10,2))
        self.assertIsNone(engine.books[KEY].position)
        self.assertEqual(engine.audit[-1]["reason"],"PERSISTENCE_UNSAFE")

    def test_trade_identity_is_passed_to_sqlite_extra(self):
        runner=self.runner()
        row={"action":"OPEN","strategy":"S1","underlying":"NIFTY","ts":T(10,0).isoformat(),"trade_id":"one"}
        self.assertTrue(runner._persist_engine_audit(row))
        self.assertEqual(runner.db.record_engine_observation.call_args.args[1]["trade_id"],"one")

    def test_shutdown_does_not_mark_open_positions_complete(self):
        runner=self.runner()
        runner.engine.on_signal(open_evt(),"NIFTY",RISK,T(10,0))
        runner._write_journal=Mock()
        runner._shutdown(T(10,1))
        self.assertEqual(runner.db.end_session.call_args.args[2],"RECOVERY_REQUIRED")
        records=[call.args[0] for call in runner._write_journal.call_args_list]
        self.assertTrue(any(r.get("event")=="UNRESOLVED_POSITION" for r in records))
        self.assertIsNotNone(runner.engine.books[KEY].position)

    def test_actual_installed_hook_preserves_all_exit_paths_after_db_failure(self):
        from dataclasses import replace
        from india_trader.strategies.common import CLOSE
        for method in ("manual","signal","tick","eod","kill"):
            with self.subTest(method=method):
                runner=self.runner()
                runner.publisher=Mock()
                runner.db.record_engine_observation.side_effect=OSError("disk failure")
                runner._install_engine_audit()
                engine=runner.engine
                engine.on_signal(open_evt(),"NIFTY",RISK,T(10,0))
                self.assertIsNotNone(engine.books[KEY].position)
                self.assertTrue(engine.persistence_unsafe)
                symbol=engine.books[KEY].position.symbol
                if method=="manual": engine.manual_exit(open_evt().strategy,symbol,T(10,1))
                elif method=="signal": engine.on_signal(replace(open_evt(),action=CLOSE),"NIFTY",RISK,T(10,1))
                elif method=="eod": engine.on_tick(T(15,5),{KEY:RISK})
                elif method=="kill":
                    engine.set_kill();engine.on_tick(T(10,1),{KEY:RISK})
                else: engine.on_tick(T(10,1),{KEY:RISK})
                self.assertIsNone(engine.books[KEY].position)
                self.assertEqual(len([r for r in engine.audit if r["action"]=="CLOSE"]),1)
                engine.on_signal(open_evt(),"NIFTY",RISK,T(10,2))
                self.assertIsNone(engine.books[KEY].position)

    def test_real_journal_and_ledger_failures_leave_position_protected(self):
        import tempfile
        from pathlib import Path
        for sink in ("journal_write","journal_flush","ledger"):
            with self.subTest(sink=sink), tempfile.TemporaryDirectory() as tmp:
                engine=self.runner().engine
                if sink=="ledger": engine.set_ledger(Path(tmp))
                else:
                    stream=Mock()
                    getattr(stream,"write" if sink=="journal_write" else "flush").side_effect=OSError("disk failure")
                    engine._live_journal=stream
                engine.on_signal(open_evt(),"NIFTY",RISK,T(10,0))
                self.assertTrue(engine.persistence_unsafe)
                self.assertIsNotNone(engine.books[KEY].position)
                self.assertGreater(engine._committed_inr,0)
                engine.on_tick(T(10,1),{KEY:RISK})
                self.assertIsNone(engine.books[KEY].position)
                self.assertEqual(engine._committed_inr,0)

    def test_notification_failure_cannot_abort_close_accounting(self):
        runner=self.runner()
        runner.publisher=Mock()
        runner.publisher.notify.side_effect=RuntimeError("notification failure")
        runner._install_engine_audit()
        engine=runner.engine
        engine.on_signal(open_evt(),"NIFTY",RISK,T(10,0))
        symbol=engine.books[KEY].position.symbol
        self.assertTrue(engine.manual_exit(open_evt().strategy,symbol,T(10,1)))
        self.assertFalse(engine.manual_exit(open_evt().strategy,symbol,T(10,2)))
        self.assertEqual(len([r for r in engine.audit if r["action"]=="CLOSE"]),1)
        self.assertEqual(engine._committed_inr,0)
        self.assertTrue(engine.persistence_unsafe)
