"""Paper-only publisher reliability regression; no real network/auth."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from deploy import firebase_live_publisher as fb
from deploy import mid_session_monitor_publisher as mid

ROOT = Path(__file__).resolve().parents[1]

class PublisherReliability(unittest.TestCase):
    def snapshot(self, events):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)
            day="2026-12-03"
            (path/(day+"_SENSEX_TEST.jsonl")).write_text("\n".join(json.dumps(x) for x in events))
            with patch.object(fb,"JOURNALS",path), patch.object(fb,"SUITE_JOURNALS",path/"none"):
                return fb.snapshot("SENSEX","FINISHED","test",day)
    def test_fee_number_and_dictionary_both_supported(self):
        e={"event":"PAPER_TRADE_CLOSED","symbol":"BFO:SENSEX_CE","gross_pnl":100,"net_pnl":65}
        result=self.snapshot([{**e,"fees":35},{**e,"fees":{"total":35}}])
        self.assertEqual(result["gross_pnl"],200)
        self.assertEqual(result["net_pnl"],130)
        self.assertEqual(result["options_charges"],70)
        self.assertEqual(result["cost_coverage"],2)
        self.assertTrue(all(t["options_charges"]==35 for t in result["trade_ledger"]))
    def test_inconsistent_charges_not_invented(self):
        result=self.snapshot([{"event":"PAPER_TRADE_CLOSED","net_pnl":65,"gross_pnl":100,"fees":1}])
        self.assertIsNone(result["options_charges"])
        self.assertIsNone(result["gross_pnl"])
        self.assertIsNone(result["trade_ledger"][0]["fees"])
    def test_archive_token_cannot_be_used_for_monitor(self):
        with patch.dict("os.environ",{"JOURNAL_REPO_TOKEN":"private-test"},clear=True), patch.object(mid.signal,"signal"):
            with self.assertRaises(SystemExit) as ctx: mid.main()
            self.assertEqual(ctx.exception.code,1)
    def test_workflow_declares_write_only_for_publishing_jobs_and_fails(self):
        wf=(ROOT/".github/workflows/cloud-ce-pe-paper-split.yml").read_text()
        self.assertEqual(wf.count("      contents: write"),2)
        self.assertEqual(wf.count("GITHUB_TOKEN: ${{ github.token }}"),2)
        self.assertIn("Fail morning if session or durable archive failed",wf)
        self.assertIn("Fail afternoon if session or durable archive failed",wf)
        self.assertEqual(wf.count("steps.private_upload.outcome != 'success'"),2)
