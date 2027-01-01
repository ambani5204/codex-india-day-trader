"""CHG-20261203-2110: show compact fail-closed paper exit, never fake a fill."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
ID="CHG-20261203-2110"
APP=ROOT/"mobile/www/index.html"

def git(path,*args):
    return subprocess.run(["git","-C",str(path),*args],check=True,capture_output=True,text=True).stdout.strip()

class ManualExitUi(unittest.TestCase):
    def test_app_shows_no_control_that_does_not_reach_the_engine(self):
        # The Worker refuses exit requests without a key, and a public APK must hold none.
        # The old switches were saved on the phone only. None of them may come back as a dead button.
        s=APP.read_text()+(ROOT/"mobile/www/light.js").read_text()
        for dead in ("/exit/","Exit trade","killBtn","KILL","method:\"PUT\""):
            self.assertNotIn(dead,s)
    def test_source_rollback_actual_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);git(d,"init","-q")
            git(d,"config","user.name","ALGOBANI rollback")
            git(d,"config","user.email","rollback@invalid.example")
            p=d/"mobile/www/index.html";p.parent.mkdir(parents=True)
            original="<!-- pre-exit-ui source -->\n"
            p.write_text(original)
            git(d,"add",".");git(d,"commit","-qm","restore point")
            p.write_text(APP.read_text())
            git(d,"add",".");git(d,"commit","-qm","manual UI")
            sha=git(d,"rev-parse","HEAD")
            m=d/"ops/rollback_manifest.json";m.parent.mkdir(parents=True)
            m.write_text(json.dumps({"schema_version":1,"changes":{ID:{"kind":"git-only","commit":sha}}}))
            git(d,"add",".");git(d,"commit","-qm","register rollback")
            before=git(d,"rev-parse","HEAD")
            proc=subprocess.run([sys.executable,str(ROOT/"scripts/rollback"),"--to",ID,"--repo",str(d)],capture_output=True,text=True)
            self.assertEqual(proc.returncode,0,proc.stderr)
            self.assertEqual(p.read_text(),original)
            self.assertEqual(git(d,"status","--porcelain"),"")
            self.assertEqual(git(d,"rev-parse","restore-points/"+ID+"-"+before[:12]),before)
