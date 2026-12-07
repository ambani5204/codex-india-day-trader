"""options_backtest wiring: BS provider prices, detectors run through the engine
on synthetic bars (pipeline check only; not a result)."""
import datetime as dt
import unittest

from india_trader.core import Bar
from india_trader.strategies.options_backtest import BSProvider, DETECTORS, RISK
from india_trader.strategies.backtest import metrics_from_closes, run_session
from india_trader.strategies.common import LONG, SignalEvent
from india_trader.strategies.paper_exec import RiskParams

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


class Wiring(unittest.TestCase):
    def test_extended_metrics_do_not_multiply_rupees_again(self):
        from india_trader.strategies.options_backtest import _extended_metrics
        a={"net_pnl":100,"gross_pnl":120,"fees":20,"entry_premium":10,
           "exit_premium":12,"qty":60,"ts":"2026-11-30T10:00:00+05:30"}
        b={"net_pnl":-50,"gross_pnl":-40,"fees":10,"entry_premium":20,
           "exit_premium":18,"qty":20,"ts":"2026-12-01T10:00:00+05:30"}
        r=_extended_metrics([a,b],65)
        self.assertEqual(r["total_pnl_rs"],50)
        self.assertEqual(r["total_fees_rs"],30)
        self.assertEqual(r["max_drawdown_rs"],50)
        self.assertEqual(r["avg_capital_per_trade_rs"],500)
        self.assertEqual(r["trading_days"],2)

    def test_warmup_uses_only_strictly_earlier_sessions(self):
        from india_trader.strategies.options_backtest import causal_warmups
        first=dt.date(2026,11,30)
        second=first+dt.timedelta(days=1)
        third=second+dt.timedelta(days=1)
        a=self._session(n=25,base=100)
        b=self._session(n=30,base=200)
        c=self._session(n=75,base=99999)
        warm=causal_warmups({third:c,first:a,second:b})
        self.assertEqual(warm[first],())
        self.assertEqual(warm[second],tuple(x.close for x in a[-20:]))
        self.assertEqual(warm[third],tuple(x.close for x in b[-20:]))

    def _session(self, n=75, base=25600):
        return [Bar(dt.datetime(2026, 11, 30, 9, 15, tzinfo=IST) + dt.timedelta(minutes=5 * i),
                    base + i, base + i + 5, base + i - 5, base + i + 2) for i in range(n)]

    def test_bs_provider_prices_atm(self):
        p = BSProvider("NIFTY", iv_override=0.15)
        p.set(25600.0, dt.datetime(2026, 11, 30, 10, 0, tzinfo=IST))
        q = p.atm("NIFTY", LONG, 25600.0, dt.datetime(2026, 11, 30, 10, 0, tzinfo=IST))
        self.assertIsNotNone(q)
        self.assertGreater(q.ask, q.bid)
        self.assertEqual(q.exchange, "NFO")

    def test_detectors_run_through_engine(self):
        bars = self._session()
        for name, detect in DETECTORS.items():
            evs = detect(bars, "NIFTY")
            evs = [SignalEvent(e.bar_time, e.action, e.side, e.price, e.reason, name) for e in evs]
            risk = RISK.get(name, RiskParams(30, 50, 4, 65, "NFO"))
            prov = BSProvider("NIFTY", iv_override=0.15)
            closed = run_session(evs, bars, prov, "NIFTY", risk)
            m = metrics_from_closes(closed)
            self.assertIn("net_pnl", m)  # pipeline produced metrics without error

    def test_all_9_strategies_wired(self):
        """Verify all 9 strategies are in DETECTORS."""
        self.assertEqual(len(DETECTORS), 9)
        expected = {"S1_orb", "S2_supertrend_sma", "S3_utbot_macd",
                    "S4_buffer_breakout", "S5_sma_rsi", "S6_equity_rsima_scanner",
                    "S7_reversal_v1", "S8_ema9_ema15_v2", "S9_three_candle_v2"}
        self.assertEqual(set(DETECTORS.keys()), expected)

    def test_regime_aware_iv(self):
        """BSProvider without iv_override uses regime-aware IV."""
        from india_trader.strategies.options_backtest import _regime_iv, _realized_vol
        # Low vol closes
        low_vol = [25000 + i * 2 for i in range(25)]  # tiny moves
        rv = _realized_vol(low_vol)
        iv = _regime_iv(rv)
        self.assertIn(iv, [0.12, 0.15])  # low or normal regime

    def test_risk_params_all_strategies(self):
        """Every detector has matching RISK params."""
        for name in DETECTORS:
            self.assertIn(name, RISK, f"Missing RISK for {name}")


if __name__ == "__main__":
    unittest.main()
