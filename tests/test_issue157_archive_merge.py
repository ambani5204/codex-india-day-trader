import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from deploy import mid_session_monitor_publisher as publisher

class ArchiveMergeRegression(unittest.TestCase):
    def test_archive_days_survive_and_replay_preserves_current_day(self):
        current = {"date": "2026-12-10", "trades": 2, "net_pnl": -123}
        older = {"date": "2026-12-09", "trades": 1, "net_pnl": 40}
        response = Mock()
        response.read.return_value = json.dumps({"days": [older, {**current, "trades": 99}]}).encode()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.json"
            path.write_text(json.dumps({"days": [current]}))
            with patch("urllib.request.urlopen", return_value=response):
                publisher._merge_archive_into_existing(path, "test/repo", "fake-token")
                publisher._merge_archive_into_existing(path, "test/repo", "fake-token")
            self.assertEqual(json.loads(path.read_text())["days"], [older, current])

    def test_explicit_zero_trade_day_is_preserved(self):
        response = Mock()
        recorded_day = {"date": "2026-12-08", "trades": 0, "net_pnl": 0}
        response.read.return_value = json.dumps({"days": [recorded_day]}).encode()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.json"
            path.write_text(json.dumps({"days": []}))
            with patch("urllib.request.urlopen", return_value=response):
                publisher._merge_archive_into_existing(path, "test/repo", "fake-token")
            self.assertEqual(json.loads(path.read_text())["days"], [recorded_day])
