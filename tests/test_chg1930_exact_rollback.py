"""Exact-content rollback rehearsal for CHG-20261203-1930, isolated fixture only."""
import json, subprocess, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
ID = "CHG-20261203-1930"
def git(root,*args):
    return subprocess.run(["git","-C",str(root),*args],check=True,text=True,capture_output=True).stdout.strip()
class ExactRollback(unittest.TestCase):
    def test_actual_mobile_change_reverts(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            git(root,"init","-q")
            git(root,"config","user.name","rollback rehearsal")
            git(root,"config","user.email","rollback@example.invalid")
            p=root/"mobile/www/index.html"; p.parent.mkdir(parents=True)
            before=(ROOT/"tests/fixtures/chg1930_before.html").read_bytes()
            p.write_bytes(before)
            git(root,"add",".");git(root,"commit","-qm","baseline")
            p.write_bytes((ROOT/"mobile/www/index.html").read_bytes())
            test=root/"tests/test_mobile_session_status.py";test.parent.mkdir()
            test.write_bytes((ROOT/"tests/test_mobile_session_status.py").read_bytes())
            git(root,"add",".");git(root,"commit","-qm","actual change")
            sha=git(root,"rev-parse","HEAD")
            manifest=root/"ops/rollback_manifest.json";manifest.parent.mkdir()
            manifest.write_text(json.dumps({"schema_version":1,"changes":{ID:{"kind":"git-only","commit":sha}}}))
            git(root,"add",".");git(root,"commit","-qm","register")
            pre=git(root,"rev-parse","HEAD")
            result=subprocess.run([sys.executable,str(ROOT/"scripts/rollback"),"--repo",str(root),"--to",ID],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(p.read_bytes(),before)
            self.assertFalse(test.exists())
            self.assertEqual(git(root,"status","--porcelain"),"")
            self.assertEqual(git(root,"rev-parse","restore-points/"+ID+"-"+pre[:12]),pre)
            print("CHG-20261203-1930 EXACT_ROLLBACK_VERIFIED")
