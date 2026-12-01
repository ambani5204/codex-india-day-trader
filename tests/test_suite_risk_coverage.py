"""Every registered detector in suite_runner must have RISK in the live sidecar."""
import unittest

from india_trader.strategies.suite_live_sidecar import RISK
from india_trader.strategies.suite_runner import AVAILABLE


class RiskCoverage(unittest.TestCase):
    def test_every_detector_has_risk_params(self):
        missing = [s for s in AVAILABLE if s not in RISK]
        self.assertEqual(missing, [], f"RISK missing for: {missing}")


if __name__ == "__main__":
    unittest.main()
