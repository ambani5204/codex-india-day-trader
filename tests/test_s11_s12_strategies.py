"""S11 (NIFTY 10:00 reversal) and S12 (ST1-v2) detectors + suite wiring."""
import datetime as dt
import unittest
from unittest import mock

from india_trader.core import Bar
from india_trader.strategies import reversal_1000, st1_v2
from india_trader.strategies.common import CLOSE, LONG, OPEN, SHORT
from india_trader.strategies.paper_exec import OptionQuote, PaperExecutionEngine, RiskParams
from india_trader.strategies.suite_runner import (AVAILABLE, DETECTORS, MARKET_ONLY, ONE_MINUTE,
                                                  SuiteRunner)

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
DAY = dt.date(2026, 12, 16)


def daily_history(n=160, high_vol_today=True):
    """Calm history, then a volatile last 14 days so today's ATR% > 120-day median."""
    rows, px, d = [], 25000.0, DAY - dt.timedelta(days=n * 2)
    for i in range(n):
        d += dt.timedelta(days=1)
        rng = 300.0 if (high_vol_today and i >= n - 14) else 100.0
        rows.append((d, px, px + rng / 2, px - rng / 2, px))
    return rows


def five_min_day(path):
    """path: list of closes for consecutive 5-min bars from 09:15."""
    t = dt.datetime(2026, 12, 16, 9, 15, tzinfo=IST)
    bars, prev = [], path[0]
    for i, c in enumerate(path):
        bars.append(Bar(t + dt.timedelta(minutes=5 * i), prev, max(prev, c) + 2, min(prev, c) - 2, c))
        prev = c
    return bars


class S11Reversal(unittest.TestCase):
    def setUp(self):
        reversal_1000.set_daily_history("NIFTY", daily_history())

    def tearDown(self):
        reversal_1000._daily.clear()

    def test_up_drive_at_1000_buys_pe(self):
        # 09:15..09:55 bars; 09:55 bar closes at 10:00 +144 pts (> 0.35 x 1.2 % ATR ≈ 105 pts)
        bars = five_min_day([25000 + 18 * i for i in range(9)] + [25140] * 4)
        ev = reversal_1000.signals(bars)
        self.assertEqual(ev[0].action, OPEN)
        self.assertEqual(ev[0].side, SHORT)
        self.assertEqual(dt.datetime.fromisoformat(ev[0].bar_time).time(), dt.time(9, 55))

    def test_small_move_no_signal(self):
        bars = five_min_day([25000 + i for i in range(13)])
        self.assertEqual(reversal_1000.signals(bars), [])

    def test_low_vol_day_filtered(self):
        reversal_1000.set_daily_history("NIFTY", daily_history(high_vol_today=False))
        bars = five_min_day([25000 + 18 * i for i in range(9)] + [25140] * 4)
        self.assertEqual(reversal_1000.signals(bars), [])

    def test_no_history_fails_closed(self):
        reversal_1000._daily.clear()
        bars = five_min_day([25000 + 18 * i for i in range(9)] + [25140] * 4)
        self.assertEqual(reversal_1000.signals(bars), [])

    def test_index_stop_closes(self):
        # entry PE at 25144; price keeps rising > 0.2 % (≈50 pts) -> CLOSE
        bars = five_min_day([25000 + 18 * i for i in range(9)] + [25150, 25180, 25230])
        ev = reversal_1000.signals(bars)
        self.assertEqual([e.action for e in ev], [OPEN, CLOSE])
        self.assertEqual(ev[1].reason, "INDEX_STOP")


def one_min_day(closes, start=(9, 15)):
    t = dt.datetime(2026, 12, 16, *start, tzinfo=IST)
    bars, prev = [], closes[0]
    for i, c in enumerate(closes):
        bars.append(Bar(t + dt.timedelta(minutes=i), prev, max(prev, c) + 1, min(prev, c) - 1, c))
        prev = c
    return bars


class S12St1V2(unittest.TestCase):
    def test_trend_momentum_buys_ce_once(self):
        closes = [25000 + 2 * i for i in range(20)] + [25070] + [25075 + i for i in range(20)] + [25140]
        ev = st1_v2.signals(one_min_day(closes))
        self.assertEqual(len(ev), 1)            # max one trade per day
        self.assertEqual((ev[0].action, ev[0].side), (OPEN, LONG))

    def test_small_move_ignored(self):
        closes = [25000 + 2 * i for i in range(40)]
        self.assertEqual(st1_v2.signals(one_min_day(closes)), [])

    def test_overextended_skipped(self):
        closes = [25000 + 8 * i for i in range(20)] + [25200]   # >120 above open already
        self.assertEqual(st1_v2.signals(one_min_day(closes)), [])

    def test_after_window_ignored(self):
        closes = [25000 + 2 * i for i in range(15)] + [25070]   # jump on the 12:45 bar
        self.assertEqual(st1_v2.signals(one_min_day(closes, start=(12, 30))), [])
        ev = st1_v2.signals(one_min_day(closes, start=(12, 29)))  # same jump on 12:44 bar fires
        self.assertEqual(len(ev), 1)

    def test_downtrend_buys_pe(self):
        closes = [25000 - 2 * i for i in range(20)] + [24930]
        ev = st1_v2.signals(one_min_day(closes))
        self.assertEqual((ev[0].action, ev[0].side), (OPEN, SHORT))


