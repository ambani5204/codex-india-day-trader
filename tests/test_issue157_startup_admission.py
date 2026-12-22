import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from india_trader.db import AlgobaniDB
from india_trader.session_runner import SessionRunner, paper_capital


class StartupAdmission(unittest.TestCase):
    def test_capital_baseline_is_finite_and_positive(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(paper_capital(),50000)
        for value in ("0","-1","nan","inf","bad"):
            with self.subTest(value=value), patch.dict("os.environ", {"ALGOBANI_CAPITAL_INR":value}):
                with self.assertRaises(ValueError): paper_capital()

    def _today_ist(self):
        import datetime as dt
        return dt.datetime.now(dt.timezone(dt.timedelta(hours=5,minutes=30))).strftime("%Y-%m-%d")

    def test_unfinished_or_unidentified_prior_sessions_block_start(self):
        # A session dated today that is still RUNNING may belong to a live
        # process, so a second session must never start alongside it.
        with tempfile.TemporaryDirectory() as tmp:
            with AlgobaniDB(Path(tmp)/"state.sqlite3") as db:
                today=self._today_ist()
                session=db.start_session(today,f"{today}T10:00:00+05:30",["S1"],"50000")
                runner=SessionRunner();runner.db=db
                with self.assertRaises(RuntimeError):runner._check_startup_admission()
                db.end_session(session,f"{today}T11:00:00+05:30","COMPLETE")
                runner._check_startup_admission()
                for action in ("OPEN","CLOSE"):
                    db.record_trade(session,action=action,ts=f"{today}T10:01:00+05:30",strategy="S1",market="NIFTY")
                with self.assertRaises(RuntimeError):runner._check_startup_admission()

    def test_prior_day_orphan_carrying_trades_still_blocks_start(self):
        # The integrity rule that matters: once a prior session holds trade
        # rows, reconciling it is a human decision. Retirement must not touch
        # it, however stale the row is.
        with tempfile.TemporaryDirectory() as tmp:
            with AlgobaniDB(Path(tmp)/"state.sqlite3") as db:
                session=db.start_session("2026-12-10","2026-12-10T10:00:00+05:30",["S1"],"50000")
                db.record_trade(session,action="OPEN",ts="2026-12-10T10:01:00+05:30",strategy="S1",market="NIFTY")
                runner=SessionRunner();runner.db=db
                with self.assertRaises(RuntimeError):runner._check_startup_admission()
                self.assertEqual(db.startup_blockers()[0]["status"],"RUNNING")

    def test_prior_day_orphan_without_trades_is_retired(self):
        # A hard kill leaves a RUNNING row with nothing in it. That must not
        # wedge every later session, so it is retired as STOPPED and startup
        # proceeds without anyone editing the database by hand.
        with tempfile.TemporaryDirectory() as tmp:
            with AlgobaniDB(Path(tmp)/"state.sqlite3") as db:
                db.start_session("2026-12-10","2026-12-10T10:00:00+05:30",["S1"],"50000")
                runner=SessionRunner();runner.db=db
                runner._check_startup_admission()
                self.assertEqual(db.startup_blockers(),[])

    def test_balanced_identified_completed_session_is_not_a_blocker(self):
        with tempfile.TemporaryDirectory() as tmp:
            with AlgobaniDB(Path(tmp)/"state.sqlite3") as db:
                session=db.start_session("2026-12-10","2026-12-10T10:00:00+05:30",["S1"],"50000")
                for action in ("OPEN","CLOSE"):
                    db.record_trade(session,action=action,ts="2026-12-10T10:01:00+05:30",strategy="S1",market="NIFTY",symbol="NFO:TEST",trade_id="one")
                db.end_session(session,"2026-12-10T11:00:00+05:30","COMPLETE")
                self.assertEqual(db.startup_blockers(),[])

    def test_admission_refusal_precedes_market_data_initialization(self):
        runner=SessionRunner()
        with patch("india_trader.session_runner.AlgobaniDB") as database, \
             patch("india_trader.session_runner.UpstoxReader") as broker:
            database.return_value.startup_blockers.return_value=[{"id":1,"reason":"UNFINISHED_SESSION"}]
            with self.assertRaises(RuntimeError):runner._init_components(Mock())
            broker.assert_not_called()

    def test_identified_but_mismatched_contract_blocks_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            with AlgobaniDB(Path(tmp)/"state.sqlite3") as db:
                session=db.start_session("2026-12-10","2026-12-10T10:00:00+05:30",["S1"],"50000")
                for action,symbol in (("OPEN","NFO:ONE"),("CLOSE","NFO:TWO")):
                    db.record_trade(session,action=action,ts="2026-12-10T10:01:00+05:30",strategy="S1",market="NIFTY",symbol=symbol,trade_id="one")
                db.end_session(session,"2026-12-10T11:00:00+05:30","COMPLETE")
                self.assertTrue(db.startup_blockers())
