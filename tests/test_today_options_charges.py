import json
import tempfile
import unittest
from pathlib import Path
from deploy.monitor_feed import build

class TodayOptionsChargesTests(unittest.TestCase):
    def _build(self, rows):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "2026-12-03_NIFTY_x.jsonl").write_text(
                "\n".join(json.dumps(row) for row in rows))
            return build(d, "2026-12-03")

    def test_fee_shapes_and_net_only_strategy(self):
        out=self._build([
            {"event":"PAPER_TRADE_CLOSED","strategy":"A","gross_pnl":120,"fees":{"total":20},"net_pnl":100},
            {"event":"SUITE_AUDIT","action":"CLOSE","strategy":"B","gross_pnl":-40,"fees":10,"net_pnl":-50}
        ])
        self.assertEqual(out["day"]["gross_pnl"],80)
        self.assertEqual(out["day"]["options_charges"],30)
        self.assertEqual(out["day"]["net_pnl"],50)
        self.assertEqual(out["day"]["pnl_coverage"],2)
        for strategy in out["strategies"]:
            self.assertNotIn("gross_pnl",strategy)
            self.assertNotIn("options_charges",strategy)

    def test_missing_or_inconsistent_charges_are_unavailable(self):
        for bad in ({"net_pnl":25},{"gross_pnl":40,"fees":4,"net_pnl":25}):
            out=self._build([{"event":"PAPER_TRADE_CLOSED",**bad}])
            self.assertIsNone(out["day"]["gross_pnl"])
            self.assertIsNone(out["day"]["options_charges"])
            self.assertEqual(out["day"]["pnl_coverage"],0)
