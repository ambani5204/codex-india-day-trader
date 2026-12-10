"""ALGOBANI completion-driven dispatcher (CHG-20261127-0955, issue #66).

Drains ready tasks from a ``TaskQueue`` by running a worker command as a real
subprocess per task. On completion it claims the next ready task immediately
(no schedule wait). The worker contract:

* env ``ALGOBANI_TASK_ID``, ``ALGOBANI_TASK_FENCE``, ``ALGOBANI_TASK_ATTEMPT``
  and ``ALGOBANI_TASK_PAYLOAD`` (JSON) describe the task; the payload is also
  written to the worker's stdin.
* exit 0  -> done (result records exit code, duration and stdout SHA-256 + tail)
* exit 75 -> blocked (EX_TEMPFAIL); last stderr line is the blocker text
* other   -> failed attempt (retried up to the task's max attempts)
* timeout -> failed attempt

The worker command is caller-supplied (e.g. ``codex exec ...`` for an actual
coding agent). This module performs no network, Firestore, broker or GitHub
operations itself and never places orders.

Usage::

    python -m deploy.algobani_dispatch add  --db q.sqlite --id T1 --title "..." [--dep T0] [--payload '{}']
    python -m deploy.algobani_dispatch run  --db q.sqlite --worker-cmd "python worker.py" [--max-tasks N]
    python -m deploy.algobani_dispatch status --db q.sqlite
    python -m deploy.algobani_dispatch unblock --db q.sqlite --id T1
    python -m deploy.algobani_dispatch recover --db q.sqlite      # cron watchdog fallback
    python -m deploy.algobani_dispatch requeue --db q.sqlite --id T1
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import signal
import socket
import subprocess
import sys
import tempfile
import time
from typing import Callable, Optional, Sequence

try:  # package import (tests, python -m deploy.algobani_dispatch)
    from deploy.algobani_queue import Claim, StaleClaim, TaskQueue
except ImportError:  # pragma: no cover - direct script execution
    from algobani_queue import Claim, StaleClaim, TaskQueue  # type: ignore

EX_TEMPFAIL = 75


class _WindowsJob:
    """Non-inherited kill-on-close job; no breakaway and no uncontained fallback."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes as w
        self.ctypes = ctypes
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        size = ctypes.c_size_t

        class Limits(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong),
                        ("PerJobUserTimeLimit", ctypes.c_longlong), ("LimitFlags", w.DWORD),
                        ("MinimumWorkingSetSize", size), ("MaximumWorkingSetSize", size),
                        ("ActiveProcessLimit", w.DWORD), ("Affinity", size),
                        ("PriorityClass", w.DWORD), ("SchedulingClass", w.DWORD)]

        class IO(ctypes.Structure):
            _fields_ = [(name, ctypes.c_ulonglong) for name in
                        ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                         "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

        class Extended(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", Limits), ("IoInfo", IO),
                        ("ProcessMemoryLimit", size), ("JobMemoryLimit", size),
                        ("PeakProcessMemoryUsed", size), ("PeakJobMemoryUsed", size)]

        class Accounting(ctypes.Structure):
            _fields_ = [(name, ctypes.c_longlong) for name in
                        ("TotalUserTime", "TotalKernelTime", "ThisPeriodTotalUserTime",
                         "ThisPeriodTotalKernelTime")] + [(name, w.DWORD) for name in
                        ("TotalPageFaultCount", "TotalProcesses", "ActiveProcesses",
                         "TotalTerminatedProcesses")]

        self.Accounting = Accounting
        for name, args, result in (
            ("CreateJobObjectW", [ctypes.c_void_p, w.LPCWSTR], w.HANDLE),
            ("SetInformationJobObject", [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD], w.BOOL),
            ("AssignProcessToJobObject", [w.HANDLE, w.HANDLE], w.BOOL),
            ("TerminateJobObject", [w.HANDLE, w.UINT], w.BOOL),
            ("QueryInformationJobObject", [w.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                           w.DWORD, ctypes.c_void_p], w.BOOL),
            ("ResumeThread", [w.HANDLE], w.DWORD),
            ("CloseHandle", [w.HANDLE], w.BOOL),
        ):
            fn = getattr(self.kernel, name)
            fn.argtypes, fn.restype = args, result
        self.handle = self.kernel.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = Extended()
        limits.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        try:
            self.check(self.kernel.SetInformationJobObject(
                self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)))
        except BaseException:
            self.close()
            raise

    def check(self, ok):
        if not ok:
            raise self.ctypes.WinError(self.ctypes.get_last_error())

    def assign(self, process_handle):
        self.check(self.kernel.AssignProcessToJobObject(self.handle, process_handle))

    def resume(self, thread_handle):
        if self.kernel.ResumeThread(thread_handle) == 0xFFFFFFFF:
            raise self.ctypes.WinError(self.ctypes.get_last_error())

    def terminate(self):
        self.check(self.kernel.TerminateJobObject(self.handle, 1))
        deadline = time.monotonic() + 10
        while True:
            accounting = self.Accounting()
            self.check(self.kernel.QueryInformationJobObject(
                self.handle, 1, self.ctypes.byref(accounting),
                self.ctypes.sizeof(accounting), None))
            if accounting.ActiveProcesses == 0:
                return
            if time.monotonic() >= deadline:
                raise TimeoutError("owned Windows job did not drain within 10 seconds")
            time.sleep(0.01)

    def close(self):
        if self.handle:
            handle, self.handle = self.handle, None
            self.check(self.kernel.CloseHandle(handle))


