"""CHG-20261203-1955: exercise registered source rollback on an isolated tree."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHANGE_ID = "CHG-20261203-1955"
SOURCE = ROOT / "deploy" / "mid_session_monitor_publisher.py"

def git(path, *args):
    return subprocess.run(["git", "-C", str(path), *args], check=True,
                          capture_output=True, text=True).stdout.strip()

class PublisherSourceRollback(unittest.TestCase):
    def test_publisher_source_restore_point(self):
        # This is a real invocation of scripts/rollback, limited to disposable Git.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            git(root, "init", "-q")
            git(root, "config", "user.name", "ALGOBANI source rollback")
            git(root, "config", "user.email", "source-rollback@invalid.example")
            target = root / "deploy" / "mid_session_monitor_publisher.py"
            target.parent.mkdir(parents=True)
            original = "# pre-1955 publisher control\n"
            target.write_text(original, encoding="utf-8")
            git(root, "add", ".")
            git(root, "commit", "-qm", "prechange restore point")
            proposed = SOURCE.read_text(encoding="utf-8")
            self.assertNotEqual(proposed, original)
            target.write_text(proposed, encoding="utf-8")
            git(root, "add", ".")
            git(root, "commit", "-qm", "CHG-20261203-1955 implementation")
            sha = git(root, "rev-parse", "HEAD")
            manifest = root / "ops" / "rollback_manifest.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({"schema_version": 1, "changes": {
                CHANGE_ID: {"kind": "git-only", "commit": sha}
            }}), encoding="utf-8")
            git(root, "add", ".")
            git(root, "commit", "-qm", "register source rollback")
            before = git(root, "rev-parse", "HEAD")
            proc = subprocess.run([sys.executable, str(ROOT / "scripts" / "rollback"),
                "--to", CHANGE_ID, "--repo", str(root)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(target.read_text(encoding="utf-8"), original)
            self.assertEqual(git(root, "status", "--porcelain"), "")
            restore = "restore-points/" + CHANGE_ID + "-" + before[:12]
            self.assertEqual(git(root, "rev-parse", restore), before)
            self.assertIn("NOT_RESTORED:", proc.stdout)
