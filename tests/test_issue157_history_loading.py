"""Runs the actual asynchronous app history-loading regressions offline."""
import shutil,subprocess,unittest
from pathlib import Path
class HistoryLoading(unittest.TestCase):
    def test_history_loading_flow(self):
        node=shutil.which("node")
        self.assertIsNotNone(node,"Node is required to verify the app history flow")
        root=Path(__file__).resolve().parents[1]
        result=subprocess.run([node,"--test","tests/test_issue157_history_loading.cjs"],cwd=root,capture_output=True,text=True,encoding="utf8",timeout=60)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
