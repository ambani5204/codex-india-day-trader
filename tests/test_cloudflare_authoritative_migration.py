"""Offline real SQLite trigger/transaction tests; no Cloudflare calls or private fixtures committed."""
import json
import hashlib
import os
from pathlib import Path
import sqlite3
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / 'cloudflare/worker/migrations/0002_paper_engine_events.sql'
MODULE = (ROOT / 'cloudflare/worker/src/paper.js').as_uri()


def event(action='OPEN', **extra):
    row = dict(event_id='o', trade_id='native', engine_instance_id='engine', session_id='1',
               event_sequence=1, action=action, at='2026-12-11T10:00:00+05:30', paper_only=True,
               strategy='S1', market='NIFTY', symbol='NFO:TEST', side=1, qty=65)
    if action == 'OPEN':
        row.update(entry_premium=100, sl=70)
    elif action == 'SL_UPDATE':
        row.update(event_id='s', event_sequence=2, at='2026-12-11T10:01:00+05:30', old_sl=70, new_sl=90)
    else:
        row.update(event_id='c', event_sequence=3, at='2026-12-11T10:02:00+05:30',
                   exit_premium=99, gross_pnl=-65, fees=25, net_pnl=-90, exit_type='SL')
    row.update(extra)
    return row


def statements(events):
    # Use the actual JS request validator, fingerprint, SQL and binding order.
    script = f"""import {{validateEvent,digest,eventBindings,INSERT_EVENT}} from {json.dumps(MODULE)};
let raw='';for await(const chunk of process.stdin)raw+=chunk;
const result=[];for(const value of JSON.parse(raw)){{const row=validateEvent(value);result.push([INSERT_EVENT,eventBindings(row,await digest(row))]);}}
process.stdout.write(JSON.stringify(result));"""
    result = subprocess.run(['node', '--input-type=module', '-e', script], input=json.dumps(events),
                            capture_output=True, text=True, check=True, cwd=ROOT)
    return json.loads(result.stdout)


