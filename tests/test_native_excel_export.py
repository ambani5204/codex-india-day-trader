"""CHG-20261203-2130 native Excel export integration and rollback drill."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/"mobile/www/index.html"
WF=ROOT/".github/workflows/build-apk.yml"
ID="CHG-20261203-2130"

def git(root,*args):
    return subprocess.run(["git","-C",str(root),*args],capture_output=True,text=True,check=True).stdout.strip()

class NativeExcel(unittest.TestCase):
    def test_native_plugins_and_browser_fallback(self):
        src=APP.read_text()
        wf=WF.read_text()
        self.assertIn('@capacitor/filesystem@6 @capacitor/share@6',wf)
        self.assertIn('async function saveWorkbook(wb,filename)',src)
        self.assertIn('await fs.writeFile({path:filename,data:b64,directory:"CACHE"})',src)
        self.assertIn('await fs.getUri({path:filename,directory:"CACHE"})',src)
        self.assertIn('await share.share({title:',src)
        self.assertIn('async function exportTradeRows(',src)
        self.assertIn('async function exportExcel(',src)
        self.assertIn('XLSX.writeFile(wb,filename)',src)
    def test_actual_source_rollback_in_isolated_git(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);git(root,"init","-q")
            git(root,"config","user.name","ALGOBANI rollback")
            git(root,"config","user.email","test@invalid.example")
            app=root/"mobile/www/index.html";app.parent.mkdir(parents=True)
            workflow=root/".github/workflows/build-apk.yml";workflow.parent.mkdir(parents=True)
            app.write_text("<!-- pre-change UI -->\n");workflow.write_text("name: Build Monitor APK\n")
            git(root,"add",".");git(root,"commit","-qm","restore point")
            app.write_text(APP.read_text());workflow.write_text(WF.read_text())
            git(root,"add",".");git(root,"commit","-qm","native excel change")
            sha=git(root,"rev-parse","HEAD")
            manifest=root/"ops/rollback_manifest.json";manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({"schema_version":1,"changes":{ID:{"kind":"git-only","commit":sha}}}))
            git(root,"add",".");git(root,"commit","-qm","register rollback")
            before=git(root,"rev-parse","HEAD")
            done=subprocess.run([sys.executable,str(ROOT/"scripts/rollback"),"--to",ID,"--repo",str(root)],capture_output=True,text=True)
            self.assertEqual(done.returncode,0,done.stderr)
            self.assertEqual(app.read_text(),"<!-- pre-change UI -->\n")
            self.assertEqual(workflow.read_text(),"name: Build Monitor APK\n")
            self.assertEqual(git(root,"rev-parse","restore-points/"+ID+"-"+before[:12]),before)
