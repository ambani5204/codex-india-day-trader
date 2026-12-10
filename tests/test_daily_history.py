"""Per-day performance archive: faithful aggregation, no invention."""
import json
import tempfile
import unittest
from pathlib import Path

from deploy import daily_history


class DailyHistory(unittest.TestCase):
    def _journal(self, date, rows):
        d = Path(tempfile.mkdtemp())
        (d / f"{date}_SENSEX_x.jsonl").write_text(
            "\n".join(json.dumps(r) for r in rows))
        return str(d)

    def _session(self, trades):
        rows = [{"event": "SESSION_START", "session": "s", "market": "SENSEX",
                 "capital": 0, "mode": "p"}]
        for strat, buy, sell, pnl, reason in trades:
            rows.append({"event": "PAPER_TRADE_CLOSED", "strategy": strat,
                         "symbol": "BFO:SENSEX_83600_PE",
                         "timestamp": "2026-12-03T11:25:10+05:30",
                         "buy_price": buy, "sell_price": sell, "quantity": 80,
                         "reason": reason, "net_pnl": pnl})
        rows.append({"event": "SESSION_SUMMARY", "session": "s",
                     "market": "SENSEX", "status": "COMPLETE", "summary": {}})
        return rows

    def test_full_trade_timeline_not_truncated_to_60(self):
        rows=[("ORB",100.0+i*0.01,110.0+i*0.01,80.0,"TARGET") for i in range(65)]
        d=self._journal("2026-12-03",self._session(rows))
        result=daily_history.day_record(d,"2026-12-03")
        self.assertEqual(result["trades"],65)
        self.assertEqual(len(result["trades_detail"]),65)
        self.assertEqual(result["wins"],65)

    def test_empty(self):
        self.assertEqual(daily_history.build_history(tempfile.mkdtemp())["days"], [])

    def test_wins_losses_gross_and_per_strategy(self):
        d = self._journal("2026-12-03", self._session([
            ("ORB", 142.5, 79.35, -2733.02, "STOP"),
            ("ORB", 98.1, 128.2, 2151.70, "TIME_EXIT"),
            ("EMA", 100.0, 140.0, 500.0, "TARGET"),
        ]))
        rec = daily_history.day_record(d, "2026-12-03")
        self.assertEqual(rec["trades"], 3)
        self.assertEqual(rec["wins"], 2)
        self.assertEqual(rec["losses"], 1)
        self.assertEqual(rec["win_rate"], "67%")
        self.assertAlmostEqual(rec["gross_profit"], 2651.70)
        self.assertAlmostEqual(rec["gross_loss"], 2733.02)
        byname = {s["name"]: s for s in rec["strategies"]}
        self.assertEqual(byname["ORB"]["trades"], 2)
        self.assertEqual(byname["ORB"]["wins"], 1)
        self.assertEqual(byname["EMA"]["win_rate"], "100%")

    def test_history_spans_multiple_days_sorted(self):
        import os
        base = Path(tempfile.mkdtemp())
        for date, tr in (("2026-12-03", [("ORB", 100, 120, 200.0, "TP")]),
                          ("2026-12-01", [("ORB", 100, 90, -100.0, "SL")])):
            (base / f"{date}_SENSEX_x.jsonl").write_text(
                "\n".join(json.dumps(r) for r in self._session(tr)))
        h = daily_history.build_history(str(base))
        self.assertEqual([d["date"] for d in h["days"]], ["2026-12-01", "2026-12-03"])


if __name__ == "__main__":
    unittest.main()
