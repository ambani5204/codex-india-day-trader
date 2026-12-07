import importlib.util
import pathlib
import sqlite3
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
p=ROOT/"cloudflare/control-plane/import_history.py"
spec=importlib.util.spec_from_file_location("import_history",p)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class D1Import(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:");self.db.row_factory=sqlite3.Row
        self.db.executescript((ROOT/"cloudflare/control-plane/migrations/0001_stage.sql").read_text())
        self.rows=[{"date":"2026-12-03","source_sha":m.PIN,"trades":2,"unresolved_positions":[{"time":"13:35","sl":670.85,"tp":999.2}]}]
    def tearDown(self): self.db.close()
    def query(self,sql,params):
        return [dict(r) for r in self.db.execute(sql,params).fetchall()]
    def test_insert_and_idempotent_readback(self):
        self.assertEqual(m.apply(self.query,self.rows),1)
        self.assertEqual(m.apply(self.query,self.rows),0)
    def test_conflict_refuses_writes(self):
        self.db.execute("INSERT INTO daily_snapshots(session_date,source_sha,report) VALUES(?,?,?)",("2026-12-03",m.PIN,"{}"))
        with self.assertRaises(ValueError):m.apply(self.query,self.rows)
        self.assertEqual(self.db.execute("SELECT report FROM daily_snapshots").fetchone()[0],"{}")
    def test_failed_readback_detected(self):
        def broken(sql,params): return []
        with self.assertRaises(ValueError):m.apply(broken,self.rows)
