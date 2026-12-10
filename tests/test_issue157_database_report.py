import tempfile
import unittest
from pathlib import Path

from india_trader.db import AlgobaniDB


class DatabaseReport(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=AlgobaniDB(Path(self.tmp.name)/"state.sqlite3")
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self.db.close)
        self.sid=self.db.start_session("2026-12-10","2026-12-10T10:00:00+05:30",["S1"],"50000")

    def row(self, action, identity="one", minute=1, **extra):
        values=dict(strategy="S1",market="NIFTY",action=action,ts=f"2026-12-10T10:{minute:02}:00+05:30",
                    symbol="NFO:TEST",qty=65,entry_premium=100)
        if identity is not None: values["trade_id"]=identity
        values.update(extra)
        self.db.record_trade(self.sid,**values)

    def close(self, identity="one",minute=2,**extra):
        self.row("CLOSE",identity,minute,exit_premium=99,gross_pnl=-65,fees=25,net_pnl=-90,exit_type="SL",**extra)

    def test_same_contract_reentry_remains_open(self):
        self.row("OPEN");self.close();self.row("OPEN","two",3)
        report=self.db.session_summary(self.sid)
        self.assertEqual(len(report["open_positions"]),1)
        self.assertEqual(report["open_positions"][0]["trade_id"],"two")

    def test_same_identity_replay_counts_once(self):
        self.row("OPEN");self.close();self.close()
        report=self.db.session_summary(self.sid)
        self.assertEqual(report["day"]["trades"],1)
        self.assertEqual(report["day"]["recorded_net_pnl"],-90)
        self.assertEqual(report["reconciliation"]["duplicate_replays"],1)

    def test_zero_is_known_and_missing_pnl_is_not_zero(self):
        self.row("OPEN")
        self.row("CLOSE",minute=2,exit_premium=100,gross_pnl=0,fees=0,net_pnl=0,exit_type="MANUAL_EXIT")
        report=self.db.session_summary(self.sid)
        self.assertEqual(report["history"][0][6],0)
        self.row("OPEN","two",3)
        self.row("CLOSE","two",4,exit_premium=99,net_pnl=None)
        self.assertIsNone(self.db.session_summary(self.sid)["day"]["net_pnl"])

    def test_stop_audit_updates_original_position_without_charge(self):
        self.row("OPEN",sl=70,tp=150)
        self.db.record_event(self.sid,"2026-12-10T10:02:00+05:30","SL_UPDATE",
                             {"trade_id":"one","strategy":"S1","underlying":"NIFTY","symbol":"NFO:TEST","new_sl":110})
        report=self.db.session_summary(self.sid)
        self.assertEqual(report["open_positions"][0]["sl"],110)
        self.assertEqual(report["day"]["trades"],0)
        self.assertEqual(len(report["trade_records"]),1)

    def test_conflicting_identity_is_quarantined(self):
        self.row("OPEN");self.close()
        self.row("CLOSE",minute=2,exit_premium=110,gross_pnl=650,fees=25,net_pnl=625)
        report=self.db.session_summary(self.sid)
        self.assertEqual(report["reconciliation"]["status"],"CONFLICT")
        self.assertIsNone(report["day"]["net_pnl"])
        self.assertEqual(report["trade_records"][0]["status"],"RECOVERY_REQUIRED")

    def test_missing_identity_retains_loss_but_is_not_reconciled(self):
        self.close(None)
        report=self.db.session_summary(self.sid)
        self.assertEqual(report["day"]["recorded_net_pnl"],-90)
        self.assertEqual(report["reconciliation"]["status"],"REQUIRED")
        self.assertIsNone(report["trade_records"][0]["trade_id"])

    def test_unknown_session_is_not_a_zero_trade_day(self):
        report=self.db.session_summary(999)
        self.assertEqual(report["status"],"NO_SESSION")
        self.assertIsNone(report["day"]["net_pnl"])

    def test_all_trailing_events_form_one_trade_with_one_charge(self):
        self.row("OPEN",sl=70,tp=150)
        for minute,stop in ((2,110),(3,120)):
            self.db.record_event(self.sid,f"2026-12-10T10:{minute:02}:00+05:30","SL_UPDATE",
                                 {"trade_id":"one","strategy":"S1","underlying":"NIFTY","symbol":"NFO:TEST","new_sl":stop})
        self.close(minute=4)
        self.close(minute=4)
        report=self.db.session_summary(self.sid)
        self.assertEqual(len(report["trade_records"]),1)
        record=report["trade_records"][0]
        self.assertEqual(record["trade_id"],"one")
        self.assertEqual(len(record["stop_updates"]),2)
        self.assertEqual([e["action"] for e in record["event_timeline"]],["OPEN","SL_UPDATE","SL_UPDATE","CLOSE"])
        self.assertEqual(report["day"]["trades"],1)
        self.assertEqual(report["day"]["options_charges"],25)
        self.assertEqual(report["day"]["net_pnl"],-90)

    def test_exact_receipt_links_identity_without_mutating_database(self):
        self.row("OPEN",None,1)
        self.close(None,2)
        receipts=[{"event":"SUITE_AUDIT","action":"OPEN","trade_id":"one","strategy":"S1","underlying":"NIFTY","symbol":"NFO:TEST","qty":65,"entry_premium":100,"ts":"2026-12-10T10:01:00+05:30"},
                  {"event":"SUITE_AUDIT","action":"CLOSE","trade_id":"one","strategy":"S1","underlying":"NIFTY","symbol":"NFO:TEST","qty":65,"entry_premium":100,"exit_premium":99,"gross_pnl":-65,"fees":25,"net_pnl":-90,"exit_type":"SL","ts":"2026-12-10T10:02:00+05:30"}]
        report=self.db.session_summary(self.sid,receipt_events=receipts)
        self.assertEqual(len(report["trade_records"]),1)
        self.assertEqual(report["trade_records"][0]["trade_id"],"one")
        self.assertTrue(all(row["extra"] is None for row in self.db.get_trades(self.sid)))

    def test_ambiguous_receipt_does_not_choose_trade_id(self):
        self.row("OPEN",None,1)
        row={"event":"SUITE_AUDIT","action":"OPEN","strategy":"S1","underlying":"NIFTY","symbol":"NFO:TEST","qty":65,"entry_premium":100,"ts":"2026-12-10T10:01:00+05:30"}
        report=self.db.session_summary(self.sid,receipt_events=[{**row,"trade_id":"one"},{**row,"trade_id":"two"}])
        self.assertIsNone(report["trade_records"][0]["trade_id"])
        self.assertEqual(report["reconciliation"]["status"],"REQUIRED")

    def test_conflicting_receipt_owner_cannot_assign_missing_identity(self):
        self.row("OPEN",None,1)
        base={"event":"SUITE_AUDIT","action":"OPEN","trade_id":"one","strategy":"S1","underlying":"NIFTY","symbol":"NFO:TEST","qty":65,"entry_premium":100,"ts":"2026-12-10T10:01:00+05:30"}
        report=self.db.session_summary(self.sid,receipt_events=[{**base,"engine_instance_id":"A"},{**base,"engine_instance_id":"B"}])
        self.assertIsNone(report["trade_records"][0]["trade_id"])
        self.assertEqual(report["reconciliation"]["status"],"CONFLICT")

    def test_read_only_report_preserves_file_and_rejects_writes(self):
        import hashlib,sqlite3
        self.row("OPEN"); self.close()
        self.db.close()
        path=Path(self.tmp.name)/"state.sqlite3"
        before=hashlib.sha256(path.read_bytes()).hexdigest()
        with AlgobaniDB(path,read_only=True) as reader:
            self.assertEqual(reader.session_summary(self.sid)["day"]["net_pnl"],-90)
            self.assertEqual(reader.day_summary("2026-12-10")["day"]["trades"],1)
            with self.assertRaises(sqlite3.OperationalError):
                reader.record_event(self.sid,"2026-12-10T11:00:00+05:30","TEST")
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),before)

    def test_read_only_missing_file_never_creates_database(self):
        import sqlite3
        path=Path(self.tmp.name)/"missing"/"state.sqlite3"
        with self.assertRaises(sqlite3.OperationalError):
            AlgobaniDB(path,read_only=True)
        self.assertFalse(path.parent.exists())

    def test_same_receipt_identity_with_conflicting_financial_claims_is_not_linked(self):
        self.row("OPEN",None,1)
        base={"event":"SUITE_AUDIT","action":"OPEN","trade_id":"one","strategy":"S1","underlying":"NIFTY","symbol":"NFO:TEST","qty":65,"entry_premium":100,"ts":"2026-12-10T10:01:00+05:30"}
        report=self.db.session_summary(self.sid,receipt_events=[base,{**base,"entry_premium":101}])
        self.assertIsNone(report["trade_records"][0]["trade_id"])
        self.assertEqual(report["reconciliation"]["status"],"CONFLICT")

    def test_unknown_close_costs_require_reconciliation_without_erasing_loss(self):
        self.row("OPEN")
        self.row("CLOSE",minute=2,exit_premium=99,net_pnl=-90)
        report=self.db.session_summary(self.sid)
        self.assertEqual(report["day"]["recorded_net_pnl"],-90)
        self.assertEqual(report["reconciliation"]["status"],"REQUIRED")
        self.assertIn("COST_COMPONENTS_UNCONFIRMED",report["reconciliation"]["reasons"])

    def test_stop_replay_is_one_update_and_close_financials_count_once(self):
        self.row("OPEN",sl=70)
        update={"trade_id":"one","strategy":"S1","underlying":"NIFTY","symbol":"NFO:TEST","new_sl":110}
        for _ in range(2):
            self.db.record_event(self.sid,"2026-12-10T10:02:00+05:30","SL_UPDATE",update)
        self.close(minute=3)
        report=self.db.session_summary(self.sid)
        self.assertEqual(len(report["trade_records"][0]["stop_updates"]),1)
        self.assertEqual(report["day"]["net_pnl"],-90)
        self.assertEqual(report["day"]["options_charges"],25)

    def test_stop_after_close_is_retained_but_flagged(self):
        self.row("OPEN",sl=70);self.close(minute=2)
        self.db.record_event(self.sid,"2026-12-10T10:03:00+05:30","SL_UPDATE",
                             {"trade_id":"one","new_sl":110})
        report=self.db.session_summary(self.sid)
        self.assertIn("STOP_UPDATE_OUTSIDE_EXECUTION",report["reconciliation"]["reasons"])
        self.assertEqual(report["trade_records"][0]["current_stop_loss"],70)
        self.assertEqual(report["day"]["recorded_net_pnl"],-90)
        self.assertEqual(len(report["trade_records"][0]["stop_updates"]),1)

    def test_one_receipt_cannot_assign_two_unidentified_database_rows(self):
        self.close(None,2);self.close(None,2)
        receipt={"event":"SUITE_AUDIT","action":"CLOSE","trade_id":"one","strategy":"S1","underlying":"NIFTY","symbol":"NFO:TEST","qty":65,"entry_premium":100,"exit_premium":99,"gross_pnl":-65,"fees":25,"net_pnl":-90,"exit_type":"SL","ts":"2026-12-10T10:02:00+05:30"}
        report=self.db.session_summary(self.sid,receipt_events=[receipt])
        self.assertEqual(len(report["trade_records"]),2)
        self.assertTrue(all(r["trade_id"] is None for r in report["trade_records"]))
        self.assertEqual(report["day"]["recorded_net_pnl"],-180)

    def test_same_id_cross_phase_side_and_entry_conflicts_are_quarantined(self):
        self.row("OPEN","side",side=1)
        self.close("side",side=-1)
        self.row("OPEN","price",minute=3)
        self.close("price",minute=4,entry_premium=200)
        report=self.db.session_summary(self.sid)
        self.assertEqual(len(report["trade_records"]),2)
        self.assertTrue(all(r["identity_status"]=="CONFLICT" for r in report["trade_records"]))
        self.assertTrue(all(not r["realized_pnl_eligible"] for r in report["trade_records"]))
        self.assertIsNone(report["day"]["net_pnl"])
