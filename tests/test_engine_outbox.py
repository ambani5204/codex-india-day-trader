"""Offline native engine observations; no broker/remote requests or real data."""
import datetime as dt
import hashlib
import json
import shutil
import subprocess
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

from india_trader.db import AlgobaniDB
from india_trader.engine_outbox import EngineObservationError, EngineTransport, TransportError


def observation(action="OPEN", **extra):
    base = dict(action=action, trade_id="explicit-one", engine_instance_id="engine-one",
                session_id="1", ts="2026-12-10T10:00:00+05:30", strategy="S1",
                underlying="NIFTY", symbol="NFO:SYNTHETIC", qty=1, side=1,
                entry_premium=100, sl=70, tp=150)
    if action == "CLOSE":
        base.update(ts="2026-12-10T10:02:00+05:30", exit_premium=110,
                    gross_pnl=10, fees=2, net_pnl=8, exit_type="MANUAL_EXIT")
    if action == "SL_UPDATE":
        base.update(ts="2026-12-10T10:01:00+05:30", old_sl=70, new_sl=90)
    base.update(extra)
    return base


class OutboxTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="engine-outbox-")
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "engine-spool.sqlite3"
        self.db = AlgobaniDB(self.path)
        self.addCleanup(self.db.close)
        self.sid = self.db.start_session("2026-12-10", "2026-12-10T09:50:00+05:30", ["S1"], "50000")

    def record(self, action="OPEN", **extra):
        return self.db.record_engine_observation(self.sid, observation(action, **extra))

    def test_native_lifecycle_and_outbox_commit_together_with_contiguous_sequence(self):
        self.record()
        self.record("SL_UPDATE")
        self.record("CLOSE")
        rows = self.db.engine_outbox.pending()
        self.assertEqual([r["action"] for r in rows], ["OPEN", "SL_UPDATE", "CLOSE"])
        self.assertEqual([r["event_sequence"] for r in rows], [1, 2, 3])
        self.assertEqual(len(self.db.get_trades(self.sid)), 2)
        self.assertEqual(len(self.db.get_events(self.sid, "SL_UPDATE")), 1)
        self.assertTrue(all(r["paper_only"] is True for r in rows))

    def test_restart_and_exact_local_replay_reuse_events_without_duplicate_trade(self):
        identity = self.record()
        self.assertEqual(self.record(), identity)
        self.assertEqual(len(self.db.get_trades(self.sid)), 1)
        before = self.db.engine_outbox.pending()
        self.db.close()
        self.db = AlgobaniDB(self.path)
        self.addCleanup(self.db.close)
        self.assertEqual(self.db.engine_outbox.pending(), before)

    def test_missing_identity_is_durable_quarantine_not_native_or_heuristic(self):
        for field in ("trade_id", "engine_instance_id", "session_id"):
            with self.subTest(field=field), self.assertRaises(EngineObservationError):
                self.record(**{field: None})
        self.assertEqual(self.db.engine_outbox.pending(), [])
        self.assertEqual(self.db.get_trades(self.sid), [])
        self.assertEqual(self.db.engine_outbox.quarantine_count(), 3)

    def test_orphan_close_and_reused_trade_identity_are_quarantined(self):
        with self.assertRaises(EngineObservationError):
            self.record("CLOSE")
        self.record()
        with self.assertRaises(EngineObservationError):
            self.record("CLOSE", engine_instance_id="different-engine")
        with self.assertRaises(EngineObservationError):
            self.record(entry_premium=101)
        self.assertEqual(len(self.db.engine_outbox.pending()), 1)

    def test_domain_write_failure_rolls_back_the_outbox_and_sequence(self):
        self.db._conn().execute("CREATE TRIGGER fail_engine BEFORE INSERT ON trades BEGIN SELECT RAISE(ABORT,'test failure'); END")
        with self.assertRaises(sqlite3.DatabaseError):
            self.record()
        self.assertEqual(self.db.engine_outbox.pending(), [])
        self.db._conn().execute("DROP TRIGGER fail_engine")
        self.assertEqual(self.record(), self.db.engine_outbox.pending()[0]["event_id"])
        self.assertEqual(self.db.engine_outbox.pending()[0]["event_sequence"], 1)

    def test_outbox_write_failure_rolls_back_the_domain_observation(self):
        self.db._conn().execute("CREATE TRIGGER fail_outbox BEFORE INSERT ON engine_outbox BEGIN SELECT RAISE(ABORT,'test failure'); END")
        with self.assertRaises(sqlite3.DatabaseError):self.record()
        self.assertEqual(self.db.get_trades(self.sid),[])
        self.assertEqual(self.db.engine_outbox.pending(),[])
        self.db._conn().execute("DROP TRIGGER fail_outbox")
        self.record()
        self.assertEqual(self.db.engine_outbox.pending()[0]["event_sequence"],1)

    def test_invalid_native_id_time_quantity_and_session_are_quarantined(self):
        for extra in ({"trade_id":"unsafe id"},{"ts":"2026-12-10 10:00:00+05:30"},{"qty":True},{"qty":2**53},{"side":True}):
            with self.subTest(extra=extra), self.assertRaises(EngineObservationError):self.record(**extra)
        with self.assertRaises(EngineObservationError):
            self.db.record_engine_observation(999,observation(session_id="999"))
        self.assertEqual(self.db.engine_outbox.pending(),[])

    @unittest.skipUnless(shutil.which("node"),"Node required for pure Worker protocol validation")
    def test_python_native_payloads_pass_actual_worker_validator_offline(self):
        self.record();self.record("SL_UPDATE");self.record("CLOSE")
        module=(Path(__file__).resolve().parents[1]/"cloudflare/worker/src/paper.js").as_uri()
        script="import {validateEvent} from "+json.dumps(module)+"; import fs from 'node:fs'; const rows=JSON.parse(fs.readFileSync(0,'utf8')); rows.forEach(validateEvent); console.log(rows.length);"
        result=subprocess.run([shutil.which("node"),"--input-type=module","-e",script],input=json.dumps(self.db.engine_outbox.pending()),capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(result.stdout.strip(),"3")

    def test_failed_ack_and_transport_retry_preserve_payload_and_cannot_skip_open(self):
        self.record()
        self.record("CLOSE")
        original = self.db.engine_outbox.pending()
        transport = Mock()
        transport.send.return_value = {"ok": True}  # HTTP success is not durable persistence evidence.
        self.assertEqual(self.db.engine_outbox.deliver(transport, now=1000), 0)
        self.assertEqual(self.db.engine_outbox.pending(), original)
        self.assertEqual(self.db.engine_outbox.deliver(transport, now=1000), 0)
        transport.send.assert_called_once()
        transport.send.return_value = dict(ok=True, persisted=True, acknowledged_event_ids=[r["event_id"] for r in original])
        self.assertEqual(self.db.engine_outbox.deliver(transport, now=2000), 2)
        self.assertEqual(transport.send.call_args.args[0], original)
        self.assertEqual(self.db.engine_outbox.pending(), [])

    def test_partial_ack_never_acknowledges_atomic_batch(self):
        self.record()
        self.record("CLOSE")
        rows = self.db.engine_outbox.pending()
        transport = Mock()
        transport.send.return_value = dict(ok=True, persisted=True, acknowledged_event_ids=[rows[0]["event_id"]])
        self.assertEqual(self.db.engine_outbox.deliver(transport, now=1000), 0)
        self.assertEqual(self.db.engine_outbox.pending(), rows)

    def test_legacy_rows_and_inference_are_never_scanned_or_uploaded(self):
        self.db.record_trade(self.sid, action="CLOSE", strategy="S1", market="NIFTY", ts=observation()["ts"])
        self.db.record_event(self.sid, observation()["ts"], "TRAIL_UPDATE", {"inferred": True})
        self.assertEqual(self.db.engine_outbox.pending(), [])

    def test_transport_requires_https_explicit_engine_token_and_never_redirects(self):
        for url in ("http://example.invalid/api/engine/events", "https://user:pass@example.invalid/api/engine/events", "https://example.invalid/api/engine/events?token=secret"):
            with self.assertRaises(ValueError):
                EngineTransport(url, "synthetic-token", opener=Mock())
        with self.assertRaises(ValueError):
            EngineTransport("https://example.invalid/api/engine/events", "", opener=Mock())
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.status = 200
        response.read.return_value = b'{"ok":true,"persisted":true,"acknowledged_event_ids":[]}'
        opener = Mock(return_value=response)
        transport = EngineTransport("https://example.invalid/api/engine/events", "synthetic-token", opener=opener, allowed_hosts={"example.invalid"})
        transport.send([])
        request = opener.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer synthetic-token")
        self.assertEqual(request.get_header("User-agent"), "AlgobaniPaperEngine/1.0")
        self.assertEqual(json.loads(request.data)["schema_version"], 1)

    def test_incompatible_canonical_database_is_refused_without_any_file_mutation(self):
        path = Path(self.tmp.name) / "canonical.db"
        conn = sqlite3.connect(path)
        conn.execute("CREATE TABLE trades(order_id TEXT NOT NULL, source_open_id TEXT NOT NULL, source_close_id TEXT NOT NULL) STRICT")
        conn.execute("INSERT INTO trades VALUES('synthetic','open','close')")
        conn.commit()
        conn.close()
        before = hashlib.sha256(path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(RuntimeError, "ENGINE_DB_SCHEMA_INCOMPATIBLE"):
            AlgobaniDB(path)
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), before)
        self.assertFalse(Path(str(path) + "-wal").exists())

    def test_installed_real_engine_hook_open_trail_close_delivers_exact_persisted_events(self):
        from dataclasses import replace
        from india_trader.session_runner import SessionRunner
        from india_trader.live_publisher import LivePublisher
        from india_trader.strategies.paper_exec import OptionQuote, PaperExecutionEngine
        from test_paper_exec import Provider, T, open_evt, RISK, KEY
        runner = SessionRunner()
        runner.db, runner.session_id = self.db, self.sid
        runner.engine = PaperExecutionEngine(Provider(OptionQuote("NFO:SYNTHETIC",99,100,"NFO"), [130,118]))
        transport = Mock()
        transport.send.side_effect = lambda events: dict(ok=True, persisted=True, acknowledged_event_ids=[r["event_id"] for r in events])
        runner.publisher = LivePublisher(self.db.engine_outbox, "2026-12-10", transport=transport)
        runner._install_engine_audit()
        risk = replace(RISK, qty=1, trail_start=20, trail_step=10)
        runner.engine.on_signal(open_evt(), "NIFTY", risk, T(10,0))
        runner.engine.on_tick(T(10,1), {KEY:risk})
        runner.engine.on_tick(T(10,2), {KEY:risk})
        events = self.db.engine_outbox.pending()
        self.assertEqual([r["action"] for r in events], ["OPEN","SL_UPDATE","CLOSE"])
        self.assertEqual([r["event_sequence"] for r in events], [1,2,3])
        self.assertEqual(len({r["trade_id"] for r in events}),1)
        self.assertTrue(all(r["engine_instance_id"] == runner.engine_instance_id for r in events))
        self.assertEqual(events[-1]["exit_type"], "TRAIL")
        self.assertIsNone(runner.engine.books[KEY].position)
        self.assertEqual(runner.publisher._do_push(),3)
        self.assertEqual(transport.send.call_args.args[0],events)
        self.assertEqual(self.db.engine_outbox.pending(),[])
        self.assertFalse(hasattr(runner.publisher,"_push_to_cf_kv"))
        self.assertFalse(hasattr(runner.publisher,"_push_to_github"))

    def test_new_spool_does_not_bypass_original_empty_running_orphan(self):
        from india_trader.session_runner import SessionRunner
        from test_paper_exec import T
        source = Path(self.tmp.name)/"original.sqlite3"
        with AlgobaniDB(source) as old:
            old.start_session("2026-12-10", T(10,0).isoformat(), ["S1"], "50000")
        runner = SessionRunner()
        runner.canonical_source_path = source
        spool = Path(self.tmp.name)/"new-spool.sqlite3"
        with patch.dict("os.environ", {"ALGOBANI_ENGINE_DB_PATH":str(spool)},clear=True), patch("india_trader.session_runner.UpstoxReader") as broker:
            with self.assertRaisesRegex(RuntimeError,"ENGINE_SOURCE_RECONCILIATION_REQUIRED"):
                runner._init_components(T(10,0))
            broker.assert_not_called()
        with AlgobaniDB(source,read_only=True) as old:
            self.assertEqual(old.get_session(1)["status"],"RUNNING")

    def test_missing_cloud_credential_refuses_before_any_market_data(self):
        from india_trader.session_runner import SessionRunner
        from test_paper_exec import T
        runner = SessionRunner()
        runner.canonical_source_path = Path(self.tmp.name)/"absent-source.sqlite3"
        with patch.dict("os.environ", {"ALGOBANI_ENGINE_DB_PATH":str(Path(self.tmp.name)/"new-spool.sqlite3")},clear=True), patch("india_trader.session_runner.UpstoxReader") as broker:
            with self.assertRaisesRegex(ValueError,"CF_ENGINE_INGEST_TOKEN_REQUIRED"):
                runner._init_components(T(10,0))
            broker.assert_not_called()

    def test_environment_alias_is_client_only_and_host_override_is_reviewed(self):
        with patch.dict("os.environ",{"CF_WORKER_AUTH_TOKEN":"synthetic-token"},clear=True):
            transport=EngineTransport.from_environment()
            self.assertEqual(transport.endpoint,"https://algobani-monitor-api.ambanihimanshupatidar.workers.dev/api/engine/events")
        with patch.dict("os.environ",{"CF_WORKER_AUTH_TOKEN":"synthetic-token","CF_WORKER_BASE_URL":"https://unreviewed.invalid"},clear=True):
            with self.assertRaises(ValueError):EngineTransport.from_environment()
        with patch.dict("os.environ",{"CF_ENGINE_INGEST_TOKEN":"synthetic-token","CF_WORKER_BASE_URL":"https://staging.invalid","CF_ENGINE_INGEST_ALLOWED_HOSTS":"staging.invalid"},clear=True):
            self.assertEqual(EngineTransport.from_environment().endpoint,"https://staging.invalid/api/engine/events")

    def test_redirect_and_exception_text_never_escape_as_credentials(self):
        from india_trader.engine_outbox import _NoRedirect
        with self.assertRaisesRegex(TransportError,"REDIRECT_REFUSED"):
            _NoRedirect().redirect_request(None,None,302,"",{},"https://other.invalid")
        opener=Mock(side_effect=RuntimeError("synthetic-token must never be logged"))
        transport=EngineTransport("https://algobani-monitor-api.ambanihimanshupatidar.workers.dev/api/engine/events","synthetic-token",opener=opener)
        with self.assertRaisesRegex(TransportError,"^TRANSPORT_FAILED$"):
            transport.send([])


if __name__ == "__main__":
    unittest.main()
