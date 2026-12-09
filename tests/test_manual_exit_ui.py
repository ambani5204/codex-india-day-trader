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
    def test_button_in_open_position_detail_calls_cf_exit(self):
        s=APP.read_text()
        open_detail=s.split("function openPosDetail(i){",1)[1].split("// ================= DATE RANGE",1)[0]
        closed_detail=s.split("function openTradeDetail(i){",1)[1].split("function openPosDetail(i){",1)[0]
        self.assertIn('btn.textContent="Exit trade"',open_detail)
        # Non-recovery: button is enabled and calls CF Worker via fetch
        self.assertIn('btn.disabled=false',open_detail)
        self.assertIn('fetch(CF.replace("/feed/","")' ,open_detail)
        self.assertIn('/exit/',open_detail)
        self.assertIn('document.getElementById("tvBody").appendChild(row)',open_detail)
        self.assertIn('recovery',open_detail)
        # Recovery mode: button stays disabled
        self.assertIn('btn.disabled=true;btn.title=msg.textContent',open_detail)
        # Closed trade detail should NOT have an exit button
        self.assertNotIn('Exit trade',closed_detail)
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
