"""Regression coverage for the monitor session-status helper (no broker access)."""
import shutil
import subprocess
import unittest
from pathlib import Path

class MonitorStatus(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for JS regression")
    def test_effective_status(self):
        html=(Path(__file__).resolve().parents[1]/"mobile/www/index.html").read_text()
        helper=html.split("function effectiveSessionStatus(",1)[1].split("\nfunction isEngineFresh(",1)[0]
        js="function effectiveSessionStatus("+helper+"""
const assert=require('node:assert/strict');
const d={status:"RUNNING",session_date:"2026-12-03",open_positions:[{}]};
const at=x=>new Date("2026-12-03T"+x+"+05:30");
assert.equal(effectiveSessionStatus(d,at("13:42:00")),"RUNNING");
assert.equal(effectiveSessionStatus(d,at("15:22:00")),"RECOVERY_REQUIRED");
assert.equal(effectiveSessionStatus({...d,status:"COMPLETE"},at("14:00:00")),"RECOVERY_REQUIRED");
assert.equal(effectiveSessionStatus({...d,open_positions:[]},at("18:00:00")),"STATUS_UNCONFIRMED");
assert.equal(effectiveSessionStatus(d,new Date("2026-12-04T10:00:00+05:30")),"RECOVERY_REQUIRED");
assert.equal(effectiveSessionStatus({...d,status:"COMPLETE",open_positions:[]},at("18:00:00")),"COMPLETE");
"""
        subprocess.run(["node","-e",js],check=True,capture_output=True,text=True)
