"""Opened vs closed accounting regression for app and workbook."""
import shutil
import subprocess
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class OpenedCoverage(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"),"Node required")
    def test_strategy_rows(self):
        s=(ROOT/"mobile/www/index.html").read_text()
        fn="function strategyRangeRows("+s.split("function strategyRangeRows(",1)[1].split("\nfunction renderStrat(",1)[0]
        js=fn+"""
const assert=require('node:assert/strict');
const data=[{strategies:[{name:'ORB',trades:2,wins:1,pnl:-581.32}],unresolved_positions:[{strategy:'EMA',qty:80}]}];
const rows=strategyRangeRows(data);
assert.equal(rows.find(x=>x.name==='ORB').pnl,-581.32);
assert.equal(rows.find(x=>x.name==='EMA').trades,0);
assert.equal(rows.find(x=>x.name==='EMA').pending,1);
assert.equal(rows.reduce((a,x)=>a+x.trades+x.pending,0),3);
"""
        subprocess.run(["node","-e",js],check=True,capture_output=True,text=True)
    def test_counts(self):
        s=(ROOT/"mobile/www/index.html").read_text()
        self.assertIn('k.trades+rangeCoverage().pending',s)
        self.assertIn('c.details+c.pending',s)
        self.assertIn('Daily Max Drawdown',s)
