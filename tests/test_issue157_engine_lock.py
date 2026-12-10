"""OS mutex tests do not start a trading runner or contact a broker."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from india_trader.engine_lock import EngineLock, EngineAlreadyRunning


class EngineLockTests(unittest.TestCase):
    def test_exclusion_and_release_between_processes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "engine.lock"
            code = (
                "import sys; from pathlib import Path; "
                "from india_trader.engine_lock import EngineLock; "
                "lock=EngineLock(Path(sys.argv[1])); lock.__enter__(); "
                "print('LOCKED',flush=True); sys.stdin.readline(); lock.__exit__(None,None,None)"
            )
            child = subprocess.Popen([sys.executable, "-B", "-c", code, str(path)],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            try:
                self.assertEqual(child.stdout.readline().strip(), "LOCKED")
                with self.assertRaises(EngineAlreadyRunning):
                    with EngineLock(path):
                        self.fail("second process acquired lock")
            finally:
                child.communicate("release\n", timeout=10)
            self.assertEqual(child.returncode, 0)
            with EngineLock(path):
                self.assertTrue(path.exists())
            self.assertTrue(path.exists())  # never unlink the shared lock inode

    def test_duplicate_main_never_constructs_runner(self):
        from india_trader import session_runner
        with patch("india_trader.engine_lock.paper_engine_lock", side_effect=EngineAlreadyRunning("busy")), \
             patch.object(session_runner, "SessionRunner") as runner:
            with self.assertRaises(EngineAlreadyRunning):
                session_runner.main()
            runner.assert_not_called()
    def test_crashed_owner_releases_mutex(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "crash.lock"
            code = ("import sys; from pathlib import Path; "
                    "from india_trader.engine_lock import EngineLock; "
                    "lock=EngineLock(Path(sys.argv[1])); lock.__enter__(); "
                    "print('LOCKED',flush=True); sys.stdin.readline()")
            child = subprocess.Popen([sys.executable, "-B", "-c", code, str(path)],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            try:
                self.assertEqual(child.stdout.readline().strip(), "LOCKED")
                child.terminate()  # this disposable mutex test child only
                child.communicate(timeout=10)
                with EngineLock(path):
                    self.assertTrue(path.exists())
            finally:
                if child.poll() is None:
                    child.kill()
                    child.communicate(timeout=10)