class Provider:
    def atm(self, underlying, side, price, now):
        return OptionQuote(f"{underlying}OPT{side}", 99.0, 100.0, "NFO")

    def quote(self, symbol, now):
        return OptionQuote(symbol, 100.0, 101.0, "NFO")


RISK = {s: RiskParams(sl_points=30, tp_points=50, max_trades=10, qty=65, exchange="NFO") for s in AVAILABLE}


class Wiring(unittest.TestCase):
    def test_registered_nifty_only_and_one_minute(self):
        self.assertIn(reversal_1000.NAME, DETECTORS)
        self.assertIn(st1_v2.NAME, DETECTORS)
        self.assertEqual(MARKET_ONLY[reversal_1000.NAME], "NIFTY")
        self.assertEqual(MARKET_ONLY[st1_v2.NAME], "NIFTY")
        self.assertIn(st1_v2.NAME, ONE_MINUTE)

    def test_sensex_never_dispatched(self):
        eng = PaperExecutionEngine(Provider())
        suite = SuiteRunner(eng, [st1_v2.NAME], RISK)
        closes = [25000 + 2 * i for i in range(20)] + [25070]
        bars = one_min_day(closes)
        suite.step("SENSEX", bars, bars[-1].time + dt.timedelta(minutes=1))
        self.assertFalse(any(a["action"] == "OPEN" for a in eng.audit))
        suite.step("NIFTY", bars, bars[-1].time + dt.timedelta(minutes=1))
        self.assertTrue(any(a["action"] == "OPEN" for a in eng.audit))

    def test_stale_signal_skipped(self):
        eng = PaperExecutionEngine(Provider())
        suite = SuiteRunner(eng, [st1_v2.NAME], RISK, max_signal_age=dt.timedelta(minutes=15))
        closes = [25000 + 2 * i for i in range(20)] + [25070]
        bars = one_min_day(closes)
        late = bars[-1].time + dt.timedelta(hours=3)      # afternoon restart
        suite.step("NIFTY", bars, late)
        actions = [a["action"] for a in eng.audit]
        self.assertIn("SIGNAL_STALE_SKIPPED", actions)
        self.assertNotIn("OPEN", actions)

    def test_session_runner_risk_covers_new_strategies(self):
        from india_trader import session_runner as sr
        from india_trader.strategies import suite_live_sidecar as sc
        for name in (reversal_1000.NAME, st1_v2.NAME):
            self.assertIn(name, sr.RISK)
            self.assertIn(name, sr.LOSS_RULES)
            self.assertIn(name, sc.RISK)
            self.assertIn(name, sc.LOSS_RULES)
        self.assertEqual((sr.RISK[st1_v2.NAME].sl_points, sr.RISK[st1_v2.NAME].tp_points), (45, 60))


class UpstoxReaders(unittest.TestCase):
    def test_candle_paths(self):
        from india_trader.upstox import UpstoxReader, UpstoxError
        r = UpstoxReader.__new__(UpstoxReader)
        with mock.patch.object(UpstoxReader, "get", return_value={"candles": [
                ["2026-12-16T09:15:00+05:30", 1, 2, 0.5, 1.5, 0]]}) as g:
            bars = r.candles("NSE_INDEX|Nifty 50", minutes=1)
            self.assertTrue(g.call_args[0][0].endswith("/minutes/1"))
            self.assertEqual(len(bars), 1)
            r.candles("NSE_INDEX|Nifty 50")
            self.assertTrue(g.call_args[0][0].endswith("/minutes/5"))
        with self.assertRaises(UpstoxError):
            r.candles("NSE_INDEX|Nifty 50", minutes=3)
        with mock.patch.object(UpstoxReader, "get", return_value={"candles": [
                ["2026-12-15T00:00:00+05:30", 10, 12, 9, 11, 0],
                ["2026-12-12T00:00:00+05:30", 9, 10, 8, 9.5, 0]]}) as g:
            rows = r.daily_index_candles("NSE_INDEX|Nifty 50", "2026-12-01", "2026-12-15")
            self.assertIn("/days/1/2026-12-15/2026-12-01", g.call_args[0][0])
            self.assertEqual([x[0] for x in rows], [dt.date(2026, 12, 12), dt.date(2026, 12, 15)])


if __name__ == "__main__":
    unittest.main()
