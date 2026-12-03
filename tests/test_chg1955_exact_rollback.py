"""Exact-source rollback rehearsal for CHG-20261203-1955 (audit branch only)."""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
ID="CHG-20261203-1955"
FILES=[".github/workflows/cloud-ce-pe-paper-split.yml","deploy/mid_session_monitor_publisher.py","scripts/run_paper_session.sh","deploy/firebase_live_publisher.py"]
def git(root,*args):
    return subprocess.run(["git","-C",str(root),*args],check=True,text=True,capture_output=True).stdout.strip()
class ExactPublisherRollback(unittest.TestCase):
    def test_exact_files_and_modes_restore(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            git(root,"init","-q")
            git(root,"config","user.name","rollback rehearsal")
            git(root,"config","user.email","rollback@example.invalid")
            old={}
            for i,name in enumerate(FILES):
                p=root/name;p.parent.mkdir(parents=True,exist_ok=True)
                old[name]=(ROOT/f"tests/fixtures/chg1955_{i}.txt").read_bytes()
                p.write_bytes(old[name])
                if name.endswith(".sh"):p.chmod(0o755)
            git(root,"add",".");git(root,"commit","-qm","baseline")
            for name in FILES:
                (root/name).write_bytes((ROOT/name).read_bytes())
            extra=root/"tests/test_publisher_reliability.py";extra.parent.mkdir()
            extra.write_bytes((ROOT/"tests/test_publisher_reliability.py").read_bytes())
            git(root,"add",".");git(root,"commit","-qm","actual change")
            changed=git(root,"rev-parse","HEAD")
            manifest=root/"ops/rollback_manifest.json";manifest.parent.mkdir()
            manifest.write_text(json.dumps({"schema_version":1,"changes":{ID:{"kind":"git-only","commit":changed}}}))
            git(root,"add",".");git(root,"commit","-qm","register")
            before=git(root,"rev-parse","HEAD")
            p=subprocess.run([sys.executable,str(ROOT/"scripts/rollback"),"--repo",str(root),"--to",ID],capture_output=True,text=True)
            self.assertEqual(p.returncode,0,p.stderr)
            for name in FILES:self.assertEqual((root/name).read_bytes(),old[name])
            self.assertTrue(os.access(root/"scripts/run_paper_session.sh",os.X_OK))
            self.assertFalse(extra.exists())
            self.assertEqual(git(root,"status","--porcelain"),"")
            self.assertEqual(git(root,"rev-parse","restore-points/"+ID+"-"+before[:12]),before)
            print("CHG-20261203-1955 EXACT_ROLLBACK_VERIFIED")
