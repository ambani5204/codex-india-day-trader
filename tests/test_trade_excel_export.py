"""CHG-20261203-2045: Excel UI and source rollback regression."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
FILE=ROOT/"mobile/www/index.html"
CID="CHG-20261203-2045"

def git(root,*args):
    return subprocess.run(["git","-C",str(root),*args],check=True,text=True,capture_output=True).stdout.strip()

class TradeExcel(unittest.TestCase):
    def test_trade_buttons_and_net_only_report(self):
        html=FILE.read_text()
        self.assertNotIn('id="todayXlsBtn"',html)
        self.assertNotIn('event.stopPropagation();exportSingleTrade(',html)
        self.assertNotIn('btn.textContent="↓ Download trade Excel"',html)
        self.assertIn('function exportTodayTrades()',html)
        self.assertNotIn('function exportSingleTrade(i)',html)
        self.assertIn('const TRADE_COLUMNS=',html)
        self.assertIn('"Net P&L"',html)
        self.assertIn('XLSX.utils.aoa_to_sheet([TRADE_COLUMNS].concat(rows))',html)
    def test_rollback_rehearsed_real_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);git(root,"init","-q")
            git(root,"config","user.name","ALGOBANI test")
            git(root,"config","user.email","test@invalid.example")
            dest=root/"mobile/www/index.html"
            dest.parent.mkdir(parents=True)
            old="<!-- previous mobile source -->\n"
            dest.write_text(old)
            git(root,"add",".");git(root,"commit","-qm","prechange restore point")
            dest.write_text(FILE.read_text())
            git(root,"add",".");git(root,"commit","-qm","trade excel change")
            target_sha=git(root,"rev-parse","HEAD")
            registry=root/"ops/rollback_manifest.json";registry.parent.mkdir(parents=True)
            registry.write_text(json.dumps({"schema_version":1,"changes":{CID:{"kind":"git-only","commit":target_sha}}}))
            git(root,"add",".");git(root,"commit","-qm","register rollback")
            before=git(root,"rev-parse","HEAD")
            p=subprocess.run([sys.executable,str(ROOT/"scripts/rollback"),"--to",CID,"--repo",str(root)],text=True,capture_output=True)
            self.assertEqual(p.returncode,0,p.stderr)
            self.assertEqual(dest.read_text(),old)
            self.assertEqual(git(root,"status","--porcelain"),"")
            self.assertEqual(git(root,"rev-parse","restore-points/"+CID+"-"+before[:12]),before)
