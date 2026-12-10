import json
import subprocess
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch
import datetime as dt
from deploy import archive_monitor_history as a
ROOT=Path(__file__).resolve().parents[1]

class Archive(unittest.TestCase):
    @patch.object(a,"day_record")
    @patch.object(a,"restore",return_value=2)
    @patch.object(a,"call")
    def test_all_prior_dates_only(self,call,restore,day_record):
        call.side_effect=[{"private":True,"full_name":a.DEST},[{"type":"dir","name":x} for x in ["2026-12-01","2026-12-03","2026-12-04"]]]
        day_record.side_effect=lambda _,d:{"date":d,"trades":1,"trades_detail":[[1]]}
        result=a.archive("fake",dt.date(2026,12,4))
        self.assertEqual([x["date"] for x in result["days"]],["2026-12-01","2026-12-03"])
        self.assertEqual(restore.call_count,2)
    @unittest.skipUnless(shutil.which("node"),"Node required")
    def test_range_archive_merge(self):
        src=(ROOT/"mobile/www/index.html").read_text()
        h=src.split("function allDays(){",1)[1].split("\nfunction earliestDay",1)[0]
        js='const TradeReport=require('+json.dumps(str(ROOT/'mobile/www/trade-report.js'))+'); function allDays(){'+h+"""
const assert=require('node:assert/strict');
const old={date:'2026-12-03',trades:2,net_pnl:-581.32,strategies:[{trades:2}],trades_detail:[[1],[2]]};
let _fg={sessions:[{date:old.date,trades:2,net_pnl:-581.32},{date:'2026-12-02',trades:1,net_pnl:20}]};
let _hist={days:[old]},_data=null;
function histDays(){return (_hist&&Array.isArray(_hist.days))?_hist.days:null;} function todayIST(){return '2026-12-04';}
assert.equal(allDays().length,2);
assert.equal(allDays().find(x=>x.date===old.date).trades_detail.length,2);
"""
        subprocess.run(["node","-e",js],check=True,capture_output=True,text=True)
    def test_native_picker_wired(self):
        app=(ROOT/"mobile/www/index.html").read_text()
        native=(ROOT/"mobile/android-template/ReportSaver.java").read_text()
        self.assertIn("ACTION_CREATE_DOCUMENT",native)
        self.assertIn("out.write(bytes)",native)
        self.assertIn("saver.save(",app)
        self.assertIn("renderRangeTrades()",app)
