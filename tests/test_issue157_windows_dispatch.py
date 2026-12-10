"""Windows-only synthetic workers; never inspect or stop unrelated processes."""
import contextlib
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from deploy import algobani_dispatch as dispatch
from deploy.algobani_queue import TaskQueue


@unittest.skipUnless(os.name == "nt", "native Windows containment")
class WindowsDispatch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="dispatch tests ")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.q = TaskQueue(str(self.root / "q.sqlite"))
        self.addCleanup(self.q.close)

    def worker(self, body):
        script = self.root / "worker with spaces.py"
        script.write_text(body, encoding="utf-8")
        return [sys.executable, str(script)]

    def claim(self):
        self.q.add_task("OWNED_TEST", "synthetic", max_attempts=1)
        return self.q.claim("test-owner", 60)

    def assert_stopped(self, pid):
        # Only called for PIDs written by this test's own worker.
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x100000, False, pid)
        if not handle:
            self.assertEqual(ctypes.get_last_error(), 87)  # already gone
            return
        try:
            self.assertEqual(kernel.WaitForSingleObject(handle, 5000), 0, "owned descendant survived")
        finally:
            kernel.CloseHandle(handle)

    def test_success_is_done_not_cleanup_failure(self):
        cmd = self.worker("print('synthetic success')")
        outcome, info = dispatch.subprocess_runner(cmd, timeout=10)(self.claim())
        self.assertEqual(outcome, "done")
        self.assertEqual(info["exit_code"], 0)

    def test_cli_quoted_paths_and_database_teardown(self):
        cmd = self.worker("print('synthetic CLI success')")
        db = str(self.root / "cli.sqlite")
        dispatch.main(["add", "--db", db, "--id", "CLI", "--title", "synthetic"])
        dispatch.main(["run", "--db", db, "--worker-cmd", subprocess.list2cmdline(cmd),
                       "--max-tasks", "1"])
        with contextlib.closing(TaskQueue(db)) as q:
            self.assertEqual(q.counts()["done"], 1)
        # Windows rename fails if any SQLite connection still owns the file.
        Path(db).rename(self.root / "closed.sqlite")

    def tree_worker(self, exit_parent=False):
        marker = self.root / "owned-pids.json"
        # A grandchild creates its own child; both must be in the job.
        child = "import subprocess,sys,time,json; p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); " + f"open({str(marker)!r},'w').write(json.dumps([__import__('os').getpid(),p.pid])); time.sleep(60)"
        body = "import subprocess,sys,time\np=subprocess.Popen([sys.executable,'-c'," + repr(child) + "])\n"
        body += f"from pathlib import Path\nmarker=Path({str(marker)!r})\nwhile not marker.exists() or not marker.read_text(): time.sleep(0.01)\n"
        body += "sys.exit(0)\n" if exit_parent else "time.sleep(60)\n"
        return self.worker(body), marker

    def test_successful_parent_cannot_leave_descendants(self):
        cmd, marker = self.tree_worker(exit_parent=True)
        outcome, _ = dispatch.subprocess_runner(cmd, timeout=15)(self.claim())
        self.assertEqual(outcome, "done")
        for pid in json.loads(marker.read_text()):
            self.assert_stopped(pid)

    def test_timeout_cleans_worker_children_and_grandchildren(self):
        cmd, marker = self.tree_worker()
        outcome, info = dispatch.subprocess_runner(cmd, timeout=3)(self.claim())
        self.assertEqual(outcome, "failed")
        self.assertIn("timeout", info["error"])
        self.assertTrue(marker.exists(), "test descendants never started")
        self.assert_stopped(info["pid"])
        for pid in json.loads(marker.read_text()):
            self.assert_stopped(pid)

    def test_lost_lease_cleans_descendants(self):
        cmd, marker = self.tree_worker()
        def heartbeat():
            if marker.exists() and marker.read_text():
                raise RuntimeError("synthetic lease lost")
        outcome, info = dispatch.subprocess_runner(cmd, timeout=15, heartbeat=heartbeat,
                                                   heartbeat_every=0.05)(self.claim())
        self.assertEqual(outcome, "failed")
        self.assertTrue(info["lease_lost"])
        for pid in json.loads(marker.read_text()):
            self.assert_stopped(pid)

    def test_interruption_cleans_descendants(self):
        cmd, marker = self.tree_worker()
        def heartbeat():
            if marker.exists() and marker.read_text():
                raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            dispatch.subprocess_runner(cmd, timeout=15, heartbeat=heartbeat,
                                       heartbeat_every=0.05)(self.claim())
        for pid in json.loads(marker.read_text()):
            self.assert_stopped(pid)

    def test_assignment_failure_never_runs_worker(self):
        marker = self.root / "must-not-run"
        cmd = self.worker(f"from pathlib import Path; Path({str(marker)!r}).write_text('BAD')")
        with patch.object(dispatch._WindowsJob, "assign", side_effect=OSError("synthetic assignment refused")):
            with self.assertRaises(OSError):
                dispatch.subprocess_runner(cmd, timeout=10)(self.claim())
        self.assertFalse(marker.exists())

    def test_dispatcher_hard_exit_closes_job_and_descendants(self):
        cmd, marker = self.tree_worker()
        db = str(self.root / "crash.sqlite")
        # This dispatcher is created and owned exclusively by this test.
        script = ("from deploy.algobani_queue import TaskQueue; "
                  "from deploy.algobani_dispatch import subprocess_runner; "
                  f"q=TaskQueue({db!r}); q.add_task('CRASH','synthetic'); "
                  f"subprocess_runner({cmd!r},timeout=30)(q.claim('test',60))")
        with subprocess.Popen([sys.executable, "-c", script],
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as owner:
            try:
                deadline = time.monotonic() + 15
                while not marker.exists() or not marker.read_text():
                    if owner.poll() is not None:
                        self.fail("synthetic dispatcher failed: " + owner.stderr.read().decode(errors="replace"))
                    if time.monotonic() >= deadline:
                        self.fail("synthetic descendants did not start")
                    time.sleep(0.02)
            finally:
                if owner.poll() is None:
                    owner.kill()  # exact handle of the dispatcher created above
                owner.wait(timeout=10)
        for pid in json.loads(marker.read_text()):
            self.assert_stopped(pid)

    def test_cli_error_also_closes_database(self):
        db = str(self.root / "error.sqlite")
        with patch.object(dispatch, "_split_worker_command", side_effect=ValueError("synthetic invalid command")):
            with self.assertRaises(ValueError):
                dispatch.main(["run", "--db", db, "--worker-cmd", "unused"])
        Path(db).rename(self.root / "closed-error.sqlite")

    def test_cleanup_does_not_stop_separate_test_owned_sibling(self):
        with subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as sibling:
            try:
                cmd = self.worker("print('contained success')")
                outcome, _ = dispatch.subprocess_runner(cmd, timeout=10)(self.claim())
                self.assertEqual(outcome, "done")
                self.assertIsNone(sibling.poll(), "cleanup escaped its owned job")
            finally:
                if sibling.poll() is None:
                    sibling.kill()  # exact handle of this test-created sibling
                sibling.wait(timeout=10)
