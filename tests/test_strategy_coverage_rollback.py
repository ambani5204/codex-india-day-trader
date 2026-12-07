"""Rollback rehearsal for reporting wiring; archive helpers remain inert."""
import json,subprocess,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class ReportingRollback(unittest.TestCase):
    def test_rollback_rehearsal(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            def git(*args):return subprocess.check_output(["git","-C",tmp,*args],text=True).strip()
            git("init","-q");git("config","user.name","rollback-test");git("config","user.email","test@invalid.example")
            (p/"report.py").write_text("original")
            (p/"archive.jsonl").write_text("preserved")
            git("add",".");git("commit","-qm","base")
            (p/"report.py").write_text("new reporting")
            git("add",".");git("commit","-qm","wiring")
            sha=git("rev-parse","HEAD")
            (p/"ops").mkdir()
            (p/"ops/rollback_manifest.json").write_text(json.dumps({"changes":{"CHG-20261207-1440":{"kind":"git-only","commit":sha}}}))
            git("add",".");git("commit","-qm","manifest")
            r=subprocess.run([sys.executable,str(ROOT/"scripts/rollback"),"--to","CHG-20261207-1440","--repo",tmp],capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stderr)
            self.assertEqual((p/"report.py").read_text(),"original")
            self.assertEqual((p/"archive.jsonl").read_text(),"preserved")
