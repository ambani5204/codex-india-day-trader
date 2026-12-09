import unittest, pathlib, subprocess, tempfile, json, sys
ROOT=pathlib.Path(__file__).resolve().parents[1]
ID="CHG-20261207-1205"
class CanaryContract(unittest.TestCase):
    def test_no_trading_or_secrets(self):
        s=(ROOT/".github/workflows/_deprecated/cloudflare-startup-canary.yml").read_text()
        self.assertIn("workflow_dispatch:",s)
        self.assertNotIn("schedule:",s)
        self.assertNotIn("secrets.",s)
        self.assertNotIn("checkout",s)
        self.assertIn("NO_TRADING",s)
        self.assertIn("contents: read",s)
    def test_source_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp)
            def git(*a):return subprocess.check_output(["git","-C",tmp,*a],text=True).strip()
            git("init","-q");git("config","user.name","test");git("config","user.email","test@invalid.example")
            (p/"baseline").write_text("retained")
            git("add",".");git("commit","-qm","base")
            (p/"canary.yml").write_text((ROOT/".github/workflows/_deprecated/cloudflare-startup-canary.yml").read_text())
            git("add",".");git("commit","-qm","canary")
            sha=git("rev-parse","HEAD")
            (p/"ops").mkdir();(p/"ops/rollback_manifest.json").write_text(json.dumps({"changes":{ID:{"kind":"git-only","commit":sha}}}))
            git("add",".");git("commit","-qm","manifest")
            r=subprocess.run([sys.executable,str(ROOT/"scripts/rollback"),"--to",ID,"--repo",tmp],capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stderr);self.assertFalse((p/"canary.yml").exists());self.assertEqual((p/"baseline").read_text(),"retained")
