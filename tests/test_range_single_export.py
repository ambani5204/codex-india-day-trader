"""Historical single-trade export and empty range regression (no broker)."""
import shutil
import subprocess
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class RangeSingleExport(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"),"Node required")
    def test_exact_selected_row_and_destination(self):
        src=(ROOT/"mobile/www/index.html").read_text()
        fn="function exportRangeTrade("+src.split("function exportRangeTrade(",1)[1].split("\nfunction renderRangeTrades(",1)[0]
        js=fn+"""
const assert=require('node:assert/strict');
let received;
function exportTradeRows(rows,name,status){received={rows,name,status};return 'saved';}
const row=['2026-12-03','10:15','11:25','ORB','SENSEX',752.93,620.14,20,1,'STOP','CLOSED',-2733.02];
assert.equal(exportRangeTrade(row,2),'saved');
assert.deepEqual(received,{rows:[row],name:'Algobani_Trade_2026-12-03_002.xlsx',status:'rangeTradeExportStatus'});
"""
        subprocess.run(["node","-e",js],check=True,capture_output=True,text=True)
    def test_empty_range_and_row_button(self):
        src=(ROOT/"mobile/www/index.html").read_text()
        self.assertIn('const available=_seg==="today"?current:daysInRange().length>0;',src)
        self.assertIn('btn.onclick=()=>exportRangeTrade(r,ordinal)',src)
        self.assertIn('getElementById(statusId)',src)
