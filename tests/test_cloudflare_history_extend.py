import json,sqlite3,unittest
from deploy import cloudflare_history_extend as e
class Extension(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:");self.db.row_factory=sqlite3.Row
        self.db.execute("CREATE TABLE daily_snapshots(session_date TEXT,source_sha TEXT,report TEXT,UNIQUE(session_date,source_sha))")
        self.rows=[{"date":d,"source_sha":e.PIN,"trades":i} for i,d in enumerate(e.DATES)]
        for r in self.rows[:-1]:
            old=dict(r,source_sha=e.OLD)
            self.db.execute("INSERT INTO daily_snapshots VALUES(?,?,?)",(old["date"],e.OLD,json.dumps(old)))
    def tearDown(self):self.db.close()
    def query(self,sql,p):return [dict(r) for r in self.db.execute(sql,p).fetchall()]
    def test_append_and_exact_replay(self):
        self.assertEqual(e.apply(self.query,self.rows),1)
        self.assertEqual(e.apply(self.query,self.rows),0)
        self.assertEqual(len(self.query("SELECT * FROM daily_snapshots",[])),6)
    def test_conflict_refused(self):
        self.rows[0]["trades"]=999
        with self.assertRaises(ValueError):e.apply(self.query,self.rows)
        self.assertEqual(len(self.query("SELECT * FROM daily_snapshots",[])),5)
    def test_missing_baseline_refused(self):
        self.db.execute("DELETE FROM daily_snapshots WHERE session_date=?",(e.DATES[0],))
        with self.assertRaises(ValueError):e.apply(self.query,self.rows)
        self.assertEqual(len(self.query("SELECT * FROM daily_snapshots",[])),4)