class _WindowsProcess:
    """CPython Windows process handles retained through suspended job assignment.

    _winapi is the same stdlib binding used by subprocess; retaining the primary
    thread handle avoids an assign-after-start race or enumerating any processes.
    Only the three redirected stdio handles are inherited, never the job handle.
    """

    def __init__(self, cmd, fin, fout, ferr, env, cwd):
        import _winapi
        import msvcrt
        self.api = _winapi
        self.job = _WindowsJob()
        self.handle = None
        self.returncode = None
        handles, thread = [], None
        try:
            current = _winapi.GetCurrentProcess()
            for stream in (fin, fout, ferr):
                handles.append(_winapi.DuplicateHandle(
                    current, msvcrt.get_osfhandle(stream.fileno()), current,
                    0, True, _winapi.DUPLICATE_SAME_ACCESS))
            startup = subprocess.STARTUPINFO()
            startup.dwFlags = subprocess.STARTF_USESTDHANDLES
            startup.hStdInput, startup.hStdOutput, startup.hStdError = handles
            startup.lpAttributeList = {"handle_list": handles}
            self.handle, thread, self.pid, _ = _winapi.CreateProcess(
                None, subprocess.list2cmdline(list(cmd)), None, None, True,
                0x4 | subprocess.CREATE_NO_WINDOW, env, cwd, startup)  # CREATE_SUSPENDED
            self.job.assign(self.handle)
            self.job.resume(thread)
        except BaseException:
            try:
                if self.handle is not None:
                    # This handle belongs only to the worker just created here.
                    _winapi.TerminateProcess(self.handle, 1)
                    _winapi.WaitForSingleObject(self.handle, 10000)
            finally:
                self.job.close()
                if self.handle is not None:
                    _winapi.CloseHandle(self.handle)
                    self.handle = None
            raise
        finally:
            if thread is not None:
                _winapi.CloseHandle(thread)
            for handle in handles:
                _winapi.CloseHandle(handle)

    def poll(self):
        if self.returncode is None and self.api.WaitForSingleObject(self.handle, 0) == 0:
            self.returncode = self.api.GetExitCodeProcess(self.handle)
        return self.returncode

    def wait(self, timeout=10):
        if self.returncode is None:
            if self.api.WaitForSingleObject(self.handle, int(timeout * 1000)) != 0:
                raise subprocess.TimeoutExpired("owned Windows worker", timeout)
            self.returncode = self.api.GetExitCodeProcess(self.handle)
        return self.returncode

    def cleanup(self):
        try:
            self.job.terminate()
            self.wait(timeout=10)
        finally:
            try:
                self.job.close()
            finally:
                self.api.CloseHandle(self.handle)


