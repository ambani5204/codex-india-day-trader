"""Cross-workflow duplicate gate and rollback rehearsal."""
import datetime as dt
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from deploy import cloud_session_gate as g
ROOT=Path(__file__).resolve().parents[1]
ID="CHG-20261207-1106"
class CrossRunner(unittest.TestCase):
    def test_split_steps_and_unknown_lineage(self):
        for name in g.SESSION_STEPS:
            for state in ("success","failure","cancelled","skipped",None):
                with patch.object(g,"get_json",return_value={"jobs":[{"steps":[{"name":name,"conclusion":state}]}]}):
                    self.assertEqual(g.completed_run_executed_session("r",1,"token"),state not in ("skipped","failure"))
        with patch.object(g,"get_json",return_value={"jobs":[{"steps":[]}]}):
            self.assertTrue(g.completed_run_executed_session("r",1,"token"))
    def test_cross_workflow_competitor(self):
        now=dt.datetime(2026,12,8,10,tzinfo=g.IST)
        name=list(g.WORKFLOWS)[0]
        run={"name":name,"id":5,"status":"in_progress","created_at":now.isoformat()}
        self.assertEqual(g.competing_runs([run],"repo","token",6,now),[5])
        self.assertEqual(g.competing_runs([{**run,"id":7,"status":"queued"}],"repo","token",6,now),[])
        self.assertEqual(g.competing_runs([{**run,"id":7}],"repo","token",6,now),[7])
        with patch.object(g,"completed_run_executed_session",return_value=True):
            self.assertEqual(g.competing_runs([{**run,"status":"completed"}],"repo","token",6,now),[5])
        with patch.object(g,"completed_run_executed_session",return_value=False):
            self.assertEqual(g.competing_runs([{**run,"status":"completed"}],"repo","token",6,now),[])
    def test_shared_serialization(self):
        for path in g.WORKFLOWS.values():
            s=(ROOT/".github/workflows"/path).read_text()
            self.assertIn("group: algobani-paper-market-session",s)
            self.assertIn("cancel-in-progress: false",s)
    def test_actual_source_rollback_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            def git(*args):return subprocess.check_output(["git","-C",tmp,*args],text=True).strip()
            git("init","-q");git("config","user.name","rollback-ci");git("config","user.email","rollback@invalid.example")
            p=d/"gate.py";p.write_text("original\n");git("add",".");git("commit","-qm","baseline")
            p.write_text((ROOT/"deploy/cloud_session_gate.py").read_text());git("add",".");git("commit","-qm","gate")
            sha=git("rev-parse","HEAD")
            (d/"ops").mkdir();(d/"ops/rollback_manifest.json").write_text(json.dumps({"changes":{ID:{"kind":"git-only","commit":sha}}}))
            git("add",".");git("commit","-qm","manifest")
            r=subprocess.run([sys.executable,str(ROOT/"scripts/rollback"),"--to",ID,"--repo",tmp],capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stderr);self.assertEqual(p.read_text(),"original\n")