class PaperMigration(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript('CREATE TABLE canonical_trades(order_id TEXT PRIMARY KEY);'
                              'CREATE TABLE operational_marker(value TEXT);'
                              "INSERT INTO operational_marker VALUES('retained');")
        self.db.executescript(MIGRATION.read_text(encoding='utf-8'))

    def batch(self, rows):
        bound = statements(rows)
        with self.db:
            for sql, args in bound:
                self.db.execute(sql, args)

    def test_atomic_open_stop_close_and_exact_replay(self):
        self.batch([event(), event('SL_UPDATE'), event('CLOSE')])
        self.assertEqual(self.db.execute('SELECT status,current_sl,net_pnl,last_sequence FROM paper_engine_trades').fetchone(),
                         ('CLOSED', 90, -90, 3))
        self.batch([event(), event('SL_UPDATE'), event('CLOSE')])
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM paper_engine_events').fetchone()[0], 3)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM paper_engine_trades').fetchone()[0], 1)

    def test_conflicting_replay_never_overwrites(self):
        self.batch([event()])
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'EVENT_REPLAY_CONFLICT'):
            self.batch([event(entry_premium=101)])
        self.assertEqual(self.db.execute('SELECT entry_price FROM paper_engine_trades').fetchone()[0], 100)

    def test_late_batch_conflict_rolls_back_earlier_event_and_projection(self):
        self.batch([event()])
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'IDENTITY_CONFLICT'):
            self.batch([event('SL_UPDATE'), event('CLOSE', side=-1)])
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM paper_engine_events').fetchone()[0], 1)
        self.assertEqual(self.db.execute('SELECT current_sl,last_sequence,status FROM paper_engine_trades').fetchone(), (70, 1, 'OPEN'))

    def test_missing_open_sequence_gap_and_wrong_owner_rejected(self):
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'OPEN_REQUIRED'):
            self.batch([event('CLOSE')])
        self.batch([event()])
        for update, reason in ((event('SL_UPDATE',event_sequence=4), 'SEQUENCE_CONFLICT'),
                               (event('SL_UPDATE',engine_instance_id='other'), 'IDENTITY_CONFLICT'),
                               (event('SL_UPDATE',session_id='other'), 'IDENTITY_CONFLICT'),
                               (event('SL_UPDATE',qty=130), 'IDENTITY_CONFLICT'),
                               (event('SL_UPDATE',at='2026-12-11T09:59:00+05:30'), 'SEQUENCE_CONFLICT')):
            with self.subTest(reason=reason), self.assertRaisesRegex(sqlite3.IntegrityError, reason):
                self.batch([update])

    def test_stop_regression_old_stop_mismatch_and_after_close_rejected(self):
        self.batch([event()])
        for update in (event('SL_UPDATE',new_sl=60),event('SL_UPDATE',old_sl=69)):
            with self.assertRaisesRegex(sqlite3.IntegrityError, 'STOP_CONFLICT'):
                self.batch([update])
        self.batch([event('CLOSE',event_sequence=2)])
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'SEQUENCE_CONFLICT'):
            self.batch([event('SL_UPDATE',event_sequence=3,at='2026-12-11T10:03:00+05:30')])

    def test_import_collision_immutable_ledger_and_additive_schema(self):
        self.db.execute("INSERT INTO canonical_trades VALUES('imported')")
        self.db.commit()
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'IMPORTED_IDENTITY_COLLISION'):
            self.batch([event(trade_id='imported')])
        self.batch([event()])
        for sql in ('UPDATE paper_engine_events SET qty=130', 'DELETE FROM paper_engine_events'):
            with self.assertRaisesRegex(sqlite3.IntegrityError, 'IMMUTABLE_EVENT'):
                self.db.execute(sql)
        self.db.executescript(MIGRATION.read_text(encoding='utf-8'))
        self.assertEqual(self.db.execute('SELECT * FROM operational_marker').fetchall(), [('retained',)])
        self.assertEqual(self.db.execute('SELECT * FROM canonical_trades').fetchall(), [('imported',)])

    def test_unknown_pnl_is_not_zero_but_recorded_zero_is_preserved(self):
        self.batch([event(),event('CLOSE',event_sequence=2,gross_pnl=None,fees=None,net_pnl=None)])
        self.assertIsNone(self.db.execute('SELECT net_pnl FROM paper_engine_trades').fetchone()[0])
        self.batch([event(trade_id='zero',event_id='zero-o'),event('CLOSE',trade_id='zero',event_id='zero-c',event_sequence=2,exit_premium=100,gross_pnl=0,fees=0,net_pnl=0)])
        self.assertEqual(self.db.execute("SELECT net_pnl FROM paper_engine_trades WHERE trade_id='zero'").fetchone()[0], 0)

    def test_cross_phase_signal_entry_price_and_money_conflicts(self):
        self.batch([event(signal_id='signal-A')])
        for update in (event('CLOSE',event_sequence=2,signal_id='signal-B'),
                       event('CLOSE',event_sequence=2,entry_premium=200),
                       event('CLOSE',event_sequence=2,gross_pnl=650,fees=25,net_pnl=625)):
            with self.assertRaises(sqlite3.IntegrityError):
                self.batch([update])
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM paper_engine_events').fetchone()[0],1)

    def test_submillisecond_out_of_order_event_rejected(self):
        self.batch([event(at='2026-12-11T10:00:00.123457Z')])
        with self.assertRaisesRegex(sqlite3.IntegrityError,'SEQUENCE_CONFLICT'):
            self.batch([event('SL_UPDATE',at='2026-12-11T10:00:00.123456Z')])

    def test_native_sql_projection_roundtrips_through_worker_and_actual_app(self):
        self.batch([event(),event('SL_UPDATE'),event('CLOSE')])
        def rows(table):
            cursor=self.db.execute('SELECT * FROM '+table)
            names=[column[0] for column in cursor.description]
            return [dict(zip(names,row)) for row in cursor.fetchall()]
        payload=[[],[],rows('paper_engine_trades'),rows('paper_engine_events'),[],[],[{'count':0}],[],[],[],[]]
        app=(ROOT/'mobile/www/trade-report.js').as_uri()
        script=f"""import {{readDays}} from {json.dumps(MODULE)};
import {{createRequire}} from 'node:module';const require=createRequire(import.meta.url);
const TradeReport=require({json.dumps(str(ROOT/'mobile/www/trade-report.js'))});
let raw='';for await(const chunk of process.stdin)raw+=chunk;
const data=JSON.parse(raw),db={{prepare:sql=>({{sql}}),batch:async()=>data.map(results=>({{success:true,results}}))}};
const day=(await readDays({{PAPER_DB:db}}))[0],view=TradeReport.project(day);
process.stdout.write(JSON.stringify({{net:day.day.net_pnl,trades:day.day.trades,stop:day.trade_records[0].current_stop_loss,
 timeline:day.trade_records[0].event_timeline.length,eligible:day.trade_records[0].realized_pnl_eligible,
 partial:view.partial,engine_activity_verified:day.engine_activity_verified,last_event_at:day.last_event_at}}));"""
        result=subprocess.run(['node','--input-type=module','-e',script],input=json.dumps(payload),
                              capture_output=True,text=True,check=True,cwd=ROOT)
        view=json.loads(result.stdout)
        self.assertEqual({k:view[k] for k in ('net','trades','stop','timeline','eligible','partial','engine_activity_verified')},
                         {'net':-90,'trades':1,'stop':90,'timeline':3,'eligible':True,'partial':False,'engine_activity_verified':False})
        self.assertIsNotNone(view['last_event_at'])


if os.environ.get('ALGOBANI_D1_EXPORT'):
    class RealExportMigration(unittest.TestCase):
        def test_export_migrates_without_changing_existing_tables_or_rows(self):
            db = sqlite3.connect(':memory:')
            self.addCleanup(db.close)
            db.executescript(Path(os.environ['ALGOBANI_D1_EXPORT']).read_text(encoding='utf-8'))
            tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
            def fingerprint(name):
                return hashlib.sha256(json.dumps(db.execute('SELECT * FROM "'+name+'"').fetchall(),sort_keys=True).encode()).hexdigest()
            before = {name: fingerprint(name) for name in tables}
            db.executescript(MIGRATION.read_text(encoding='utf-8'))
            for name in tables:
                self.assertEqual(before[name],fingerprint(name),name)
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])