def _split_worker_command(command):
    if os.name != "nt":
        return shlex.split(command)
    import ctypes
    from ctypes import wintypes as w
    shell = ctypes.WinDLL("shell32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    shell.CommandLineToArgvW.argtypes = [w.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    shell.CommandLineToArgvW.restype = ctypes.POINTER(w.LPWSTR)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    count = ctypes.c_int()
    if not command.strip():
        raise ValueError("worker command must not be empty")
    argv = shell.CommandLineToArgvW(command.strip(), ctypes.byref(count))
    if not argv:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return [argv[i] for i in range(count.value)]
    finally:
        kernel.LocalFree(argv)


def _kill_group(proc: subprocess.Popen) -> None:
    """Terminate only this worker's owned containment and wait for cleanup."""
    if isinstance(proc, _WindowsProcess):
        proc.cleanup()
        return
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        pass
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:  # pragma: no cover
        pass


def subprocess_runner(cmd: Sequence[str], timeout: float = 3600.0,
                      heartbeat: Optional[Callable[[], None]] = None,
                      heartbeat_every: float = 30.0, cwd: Optional[str] = None):
    """Return a runner(claim) -> (outcome, info) that executes ``cmd``."""

    def run(claim: Claim):
        env = dict(os.environ)
        payload = json.dumps(claim.payload, sort_keys=True)
        env.update(ALGOBANI_TASK_ID=claim.task_id, ALGOBANI_TASK_FENCE=str(claim.fence),
                   ALGOBANI_TASK_ATTEMPT=str(claim.attempt), ALGOBANI_TASK_PAYLOAD=payload)
        start = time.monotonic()
        # Output goes to temp files, not pipes, so a verbose worker (e.g. an AI
        # agent) can never deadlock on a full pipe buffer while we poll.
        tf = dict(mode="w+", encoding="utf-8", errors="replace")
        with tempfile.TemporaryFile(**tf) as fout, tempfile.TemporaryFile(**tf) as ferr, \
                tempfile.TemporaryFile(**tf) as fin:
            fin.write(payload)
            fin.seek(0)
            # Windows assigns a suspended worker to a non-inherited job before
            # resume. POSIX uses a new session. Both clean up owned descendants
            # on success, timeout, lease loss, and Python-level interruption.
            if os.name == "nt":
                proc = _WindowsProcess(cmd, fin, fout, ferr, env, cwd)
            else:
                proc = subprocess.Popen(list(cmd), stdin=fin, stdout=fout, stderr=ferr, env=env,
                                        cwd=cwd, start_new_session=True)
            try:
                deadline = start + timeout
                next_hb = start + heartbeat_every
                while proc.poll() is None:
                    now = time.monotonic()
                    if now >= deadline:
                        return "failed", {"error": f"timeout after {timeout}s", "pid": proc.pid}
                    if heartbeat and now >= next_hb:
                        try:
                            heartbeat()
                        except Exception as exc:  # lease lost: stop the worker, never double-run
                            return "failed", {"error": f"lease lost: {exc}", "pid": proc.pid, "lease_lost": True}
                        next_hb = now + heartbeat_every
                    time.sleep(min(0.05, max(0.0, deadline - now)))
            finally:
                _kill_group(proc)
            fout.seek(0)
            ferr.seek(0)
            out, err = fout.read(), ferr.read()
        info = {
            "exit_code": proc.returncode,
            "pid": proc.pid,
            "duration_s": round(time.monotonic() - start, 3),
            "stdout_sha256": hashlib.sha256(out.encode()).hexdigest(),
            "stdout_tail": out[-500:],
        }
        if proc.returncode == 0:
            return "done", info
        last_err = (err.strip().splitlines() or [f"exit {proc.returncode}"])[-1][:500]
        if proc.returncode == EX_TEMPFAIL:
            info["blocker"] = last_err
            return "blocked", info
        info["error"] = last_err
        return "failed", info

    return run


def drain(queue: TaskQueue, runner, owner: str, lease_seconds: float = 300.0,
          max_tasks: Optional[int] = None, log: Callable[[str], None] = lambda m: None) -> list:
    """Claim -> run -> settle, repeatedly, until no ready task remains.

    Returns a list of (task_id, fence, outcome) in execution order.
    """
    history = []
    while max_tasks is None or len(history) < max_tasks:
        claim = queue.claim(owner, lease_seconds)
        if claim is None:
            break
        log(f"CLAIMED {claim.task_id} fence={claim.fence} attempt={claim.attempt}")
        try:
            outcome, info = runner(claim)
        except Exception as exc:  # worker harness crash -> failed attempt
            outcome, info = "failed", {"error": f"runner exception: {exc!r}"}
        try:
            if outcome == "done":
                status, ready = queue.complete(claim.task_id, owner, claim.fence, info)
                log(f"DONE {claim.task_id} ({status}); newly ready: {ready or 'none'}")
            elif info.get("lease_lost"):
                log(f"LEASE LOST {claim.task_id}: worker killed; watchdog will reassign")
                outcome = "stale"
            elif outcome == "blocked":
                queue.block(claim.task_id, owner, claim.fence, info.get("blocker", "blocked"))
                log(f"BLOCKED {claim.task_id}: {info.get('blocker')} -> waiting; moving on")
            else:
                new = queue.fail(claim.task_id, owner, claim.fence, info.get("error", "failed"))
                log(f"FAILED {claim.task_id} -> {new}")
                outcome = f"failed->{new}"
        except StaleClaim as exc:
            log(f"STALE {claim.task_id}: {exc}")
            outcome = "stale"
        history.append((claim.task_id, claim.fence, outcome))
    return history


def _owner() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="algobani_dispatch")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("--db", required=True)
    a.add_argument("--id", required=True)
    a.add_argument("--title", required=True)
    a.add_argument("--dep", action="append", default=[])
    a.add_argument("--payload", default="{}")
    a.add_argument("--max-attempts", type=int, default=3)
    a.add_argument("--priority", type=int, default=100)
    r = sub.add_parser("run")
    r.add_argument("--db", required=True)
    r.add_argument("--worker-cmd", required=True)
    r.add_argument("--lease", type=float, default=300.0)
    r.add_argument("--timeout", type=float, default=3600.0)
    r.add_argument("--max-tasks", type=int)
    r.add_argument("--owner", default=None)
    s = sub.add_parser("status")
    s.add_argument("--db", required=True)
    w = sub.add_parser("recover", help="watchdog pass: release expired leases")
    w.add_argument("--db", required=True)
    rq = sub.add_parser("requeue", help="human action: retry a failed task")
    rq.add_argument("--db", required=True)
    rq.add_argument("--id", required=True)
    rq.add_argument("--note", default="")
    u = sub.add_parser("unblock")
    u.add_argument("--db", required=True)
    u.add_argument("--id", required=True)
    u.add_argument("--note", default="")
    args = p.parse_args(argv)
    if args.cmd == "run":
        # SIGTERM -> SystemExit so the runner's finally kills the worker group.
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))

    q = TaskQueue(args.db)
    try:
        if args.cmd == "add":
            created = q.add_task(args.id, args.title, json.loads(args.payload), args.dep,
                                 args.max_attempts, args.priority)
            print(json.dumps({"id": args.id, "created": created}))
        elif args.cmd == "run":
            owner = args.owner or _owner()
            lease = args.lease
            state = {}

            def hb():
                c = state.get("claim")
                if c:
                    q.heartbeat(c.task_id, owner, c.fence, lease)

            inner = subprocess_runner(_split_worker_command(args.worker_cmd), args.timeout, hb,
                                      heartbeat_every=max(1.0, lease / 3))

            def runner(claim):
                state["claim"] = claim
                try:
                    return inner(claim)
                finally:
                    state.pop("claim", None)

            hist = drain(q, runner, owner, lease, args.max_tasks, log=lambda m: print(m, flush=True))
            print(json.dumps({"executed": hist, "counts": q.counts()}))
        elif args.cmd == "status":
            print(json.dumps({"counts": q.counts(), "ready": q.ready_ids(), "stuck": q.stuck_ids()}))
        elif args.cmd == "recover":
            print(json.dumps({"recovered": q.recover_expired()}))
        elif args.cmd == "requeue":
            q.requeue(args.id, args.note)
            print(json.dumps({"id": args.id, "status": "todo"}))
        elif args.cmd == "unblock":
            q.unblock(args.id, args.note)
            print(json.dumps({"id": args.id, "status": "todo"}))
    finally:
        q.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
