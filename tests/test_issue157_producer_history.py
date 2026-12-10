"""Offline synthetic producer/archive lifecycle regressions."""
import json
import tempfile
import unittest
from pathlib import Path
from deploy import monitor_feed, daily_history

DAY = "2026-12-10"
def event(action, identity="one", minute=1, **extra):
    row = dict(event="SUITE_AUDIT", action=action, trade_id=identity,
               session_id=1, strategy="S1", underlying="NIFTY", symbol="NFO:TEST", qty=65,
               entry_premium=100, ts=f"{DAY}T10:{minute:02}:00+05:30")
    if action == "CLOSE":
        row.update(exit_premium=99, gross_pnl=-65, fees=25, net_pnl=-90, exit_type="SL")
    row.update(extra)
    return row

class ProducerHistory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.journal = self.root / (DAY + ".jsonl")
        self.archive = self.root / "history.json"
    def write(self, rows):
        self.journal.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    def save(self):
        result = daily_history.build_history(str(self.root), self.archive)
        self.archive.write_text(json.dumps(result), encoding="utf-8")
        return result["days"][0]
    def test_metadata_and_allowlist(self):
        self.write([event("OPEN", api_key="secret-sentinel", nested={"token":"secret-sentinel"}),
                    event("SL_UPDATE", minute=2, new_sl=110), event("CLOSE", minute=3)])
        d = monitor_feed.build(str(self.root), DAY)
        self.assertEqual(d["report_schema_version"], 2)
        self.assertEqual(len(d["trade_records"]), 1)
        self.assertEqual(len(d["trade_records"][0]["stop_updates"]), 1)
        self.assertEqual(d["report_day"]["net_pnl"], -90)
        self.assertNotIn("secret-sentinel", json.dumps(d))
        self.assertTrue(all("net_pnl" not in e for e in d["report_events"] if e.get("action") == "SL_UPDATE"))
        rec = self.save()
        self.assertEqual(rec["trade_records"], d["trade_records"])
        self.assertEqual(rec["report_events"], d["report_events"])
    def test_morning_afternoon_union_not_count_winner(self):
        self.write([event("OPEN"), event("CLOSE", minute=2)])
        self.save()
        self.write([event("OPEN", "two", 3), event("CLOSE", "two", 4)])
        rec = self.save()
        self.assertEqual({r["trade_id"] for r in rec["trade_records"]}, {"one", "two"})
        self.assertEqual(rec["net_pnl"], -180)
        self.assertEqual(rec["trades"], 2)
        self.assertEqual(self.save()["net_pnl"], -180)
    def test_open_to_close_and_stop_lifecycle_union(self):
        self.write([event("OPEN", sl=70)])
        self.save()
        self.write([event("SL_UPDATE", minute=2, new_sl=110), event("CLOSE", minute=3)])
        rec = self.save()
        self.assertEqual(rec["trades"], 1)
        self.assertEqual(rec["unresolved_positions"], [])
        self.assertEqual(len(rec["trade_records"]), 1)
        self.assertEqual(rec["trade_records"][0]["current_stop_loss"], 110)
    def test_unknown_and_zero_canonical_money(self):
        self.write([event("OPEN"), event("CLOSE", minute=2, net_pnl=None)])
        rec = self.save()
        self.assertIsNone(rec["report_day"]["net_pnl"])
        self.assertIsNone(rec["trade_records"][0]["net_pnl"])
        self.write([event("OPEN", "two", 3), event("CLOSE", "two", 4, gross_pnl=0, fees=0, net_pnl=0)])
        rec = self.save()
        self.assertIsNone(rec["report_day"]["net_pnl"])
        self.assertEqual(next(r for r in rec["trade_records"] if r["trade_id"]=="two")["net_pnl"], 0)
    def test_conflicting_identity_quarantined(self):
        self.write([event("OPEN"), event("CLOSE", minute=2)])
        self.save()
        self.write([event("CLOSE", minute=2, net_pnl=625, gross_pnl=650)])
        rec = self.save()
        self.assertEqual(rec["reconciliation"]["status"], "CONFLICT")
        self.assertIsNone(rec["report_day"]["net_pnl"])
    def test_legacy_same_count_different_rows_rejected(self):
        self.archive.write_text(json.dumps({"days":[{"date":DAY,"trades":1,"net_pnl":-90,
            "trades_detail":[["10:02","OLD","OLD",100,99,"SL",-90]]}]}))
        before = self.archive.read_bytes()
        self.write([event("OPEN"), event("CLOSE", minute=2)])
        with self.assertRaisesRegex(ValueError, "reconciliation"):
            self.save()
        self.assertEqual(self.archive.read_bytes(), before)
    def test_missing_ids_cannot_silently_union_differing_rows(self):
        self.write([event("CLOSE", None, 2)])
        self.save()
        self.write([event("CLOSE", None, 3)])
        with self.assertRaisesRegex(ValueError, "reconciliation"):
            self.save()
    def test_source_alias_conflict_becomes_metadata_warning(self):
        self.write([event("OPEN"), event("CLOSE", minute=2, net_pnl_inr=123)])
        d = monitor_feed.build(str(self.root), DAY)
        self.assertEqual(d["reconciliation"]["status"], "CONFLICT")
        self.assertIsNone(d["report_day"]["net_pnl"])
    def test_malformed_source_never_claims_complete_coverage(self):
        self.write([event("OPEN"), event("CLOSE", minute=2)])
        with self.journal.open("a") as f: f.write("\nnot-json")
        d = monitor_feed.build(str(self.root), DAY)
        self.assertIn("INVALID_SOURCE_RECORDS", d["reconciliation"]["reasons"])
    def test_no_database_constructor(self):
        from unittest.mock import patch
        self.write([event("OPEN"), event("CLOSE", minute=2)])
        with patch("india_trader.db.AlgobaniDB.__init__", side_effect=AssertionError("DB write")):
            self.save()

    def test_terminal_snapshot_closes_earlier_archived_open(self):
        self.write([event("OPEN", sl=70)])
        self.save()
        self.write([event("CLOSE", minute=3), {"event":"SESSION_SUMMARY", "status":"COMPLETE"}])
        rec = self.save()
        self.assertEqual(rec["report_status"], "COMPLETE")
        self.assertEqual(rec["reconciliation"]["status"], "RECORDED")
    def test_archive_evidence_must_cover_stored_canonical_records(self):
        self.write([event("OPEN"), event("CLOSE", minute=2)])
        self.save()
        archive = json.loads(self.archive.read_text())
        archive["days"][0]["report_events"] = []
        self.archive.write_text(json.dumps(archive))
        with self.assertRaisesRegex(ValueError, "reconciliation"):
            self.save()
    def test_empty_latest_snapshot_keeps_known_archived_trades(self):
        self.write([event("OPEN"), event("CLOSE", minute=2)])
        self.save()
        self.write([])
        rec = self.save()
        self.assertEqual(rec["trades"], 1)
        self.assertEqual(rec["net_pnl"], -90)
    def test_unknown_legacy_replay_is_idempotent(self):
        self.write([event("CLOSE", None, 2)])
        first = self.save()
        second = self.save()
        self.assertEqual(first["report_day"], second["report_day"])
        self.assertEqual(second["trades"], 1)

    def test_same_basename_unidentified_sources_stay_distinct(self):
        other = self.root / "other"
        other.mkdir()
        self.write([event("CLOSE", None, 2)])
        (other / self.journal.name).write_bytes(self.journal.read_bytes())
        d = monitor_feed.build([str(self.root), str(other)], DAY)
        self.assertEqual(len(d["trade_records"]), 2)
        self.assertEqual(d["report_day"]["recorded_net_pnl"], -180)
    def test_actual_multiple_sessions_reported(self):
        self.write([event("OPEN"), event("CLOSE", minute=2),
                    event("OPEN", "two", 3, session_id=2), event("CLOSE", "two", 4, session_id=2)])
        d = monitor_feed.build(str(self.root), DAY)
        self.assertEqual(d["report_scope"]["session_ids"], [1,2])
        self.assertIn("MULTIPLE_RECORDED_SESSIONS", d["reconciliation"]["reasons"])
    def test_missing_session_coverage_is_explicit(self):
        self.write([event("OPEN", session_id=None), event("CLOSE", minute=2, session_id=None)])
        d = monitor_feed.build(str(self.root), DAY)
        self.assertIn("SESSION_COVERAGE_UNCONFIRMED", d["reconciliation"]["reasons"])
    def test_companion_evidence_is_opt_in_and_only_known_id_stops(self):
        self.write([event("OPEN", sl=70), event("CLOSE", minute=3)])
        companion = self.root / "ledger.jsonl"
        companion.write_text("\n".join(json.dumps(r) for r in [
            dict(type="SL_UPDATE",trade_id="one",timestamp=DAY+"T10:02:00+05:30",new_sl=110,net_pnl=888888),
            dict(type="SL_UPDATE",trade_id="unrelated",new_sl=999),
            dict(type="CLOSE",trade_id="one",net_pnl=999999,token="secret-sentinel")]))
        self.assertEqual(monitor_feed.build(str(self.root),DAY)["trade_records"][0]["stop_updates"], [])
        d = monitor_feed.build(str(self.root), DAY, report_evidence_paths=[companion])
        self.assertEqual(len(d["trade_records"]), 1)
        self.assertEqual(len(d["trade_records"][0]["stop_updates"]), 1)
        self.assertEqual(d["report_day"]["net_pnl"], -90)
        self.assertNotIn("secret-sentinel", json.dumps(d))
        self.assertTrue(all("net_pnl" not in e for e in d["report_events"] if e.get("action") == "SL_UPDATE"))

    def test_nonfinite_events_and_prices_serialize_as_strict_json(self):
        for bad in (float("nan"), float("inf"), -float("inf")):
            with self.subTest(value=str(bad)):
                self.write([event("OPEN", entry_premium=bad, sl=bad),
                            event("CLOSE", minute=2, exit_premium=bad, net_pnl=bad,
                                  fees={"total":bad}),
                            {"event":"QUOTE_SNAPSHOT","symbol":"NFO:TEST","last":bad}])
                raw = self.journal.read_bytes()
                d = monitor_feed.build(str(self.root), DAY)
                json.dumps(d, allow_nan=False)
                self.assertIsNone(d["report_day"]["net_pnl"])
                self.assertEqual(d["reconciliation"]["status"], "CONFLICT")
                self.assertIn("INVALID_SOURCE_RECORDS", d["reconciliation"]["reasons"])
                self.assertTrue(all(e.get("_conflict") for e in d["report_events"]))
                self.assertIsNone(d["history"][0][4])
                self.assertIsNone(d["history"][0][6])
                rec = self.save()
                json.dumps(rec, allow_nan=False)
                self.assertIsNone(rec["report_day"]["net_pnl"])
                json.dumps(self.save(), allow_nan=False)
                self.assertEqual(self.journal.read_bytes(), raw)
                self.archive.unlink()
    def test_direct_metadata_nonfinite_and_string_pnl_guard(self):
        d = monitor_feed.execution_metadata([event("OPEN"), event("CLOSE", minute=2, net_pnl=float("nan"))],DAY)
        json.dumps(d, allow_nan=False)
        self.assertIsNone(d["report_day"]["net_pnl"])
        self.assertIn("INVALID_SOURCE_RECORDS", d["reconciliation"]["reasons"])
        self.assertTrue(d["report_events"][1]["_conflict"])
        for value in ("NaN", "Infinity", "-Infinity", True):
            self.assertIsNone(monitor_feed._pnl({"net_pnl":value}))
    def test_legacy_open_price_nonfinite_is_null(self):
        self.write([event("OPEN", entry_premium=float("nan"),tp=float("inf")),
                    {"event":"QUOTE_SNAPSHOT", "symbol":"NFO:TEST", "last":float("inf")}])
        d = monitor_feed.build(str(self.root),DAY)
        json.dumps(d,allow_nan=False)
        self.assertIsNone(d["open_positions"][0]["ltp"])
        self.assertIsNone(d["open_positions"][0]["entry"])

    def test_stale_or_misaligned_archive_scope_requires_reconciliation(self):
        self.write([event("OPEN"), event("CLOSE", minute=2)])
        self.save()
        original = json.loads(self.archive.read_text())
        for scope in ({"kind":"SESSION", "date":DAY, "session_ids":[1]},
                      {"kind":"DAY", "date":"2026-12-09", "session_ids":[1]},
                      {"kind":"DAY", "date":DAY, "session_ids":[2]}, None):
            with self.subTest(scope=scope):
                value = json.loads(json.dumps(original))
                value["days"][0]["report_scope"] = scope
                self.archive.write_text(json.dumps(value))
                before = self.archive.read_bytes()
                with self.assertRaisesRegex(ValueError, "reconciliation"):
                    self.save()
                self.assertEqual(self.archive.read_bytes(), before)
    def test_original_source_error_reasons_survive_union(self):
        self.write([event("OPEN"), event("CLOSE", minute=2)])
        self.save()
        value = json.loads(self.archive.read_text())
        rec = value["days"][0]
        rec["reconciliation"]["reasons"].extend(["INVALID_SOURCE_RECORDS", "SOURCE_READ_ERROR"])
        rec["reconciliation"]["status"] = "REQUIRED"
        self.archive.write_text(json.dumps(value))
        self.write([event("OPEN", "two", 3), event("CLOSE", "two", 4)])
        rec = self.save()
        self.assertIn("INVALID_SOURCE_RECORDS", rec["reconciliation"]["reasons"])
        self.assertIn("SOURCE_READ_ERROR", rec["reconciliation"]["reasons"])
        self.assertEqual(rec["reconciliation"]["status"], "REQUIRED")
