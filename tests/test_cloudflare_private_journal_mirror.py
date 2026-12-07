import importlib.util,pathlib,sqlite3,unittest
p=pathlib.Path(__file__).resolve().parents[1]/"deploy/cloudflare_private_journal_mirror.py"
spec=importlib.util.spec_from_file_location("mirror",p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class PrivateMirror(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:");self.db.row_factory=sqlite3.Row
        for sql in m.SCHEMA:self.db.execute(sql)
        self.path="journals/2026-12-04/2026-12-04_NIFTY.jsonl";self.data=b'{"event":"TEST"}\n'*2000;self.sha=m.blob_sha(self.data)
    def tearDown(self):self.db.close()
    def query(self,sql,params=()):
        return [dict(r) for r in self.db.execute(sql,params).fetchall()]
    def test_exact_replay(self):
        self.assertEqual(m.mirror(self.query,self.path,self.sha,self.data),len(self.data))
        self.assertEqual(m.mirror(self.query,self.path,self.sha,self.data),len(self.data))
        self.assertEqual(len(self.query("SELECT * FROM journal_manifests")),1)
        self.assertGreater(len(self.query("SELECT * FROM journal_chunks")),1)
        with self.assertRaises(sqlite3.IntegrityError):self.db.execute("DELETE FROM journal_chunks")
    def test_conflict(self):
        with self.assertRaises(ValueError):m.mirror(self.query,self.path,"0"*40,self.data)
        self.db.execute("INSERT INTO journal_chunks VALUES(?,?,?,?)",(self.path,self.sha,0,"bad"))
        with self.assertRaises(ValueError):m.mirror(self.query,self.path,self.sha,self.data)
        self.assertEqual(self.query("SELECT * FROM journal_manifests"),[])
