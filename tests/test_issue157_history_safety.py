"""Offline integrity regressions; all records are synthetic fixtures."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from deploy import daily_history as history
from deploy import mid_session_monitor_publisher as publisher


class HistorySafety(unittest.TestCase):
    def test_invalid_snapshots_are_rejected(self):
        for value in ({}, {"days": None}, {"days": [{}]},
                      {"days": [{"date": "2026-12-10", "trades": -1}]},
                      {"days": [{"date": "bad", "trades": 0}]},
                      {"days": [{"date": "2026-12-10", "trades": 1}] * 2}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                history.validate_history(value)

    def test_corrupt_existing_file_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.json"
            path.write_text("broken")
            with self.assertRaises(ValueError):
                history.build_history(tmp, existing_path=path)
            self.assertEqual(path.read_text(), "broken")

    def test_partial_journal_cannot_shrink_existing_day(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.json"
            path.write_text(json.dumps({"days": [{"date": "2026-12-10", "trades": 3}]}))
            with patch.object(history, "_dates_in", return_value=["2026-12-10"]), \
                 patch.object(history, "day_record", return_value={"date": "2026-12-10", "trades": 1}):
                with self.assertRaises(ValueError):
                    history.build_history(tmp, existing_path=path)

    def test_merge_never_replaces_corrupt_history_with_archive(self):
        response = Mock()
        response.read.return_value = json.dumps({"days": [{"date": "2026-12-09", "trades": 1}]}).encode()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.json"
            path.write_text("broken")
            with patch("urllib.request.urlopen", return_value=response), self.assertRaises(ValueError):
                publisher._merge_archive_into_existing(path, "test/repo", "fake")
            self.assertEqual(path.read_text(), "broken")

    def test_unavailable_history_stops_before_git_or_kv(self):
        with patch.object(publisher.Path, "exists", return_value=True), \
             patch("deploy.monitor_feed.build", return_value={"status": "RUNNING"}), \
             patch("deploy.strategy_coverage.coverage", return_value={}), \
             patch("deploy.daily_goal_check.build", return_value={}, create=True), \
             patch.object(publisher, "_fetch_existing_history_from_kv", return_value=None), \
             patch.object(publisher, "_git") as git, \
             patch.object(publisher.subprocess, "run") as run, \
             patch.object(publisher, "_push_to_cloudflare_kv") as kv:
            with self.assertRaises(RuntimeError):
                publisher.publish_once("2026-12-10", "fake", "test/repo")
            git.assert_not_called()
            run.assert_not_called()
            kv.assert_not_called()

    def test_invalid_download_falls_back_to_valid_snapshot(self):
        invalid, valid = Mock(), Mock()
        invalid.read.return_value = b'{"error":"unavailable"}'
        valid.read.return_value = b'{"days":[]}'
        with patch.dict("os.environ", {"CLOUDFLARE_API_TOKEN": "fake", "CLOUDFLARE_ACCOUNT_ID": "fake"}), \
             patch("urllib.request.urlopen", side_effect=[invalid, valid]):
            path = publisher._fetch_existing_history_from_kv()
            self.assertIsNotNone(path)
            self.assertEqual(json.loads(path.read_text()), {"days": []})
