"""First-Goal scorecard: counting, drawdown, bar checks."""
import unittest

from india_trader import first_goal, performance_targets as pt


def day(v, pnl=0.0):
    return {"verdict": v, "net_pnl": pnl, "trades": 5}


class ScorecardCount(unittest.TestCase):
    def test_empty_is_in_progress(self):
        sc = first_goal.score([])
        self.assertEqual(sc.sessions_counted, 0)
        self.assertFalse(sc.bar_met)
        self.assertIn("sessions<60", " ".join(sc.bar_detail))

    def test_no_data_sessions_do_not_count(self):
        sc = first_goal.score([day(pt.NO_DATA), day(pt.GREEN, 100)])
        self.assertEqual(sc.sessions_counted, 1)

    def test_mixed_counts(self):
        sc = first_goal.score([day(pt.GREEN, 100), day(pt.FLAT, -50),
                               day(pt.RED, -200), day(pt.STOP_HIT, -600)])
        self.assertEqual((sc.green, sc.flat, sc.red, sc.stop_hit), (1, 1, 1, 1))
        self.assertAlmostEqual(sc.net_pnl, -750)
        self.assertAlmostEqual(sc.green_flat_pct, 50.0)

    def test_drawdown_tracked(self):
        # equity curve: +300, +100 (peak 300, dd 0), -500 (peak 300, equity -100, dd 400)
        sc = first_goal.score(
            [day(pt.GREEN, 300), day(pt.STOP_HIT, -400), day(pt.FLAT, -100)],
            weekly_hard_stop=-2000)
        self.assertAlmostEqual(sc.max_drawdown, 500.0, places=1)


class Bar(unittest.TestCase):
    def test_bar_met_when_all_pass(self):
        # 60 sessions, mostly green/flat, positive net, tiny drawdown,
        # avg ~+75 matches backtest exactly -> OOS 0%.
        sessions = [day(pt.GREEN, 75)] * 60
        sc = first_goal.score(sessions, weekly_hard_stop=-2000)
        self.assertTrue(sc.bar_met, sc.bar_detail)

    def test_bar_fails_on_low_green_flat_pct(self):
        sessions = [day(pt.GREEN, 100)] * 30 + [day(pt.RED, -50)] * 30
        sc = first_goal.score(sessions, weekly_hard_stop=-2000)
        self.assertFalse(sc.bar_met)

    def test_bar_fails_on_negative_pnl(self):
        sessions = [day(pt.GREEN, 50)] * 30 + [day(pt.STOP_HIT, -200)] * 30
        sc = first_goal.score(sessions, weekly_hard_stop=-2000)
        self.assertFalse(sc.bar_met)

    def test_bar_fails_on_oos_divergence(self):
        # live avg way higher than backtest (+75) -> suspicious, outside ±30%
        sessions = [day(pt.GREEN, 500)] * 60
        sc = first_goal.score(sessions, weekly_hard_stop=-2000)
        self.assertFalse(sc.bar_met)
        self.assertTrue(any("OOS" in b for b in sc.bar_detail))


class Report(unittest.TestCase):
    def test_report_mentions_progress(self):
        text = first_goal.report(first_goal.score([]))
        self.assertIn("First Goal", text)
        self.assertIn("IN PROGRESS", text)


if __name__ == "__main__":
    unittest.main()
