"""Cloudflare staging control plane: local-only checks, no account or broker."""
import pathlib
import shutil
import sqlite3
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CF = ROOT / "cloudflare/control-plane"

class CloudflareStage(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.executescript((CF/"migrations/0001_stage.sql").read_text())

    def tearDown(self):
        self.db.close()

    def test_append_only_snapshots(self):
        self.db.execute("INSERT INTO daily_snapshots(session_date,source_sha,report) VALUES(?,?,?)",("2026-12-03","a"*40,"{}"))
        for q in ("DELETE FROM daily_snapshots","UPDATE daily_snapshots SET report='[]'"):
            with self.assertRaises(sqlite3.IntegrityError): self.db.execute(q)

    def test_one_lot_and_no_command_execution(self):
        q="INSERT INTO paper_commands(id,kind,payload) VALUES(?,?,?)"
        self.db.execute(q,("one","UPDATE_STRATEGY_SETTINGS",'{"lots":1}'))
        for payload in ('{"lots":2}','{"lots":1.5}','{"lots":"1"}'):
            with self.assertRaises(sqlite3.IntegrityError):
                self.db.execute(q,("bad","UPDATE_STRATEGY_SETTINGS",payload))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE paper_commands SET status='EXECUTED'")
        self.assertEqual(self.db.execute("SELECT status FROM paper_commands").fetchone()[0],"STAGED")

    @unittest.skipUnless(shutil.which("node"),"Node required")
    def test_worker_api_contract(self):
        subprocess.run(["node","--experimental-global-webcrypto","--test",str(CF/"worker.test.mjs")],check=True,capture_output=True,text=True)
