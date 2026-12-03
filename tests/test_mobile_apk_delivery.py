"""CHG-20261203-2015: verify APK release is versioned and source rollback tested."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "build-apk.yml"
ID = "CHG-20261203-2015"

def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args],
                          check=True, capture_output=True, text=True).stdout.strip()

class ApkDelivery(unittest.TestCase):
    def test_auto_build_only_main_app_updates(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("  workflow_dispatch:", text)
        self.assertIn("  push:\\n    branches: [main]", text.replace("\\n", "\\n"))
        self.assertIn('      - "mobile/www/**"', text)
        self.assertIn('      - ".github/workflows/build-apk.yml"', text)
        self.assertIn("monitor-apk-${GITHUB_SHA::12}-${GITHUB_RUN_ID}", text)
        self.assertNotIn("gh release delete", text)
        self.assertNotIn("--cleanup-tag", text)
        self.assertIn("PAPER monitor only", text)

    def test_source_rollback_on_workflow_is_rehearsed(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            git(repo, "init", "-q")
            git(repo, "config", "user.name", "ALGOBANI rollback CI")
            git(repo, "config", "user.email", "rollback@invalid.example")
            original = "name: Build Monitor APK\\non:\\n  workflow_dispatch:\\n"
            modified = WORKFLOW.read_text(encoding="utf-8")
            source = repo / ".github/workflows/build-apk.yml"
            source.parent.mkdir(parents=True)
            source.write_text(original, encoding="utf-8")
            git(repo, "add", ".")
            git(repo, "commit", "-qm", "pre-change restore point")
            restore_sha = git(repo, "rev-parse", "HEAD")
            source.write_text(modified, encoding="utf-8")
            git(repo, "add", ".")
            git(repo, "commit", "-qm", "CHG-20261203-2015 workflow")
            changed_sha = git(repo, "rev-parse", "HEAD")
            manifest = repo / "ops/rollback_manifest.json"
            manifest.parent.mkdir()
            manifest.write_text(json.dumps({"schema_version": 1, "changes": {
                ID: {"kind": "git-only", "commit": changed_sha}
            }}), encoding="utf-8")
            git(repo, "add", ".")
            git(repo, "commit", "-qm", "register source rollback")
            pre_rollback = git(repo, "rev-parse", "HEAD")
            run = subprocess.run([sys.executable, str(ROOT/"scripts"/"rollback"),
                "--to", ID, "--repo", str(repo)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(source.read_text(encoding="utf-8"), original)
            self.assertEqual(git(repo, "status", "--porcelain"), "")
            self.assertEqual(git(repo, "rev-parse",
                "restore-points/" + ID + "-" + pre_rollback[:12]), pre_rollback)
            self.assertNotEqual(git(repo, "rev-parse", "HEAD"), restore_sha)

if __name__ == "__main__":
    unittest.main()
