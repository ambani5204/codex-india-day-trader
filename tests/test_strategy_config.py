"""config/strategies.json loads, validates, and env can enable/disable.

Owner decision 2026-11-30: all strategies enabled by default in config.json so
every strategy generates signals in paper (no live orders — paper only). Before
that the default was OFF and env was the only way to enable. Config file is
still the authoritative source; env can narrow the set further.
"""
import json
import os
import tempfile
import unittest
from pathlib import Path

from india_trader import strategy_config as sc


class StrategyConfig(unittest.TestCase):
    def test_default_config_loads_all_strategies_present_and_enabled(self):
        cfg = sc.load()
        expected = {"S1_orb", "S2_supertrend_sma", "S3_utbot_macd", "S4_buffer_breakout",
                    "S5_sma_rsi", "S6_equity_rsima_scanner", "S7_reversal_v1",
                    "S10_macd_crossover"}
        self.assertEqual(set(cfg["strategies"]), expected)
        self.assertEqual(set(sc.enabled_strategies(cfg)), expected)  # owner enabled all 2026-11-30
        self.assertTrue(cfg["common"]["options_buying_only"])

    def test_env_can_enable_but_not_change_params(self):
        os.environ["ALGOBANI_ENABLE_STRATEGIES"] = "S2_supertrend_sma, S4_buffer_breakout"
        try:
            cfg = sc.load()
            # env can only ENABLE; config-enabled strategies stay enabled.
            self.assertIn("S2_supertrend_sma", sc.enabled_strategies(cfg))
            self.assertIn("S4_buffer_breakout", sc.enabled_strategies(cfg))
            self.assertEqual(sc.strategy(cfg, "S2_supertrend_sma")["sma_n"], 20)  # unchanged
        finally:
            os.environ.pop("ALGOBANI_ENABLE_STRATEGIES", None)

    def test_env_unknown_strategy_fails_closed(self):
        os.environ["ALGOBANI_ENABLE_STRATEGIES"] = "S99_bogus"
        try:
            with self.assertRaises(sc.StrategyConfigError):
                sc.load()
        finally:
            os.environ.pop("ALGOBANI_ENABLE_STRATEGIES", None)

    def test_invalid_risk_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "bad.json"
            p.write_text(json.dumps({"common": {"square_off_ist": "1505", "no_new_entries_after_ist": "1445"},
                                     "strategies": {"X": {"enabled": True, "risk": {"NIFTY": {"sl": -1, "tp": 50}}}}}))
            with self.assertRaises(sc.StrategyConfigError):
                sc.load(str(p))


if __name__ == "__main__":
    unittest.main()
