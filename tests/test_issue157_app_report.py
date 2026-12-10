"""Execute the actual Node app/report contract regressions, offline."""
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]

class AppReport(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node is required for app regressions")
    def test_app_report_contract(self):
        result = subprocess.run([shutil.which("node"), "--test", str(ROOT / "tests/test_issue157_app_report.cjs")],
                                cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
