import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from deploy import monitor_feed, firebase_live_publisher as firebase
from deploy.journal_identity import reduce_events


def event(action, identity, minute, strategy="S1", **extra):
    return {"event": "SUITE_AUDIT", "action": action, "trade_id": identity,
            "strategy": strategy, "underlying": "NIFTY", "symbol": "NFO:TEST",
            "ts": f"2026-12-10T10:{minute:02}:00+05:30", **extra}


class FeedIdentity(unittest.TestCase):
    def build(self, events):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "2026-12-10.jsonl").write_text("\n".join(json.dumps(e) for e in events))
            return monitor_feed.build(tmp, "2026-12-10")

    def test_same_contract_positions_are_separate_and_trail_updates_one(self):
        events = [event("OPEN", "one", 0, entry_premium=100, qty=65, sl=70),
                  event("OPEN", "two", 0, strategy="S2", entry_premium=100, qty=65, sl=70),
                  event("SL_UPDATE", "one", 1, new_sl=110),
                  event("CLOSE", "two", 2, strategy="S2", entry_premium=100, exit_premium=99, qty=65, net_pnl=-90)]
        feed = self.build(events)
        self.assertEqual(len(feed["open_positions"]), 1)
        self.assertEqual(feed["open_positions"][0]["trade_id"], "one")
        self.assertEqual(feed["open_positions"][0]["sl"], 110)
        self.assertEqual(feed["day"]["trades"], 1)

    def test_replay_is_idempotent_but_distinct_executions_remain(self):
        close = event("CLOSE", "one", 2, entry_premium=100, exit_premium=99, qty=65, net_pnl=-90)
        feed = self.build([close, dict(close), {**close, "trade_id": "two"}])
        self.assertEqual(feed["day"]["trades"], 2)
        self.assertEqual(feed["day"]["net_pnl"], -180)

    def test_conflicting_replay_requires_reconciliation(self):
        close = event("CLOSE", "one", 2, net_pnl=-90)
        with self.assertRaises(ValueError):
            reduce_events([close, {**close, "net_pnl": 1}])

    def test_shuffled_lifecycle_has_same_state(self):
        events = [event("OPEN", "one", 0, entry_premium=100, qty=65, sl=70),
                  event("SL_UPDATE", "one", 1, new_sl=110),
                  event("CLOSE", "one", 2, net_pnl=20)]
        self.assertEqual(self.build(list(reversed(events)))["open_positions"], [])

    def test_firebase_preserves_suite_details_and_replay_identity(self):
        close = event("CLOSE", "one", 2, entry_premium=100, exit_premium=110, qty=65,
                      gross_pnl=650, fees=25, net_pnl=625, exit_type="TRAIL")
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)
            (path/"2026-12-10.jsonl").write_text(json.dumps(close)+"\n"+json.dumps(close))
            with patch.object(firebase, "JOURNALS", path/"none"), patch.object(firebase, "SUITE_JOURNALS", path):
                data=firebase.snapshot("NIFTY", "RUNNING", "test", "2026-12-10")
        self.assertEqual(data["closed_trades"], 1)
        row=data["trade_ledger"][0]
        self.assertEqual(row["trade_id"], "one")
        self.assertEqual(row["entry_strategy"], "S1")
        self.assertEqual(row["quantity"], 65)
        self.assertEqual(row["entry_price"], 100)
        self.assertEqual(row["exit_price"], 110)
        self.assertEqual(row["time"], close["ts"])
        self.assertEqual(row["exit_reason"], "TRAIL")

    def test_conflicting_stop_replay_is_rejected_in_either_order(self):
        opening=event("OPEN","one",0,entry_premium=100,qty=65,sl=70)
        for rows in ([opening,{**opening,"sl":60}],[{**opening,"sl":60},opening]):
            with self.assertRaises(ValueError):
                reduce_events(rows)

    def test_contradictory_aliases_are_rejected(self):
        for extra in ({"entry_premium":100,"buy_price":200},
                      {"fees":25,"options_charges":30},
                      {"timestamp":"2026-12-10T11:00:00+05:30"}):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                reduce_events([event("CLOSE","one",2,**extra)])

    def test_cross_phase_contract_conflict_is_rejected(self):
        opening=event("OPEN","one",0,entry_premium=100,qty=65,sl=70)
        closing=event("CLOSE","one",2,symbol="NFO:OTHER")
        with self.assertRaises(ValueError):
            reduce_events([opening,closing])

    def test_same_time_lifecycle_has_deterministic_precedence(self):
        opening=event("OPEN","one",0,entry_premium=100,qty=65,sl=70)
        closing=event("CLOSE","one",0,net_pnl=10)
        self.assertEqual(self.build([closing,opening])["open_positions"],[])

    def test_legacy_signal_attribution_follows_full_chronology(self):
        rows=[{"event":"INDEX_SIGNAL","strategy":"A","session":"s","timestamp":"2026-12-10T10:00:00+05:30"},
              {"event":"PAPER_TRADE_CLOSED","session":"s","symbol":"NFO:TEST","timestamp":"2026-12-10T10:20:00+05:30","net_pnl":10},
              {"event":"INDEX_SIGNAL","strategy":"B","session":"s","timestamp":"2026-12-10T10:30:00+05:30"},
              {"event":"PAPER_BUY_FILLED","session":"s","symbol":"NFO:TEST","timestamp":"2026-12-10T10:10:00+05:30","buy_price":100,"quantity":65}]
        feed=self.build(rows)
        self.assertEqual(feed["open_positions"],[])
        self.assertEqual(feed["history"][0][1],"A")

    def test_recovery_summary_cannot_be_reported_complete(self):
        rows=[event("OPEN","one",0,entry_premium=100,qty=65,sl=70),
              {"event":"SESSION_SUMMARY","timestamp":"2026-12-10T10:02:00+05:30","status":"RECOVERY_REQUIRED"}]
        self.assertEqual(self.build(rows)["status"],"RECOVERY_REQUIRED")

    def test_pnl_aliases_and_legacy_session_cannot_conflict(self):
        for row in (event("CLOSE","one",2,net_pnl=10,net_pnl_inr=20),
                    event("CLOSE","one",2,net_pnl=10,Total=20)):
            with self.assertRaises(ValueError): reduce_events([row])
        left=event("CLOSE","one",2,net_pnl_inr=10)
        right={**left,"net_pnl_inr":20}
        for rows in ([left,right],[right,left]):
            with self.assertRaises(ValueError): reduce_events(rows)
        opening={**event("OPEN","one",0),"session":"runner-A"}
        closing={**event("CLOSE","one",2),"session":"runner-B"}
        with self.assertRaises(ValueError): reduce_events([opening,closing])

    def test_projection_aliases_and_numeric_pnl_agree(self):
        row=event("CLOSE","one",2,entry_price=100,exit_price=110,net_pnl_inr="625",fees={"total":25})
        normalized=reduce_events([row])[0]
        self.assertEqual(normalized["buy_price"],100)
        self.assertEqual(normalized["sell_price"],110)
        self.assertEqual(normalized["net_pnl"],625)
        self.assertEqual(normalized["options_charges"],25)
        with self.assertRaises(ValueError):
            reduce_events([event("CLOSE","two",2,entry_premium=100,entry_price=200)])
