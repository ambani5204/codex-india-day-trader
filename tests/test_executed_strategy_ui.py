import unittest,subprocess,tempfile,shutil,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class ExecutedOnly(unittest.TestCase):
    def test_rollback_rehearsal(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            def git(*args):return subprocess.check_output(["git","-C",tmp,*args],text=True).strip()
            git("init","-q");git("config","user.name","test");git("config","user.email","test@invalid.example")
            (p/"app").write_text("original");(p/"archive").write_text("retained")
            git("add",".");git("commit","-qm","base")
            (p/"app").write_text("filtered");git("add",".");git("commit","-qm","filter")
            sha=git("rev-parse","HEAD");(p/"ops").mkdir()
            (p/"ops/rollback_manifest.json").write_text(json.dumps({"changes":{"CHG-20261207-1545":{"kind":"git-only","commit":sha}}}))
            git("add",".");git("commit","-qm","manifest")
            r=subprocess.run([sys.executable,str(ROOT/"scripts/rollback"),"--to","CHG-20261207-1545","--repo",tmp],capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stderr);self.assertEqual((p/"app").read_text(),"original");self.assertEqual((p/"archive").read_text(),"retained")
