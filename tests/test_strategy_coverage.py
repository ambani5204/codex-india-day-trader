import json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from deploy.strategy_coverage import coverage,observe
from deploy.strategy_journal_archive import sync_sidecars
class Coverage(unittest.TestCase):
    def test_unknown_not_zero_and_ema_visible(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp);p=r/"ema9_ema15_live";p.mkdir()
            events=[{"event":"SESSION_START"},{"event":"STRATEGY_SCAN","market":"NIFTY"},{"event":"INDEX_SIGNAL","market":"NIFTY"},{"event":"OPTION_PAPER_OPEN","market":"NIFTY","symbol":"X","entry_price":100,"quantity":65},{"event":"OPTION_PAPER_CLOSED","market":"NIFTY","symbol":"X","entry_price":100,"exit_price":102,"quantity":65,"fees_inr":30,"net_pnl_inr":100},{"event":"SESSION_SUMMARY"}]
            (p/"2026-12-07.jsonl").write_text("".join(json.dumps(e)+"\n" for e in events))
            with patch.dict(os.environ,{"STRATEGY_REPORT_PHASE":"morning"}):
                a={x["strategy"]:x for x in coverage("2026-12-07",root=r,archive=r/"archive")}
            self.assertEqual(a["S8_ema9_ema15_v2"]["net_pnl"],100)
            self.assertEqual(a["S8_ema9_ema15_v2"]["signals"],1)
            self.assertIsNone(a["S2_supertrend_sma"]["closed"])
            self.assertEqual(a["S6_equity_rsima_scanner"]["status"],"NOT_SCHEDULED")
    def test_no_index_proxy_or_unmatched_close(self):
        e=[{"event":"SESSION_START"},{"event":"INDEX_PAPER_OPEN","track":"INTRADAY"},{"event":"PAPER_TRADE_CLOSED","track":"INTRADAY","net_pnl_inr":999},{"event":"SESSION_SUMMARY"}]
        r=observe(e,"EMA9_FIB_V2","ema9fib",True)
        self.assertEqual(r["closed"],0);self.assertEqual(r["net_pnl"],0)
        e.insert(-1,{"event":"PAPER_TRADE_CLOSED","track":"OPTION_BUY","market":"NIFTY","symbol":"X","net_pnl_inr":999})
        r=observe(e,"EMA9_FIB_V2","ema9fib",True)
        self.assertEqual(r["status"],"RECOVERY_REQUIRED");self.assertIsNone(r["net_pnl"])
    def test_archive_append_only(self):
        import urllib.error
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp);folder=r/"ema9_ema15_live";folder.mkdir();p=folder/"2026-12-07.jsonl"
            p.write_text('{"event":"SESSION_START"}\n');stored={}
            def call(path,token,method="GET",payload=None):
                if path=="/repos/private":return {"private":True,"full_name":"private"}
                if method=="PUT":
                    if path in stored:self.assertEqual(payload["sha"],stored[path]["sha"])
                    stored[path]={"content":payload["content"],"sha":"1"}
                elif path not in stored:raise urllib.error.HTTPError(path,404,"missing",{},None)
                return stored[path]
            with patch.dict(os.environ,{"STRATEGY_REPORT_PHASE":"morning"}):
                self.assertEqual(sync_sidecars("2026-12-07","fake",call,"private",r),1)
                self.assertEqual(sync_sidecars("2026-12-07","fake",call,"private",r),0)
                p.write_text('{"event":"SESSION_START"}\n{"event":"SESSION_SUMMARY"}\n')
                self.assertEqual(sync_sidecars("2026-12-07","fake",call,"private",r),1)
                p.write_text('{"event":"different"}\n')
                with self.assertRaises(RuntimeError):sync_sidecars("2026-12-07","fake",call,"private",r)
