"""Monitor feed: journals -> monitor JSON. Tolerant and faithful (no invention)."""
import json
import tempfile
import unittest
from pathlib import Path

from deploy import monitor_feed


class Feed(unittest.TestCase):
    def _journal(self, rows):
        d = Path(tempfile.mkdtemp())
        with (d / "2026-11-30_NIFTY_x.jsonl").open("w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
        return str(d)

    def test_empty_dir_no_session(self):
        data = monitor_feed.build(tempfile.mkdtemp(), "2026-11-30")
        self.assertEqual(data["status"], "NO_SESSION")
        self.assertEqual(data["day"]["trades"], 0)
        self.assertEqual(data["day"]["win_rate"], "—")

    def test_closed_trades_aggregate(self):
        d = self._journal([
            {"event": "SESSION_START", "session": "s", "market": "NIFTY", "capital": 15000, "mode": "p"},
            {"event": "INDEX_SIGNAL", "market": "NIFTY", "time": "2026-11-30T09:20:00+05:30",
             "direction": "CE", "signal_close": 25856.4},
            {"event": "OPTION_PAPER_CLOSED", "market": "NIFTY", "strategy": "EMA9_EMA15",
             "symbol": "NIFTYCE", "time": "2026-11-30T09:35:00+05:30",
             "entry_price": 100, "exit_price": 151, "net_pnl_inr": 3185.0, "reason": "TARGET_3R"},
            {"event": "OPTION_PAPER_CLOSED", "market": "NIFTY", "strategy": "EMA9_EMA15",
             "symbol": "NIFTYPE", "time": "2026-11-30T10:35:00+05:30",
             "entry_price": 88, "exit_price": 72, "net_pnl_inr": -1072.0, "reason": "STOP"},
            {"event": "SESSION_SUMMARY", "session": "s", "market": "NIFTY", "status": "COMPLETE", "summary": {}},
        ])
        data = monitor_feed.build(d, "2026-11-30")
        self.assertEqual(data["status"], "COMPLETE")
        self.assertEqual(data["day"]["trades"], 2)
        self.assertAlmostEqual(data["day"]["net_pnl"], 2113.0)
        self.assertEqual(data["day"]["win_rate"], "50%")
        self.assertEqual(len(data["signals"]), 1)
        self.assertEqual(data["strategies"][0]["name"], "EMA9_EMA15")
        self.assertAlmostEqual(data["strategies"][0]["pnl"], 2113.0)

    def test_public_feed_keeps_per_trade_history(self):
        # Owner decision 2026-12-03: the public monitor feed carries per-trade
        # PAPER history + open positions for the app's Trades view. Raw signal
        # log is still stripped; detail_private is False.
        d = self._journal([
            {"event": "SESSION_START", "session": "s", "market": "NIFTY", "capital": 15000, "mode": "p"},
            {"event": "INDEX_SIGNAL", "market": "NIFTY", "time": "2026-11-30T09:20:00+05:30",
             "direction": "CE", "signal_close": 25856.4},
            {"event": "OPTION_PAPER_CLOSED", "market": "NIFTY", "strategy": "ORB",
             "symbol": "NIFTYCE", "time": "2026-11-30T09:35:00+05:30",
             "entry_price": 100, "exit_price": 151, "net_pnl_inr": 3185.0, "reason": "TARGET"},
            {"event": "SESSION_SUMMARY", "session": "s", "market": "NIFTY", "status": "COMPLETE", "summary": {}},
        ])
        pub = monitor_feed.build(d, "2026-11-30", public=True)
        self.assertEqual(len(pub["history"]), 1)          # per-trade row published
        self.assertEqual(pub["history"][0][1], "ORB")     # strategy present
        self.assertFalse(pub["detail_private"])
        self.assertEqual(pub["signals"], [])              # raw signal log still stripped

    def test_open_position_live_price_from_quote_snapshot(self):
        # Live workers emit QUOTE_SNAPSHOT (bid/ask/last) each loop; the feed
        # merges the latest into open positions as ltp + unrealized_pnl.
        d = self._journal([
            {"event": "SESSION_START", "session": "s", "market": "SENSEX", "capital": 0, "mode": "p"},
            {"event": "OPTION_PAPER_OPENED", "strategy": "EMA", "symbol": "BFO:SENSEX_83600_CE",
             "price": 800.0, "stop": 700.0, "target": 1000.0, "quantity": 80,
             "timestamp": "2026-11-30T13:35:00+05:30"},
            {"event": "QUOTE_SNAPSHOT", "timestamp": "2026-11-30T14:00:00+05:30",
             "symbol": "BFO:SENSEX_83600_CE", "bid": 820.0, "ask": 822.0, "last": 850.0},
        ])
        op = monitor_feed.build(d, "2026-11-30", public=True)["open_positions"][0]
        self.assertEqual(op["ltp"], 850.0)                 # uses 'last'
        self.assertAlmostEqual(op["unrealized_pnl"], (850.0 - 800.0) * 80)

    def test_history_rows_carry_entry_time_qty_status(self):
        # Dhansetu-style detail: history rows append entry_time, qty, status
        # after the 7 backward-compatible fields; open positions carry status.
        d = self._journal([
            {"event": "SESSION_START", "session": "s", "market": "SENSEX", "capital": 0, "mode": "p"},
            {"event": "PAPER_TRADE_CLOSED", "strategy": "ORB", "symbol": "BFO:SENSEX_83600_PE",
             "buy_time": "2026-11-30T11:05:00+05:30", "timestamp": "2026-11-30T11:25:10+05:30",
             "buy_price": 142.5, "sell_price": 79.35, "quantity": 80, "reason": "STOP", "net_pnl": -100.0},
            {"event": "OPTION_PAPER_OPENED", "strategy": "EMA", "symbol": "BFO:SENSEX_83600_CE",
             "price": 815.41, "stop": 670.85, "target": 999.2, "quantity": 80,
             "timestamp": "2026-11-30T13:35:00+05:30"},
        ])
        out = monitor_feed.build(d, "2026-11-30", public=True)
        row = out["history"][0]
        self.assertEqual(len(row), 10)
        self.assertEqual(row[7], "11:05")   # entry_time
        self.assertEqual(row[8], 80)        # qty
        self.assertEqual(row[9], "CLOSED")  # status
        op = out["open_positions"][0]
        self.assertEqual(op["status"], "OPEN")
        self.assertIn("ltp", op)            # slot for live price (A)

    def test_paper_trade_closed_buy_sell_price_populate_history(self):
        # Main CE/PE worker (paper_sim) emits buy_price/sell_price, not
        # entry_price/exit_price. Feed must map them so Buy/Exit aren't empty.
        d = self._journal([
            {"event": "SESSION_START", "session": "s", "market": "SENSEX", "capital": 0, "mode": "p"},
            {"event": "PAPER_TRADE_CLOSED", "strategy": "OPENING_RANGE_BREAKOUT",
             "symbol": "BFO:SENSEX_83600_PE", "timestamp": "2026-11-30T11:25:10+05:30",
             "buy_price": 142.5, "sell_price": 79.35, "quantity": 80, "reason": "STOP",
             "net_pnl": -2733.02},
        ])
        pub = monitor_feed.build(d, "2026-11-30", public=True)
        row = pub["history"][0]
        self.assertEqual(row[0], "11:25")      # HH:MM, no seconds
        self.assertEqual(row[3], 142.5)        # buy price populated
        self.assertEqual(row[4], 79.35)        # sell price populated

    def test_suite_audit_close(self):
        d = self._journal([
            {"event": "SESSION_START", "session": "suite", "market": "BOTH", "capital": 15000, "mode": "p"},
            {"event": "SUITE_AUDIT", "action": "CLOSE", "strategy": "S4_buffer_breakout",
             "symbol": "NIFTYCE", "ts": "2026-11-30T11:00:00", "net_pnl": 500.0, "exit_type": "TP"},
        ])
        data = monitor_feed.build(d, "2026-11-30")
        self.assertEqual(data["day"]["trades"], 1)
        self.assertAlmostEqual(data["day"]["net_pnl"], 500.0)
        self.assertEqual(data["strategies"][0]["name"], "S4_buffer_breakout")

    def test_malformed_lines_tolerated(self):
        d = self._journal([{"event": "SESSION_START", "session": "s", "market": "N", "capital": 1, "mode": "p"}])
        with (Path(d) / "junk.jsonl").open("w") as f:
            f.write("not json\n{also bad\n")
        data = monitor_feed.build(d, "2026-11-30")
        self.assertIn(data["status"], ("RUNNING", "COMPLETE"))


if __name__ == "__main__":
    unittest.main()


class ZeroTradeDiagnostic(unittest.TestCase):
    def _journal(self, rows):
        import json, tempfile
        from pathlib import Path
        d = Path(tempfile.mkdtemp())
        with (d / "2026-12-02_N_x.jsonl").open("w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
        return str(d)

    def test_worker_error_detected(self):
        d = self._journal([
            {"event": "SESSION_START", "session": "s", "market": "N", "capital": 1, "mode": "p"},
            {"event": "SESSION_SUMMARY", "session": "s", "market": "N",
             "status": "FAILED_OR_INCOMPLETE", "summary": {}},
        ])
        r = monitor_feed.build(d, "2026-12-02")
        self.assertEqual(r["day"]["trades"], 0)
        self.assertEqual(r["day"]["trades_zero_reason"], "WORKER_ERROR")

    def test_no_signal_when_clean_session(self):
        d = self._journal([
            {"event": "SESSION_START", "session": "s", "market": "N", "capital": 1, "mode": "p"},
            {"event": "SESSION_SUMMARY", "session": "s", "market": "N",
             "status": "COMPLETE", "summary": {}},
        ])
        r = monitor_feed.build(d, "2026-12-02")
        self.assertEqual(r["day"]["trades_zero_reason"], "NO_SIGNAL")

    def test_signals_blocked_when_signals_but_no_trades(self):
        d = self._journal([
            {"event": "SESSION_START", "session": "s", "market": "N", "capital": 1, "mode": "p"},
            {"event": "INDEX_SIGNAL", "market": "N", "time": "2026-12-02T09:20:00+05:30"},
            {"event": "SESSION_SUMMARY", "session": "s", "market": "N",
             "status": "COMPLETE", "summary": {}},
        ])
        r = monitor_feed.build(d, "2026-12-02")
        self.assertEqual(r["day"]["trades_zero_reason"], "SIGNALS_BLOCKED")

    def test_no_reason_when_trades_present(self):
        d = self._journal([
            {"event": "SESSION_START", "session": "s", "market": "N", "capital": 1, "mode": "p"},
            {"event": "OPTION_PAPER_CLOSED", "strategy": "X", "symbol": "s",
             "entry_price": 100, "exit_price": 110, "net_pnl_inr": 100},
            {"event": "SESSION_SUMMARY", "session": "s", "market": "N",
             "status": "COMPLETE", "summary": {}},
        ])
        r = monitor_feed.build(d, "2026-12-02")
        self.assertIsNone(r["day"]["trades_zero_reason"])


class StrategyAttribution(unittest.TestCase):
    def _journal(self, rows):
        import json, tempfile
        from pathlib import Path
        d = Path(tempfile.mkdtemp())
        with (d / "2026-11-30_N_x.jsonl").open("w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
        return str(d)

    def test_closed_trade_with_strategy_field_wins(self):
        d = self._journal([
            {"event": "SESSION_START", "session": "s", "market": "N", "capital": 1, "mode": "p"},
            {"event": "OPTION_PAPER_CLOSED", "session": "s", "strategy": "EMA_9_15",
             "entry_price": 100, "exit_price": 110, "net_pnl_inr": 100},
        ])
        r = monitor_feed.build(d, "2026-11-30")
        self.assertEqual(r["strategies"][0]["name"], "EMA_9_15")

    def test_closed_trade_without_strategy_inherits_from_signal(self):
        d = self._journal([
            {"event": "SESSION_START", "session": "s", "market": "N", "capital": 1, "mode": "p"},
            {"event": "INDEX_SIGNAL", "session": "s", "strategy": "MEAN_REVERSION",
             "time": "2026-11-30T12:30:00+05:30"},
            # Legacy worker's close has no "strategy" field
            {"event": "PAPER_TRADE_CLOSED", "session": "s",
             "entry_price": 100, "exit_price": 95, "net_pnl_inr": -383},
        ])
        r = monitor_feed.build(d, "2026-11-30")
        self.assertEqual(r["strategies"][0]["name"], "MEAN_REVERSION")
        self.assertNotIn("legacy", [s["name"] for s in r["strategies"]])

    def test_no_signal_fallback_shows_human_readable_label(self):
        d = self._journal([
            {"event": "SESSION_START", "session": "s", "market": "N", "capital": 1, "mode": "p"},
            {"event": "PAPER_TRADE_CLOSED", "session": "s",
             "entry_price": 100, "exit_price": 95, "net_pnl_inr": -100},
        ])
        r = monitor_feed.build(d, "2026-11-30")
        # No prior signal, no strategy field -> labelled plainly, not "legacy"
        self.assertEqual(r["strategies"][0]["name"], "Legacy CE/PE worker")


class PerDayIsolation(unittest.TestCase):
    """Per-day aggregations (first_goal_report) must not bleed trades across days."""
    def _journals(self, rows_by_file):
        import json, tempfile
        from pathlib import Path
        d = Path(tempfile.mkdtemp())
        for name, rows in rows_by_file.items():
            with (d / name).open("w") as f:
                for r in rows:
                    f.write(json.dumps(r) + "\n")
        return str(d)

    def test_build_with_date_filters_by_filename(self):
        d = self._journals({
            "2026-11-30_N_x.jsonl": [
                {"event": "SESSION_START", "session": "mon", "market": "N", "capital": 1, "mode": "p"},
                {"event": "OPTION_PAPER_CLOSED", "session": "mon", "strategy": "MR",
                 "entry_price": 100, "exit_price": 95, "net_pnl_inr": -383.4},
                {"event": "SESSION_SUMMARY", "session": "mon", "market": "N", "status": "COMPLETE", "summary": {}},
            ],
            "2026-12-01_N_y.jsonl": [
                {"event": "SESSION_START", "session": "tue", "market": "N", "capital": 1, "mode": "p"},
                # no closed trades today
            ],
        })
        mon = monitor_feed.build(d, "2026-11-30")
        tue = monitor_feed.build(d, "2026-12-01")
        self.assertEqual(mon["day"]["trades"], 1)
        self.assertAlmostEqual(mon["day"]["net_pnl"], -383.4)
        self.assertEqual(tue["day"]["trades"], 0)
        self.assertAlmostEqual(tue["day"]["net_pnl"], 0)
