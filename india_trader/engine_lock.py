"""User-wide local paper-engine mutex; OS releases ownership after a crash.

This coordinates instrumented laptop runners only, not distributed workers.
Keep the lock file: deleting it could let another process lock a new inode.
"""
from __future__ import annotations

import os
from pathlib import Path


class EngineAlreadyRunning(RuntimeError):
    pass


class EngineLock:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._file = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = self.path.open("a+b")
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0, os.SEEK_END)
                if handle.tell() == 0:
                    handle.write(b"\0")
                    handle.flush()
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            handle.close()
            raise EngineAlreadyRunning("Paper engine mutex unavailable; startup refused") from exc
        self._file = handle
        return self

    def __exit__(self, *_):
        if self._file is not None:
            # Closing releases the OS lock even during exception unwinding.
            self._file.close()
            self._file = None


def paper_engine_lock():
    if os.name == "nt":
        root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        root = Path.home() / ".local" / "state"
    return EngineLock(root / "Algobani" / "paper-engine.lock")
