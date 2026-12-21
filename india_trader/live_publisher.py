"""Native durable outbox delivery to authenticated Worker/D1 only.

Local JSONL/database snapshots are recovery evidence, never upload sources.
No GitHub, KV, direct Cloudflare API, or snapshot-to-event fallback.
"""
from __future__ import annotations

import threading
import time

from india_trader.engine_outbox import EngineTransport


class LivePublisher:
    def __init__(self, outbox, session_date: str, *, transport=None, heartbeat=None):
        self.outbox = outbox
        self.session_date = session_date
        if transport is not None:
            self.transport = transport
        else:
            try:
                self.transport = EngineTransport.from_environment()
            except (ValueError, TypeError):
                # Token not configured — run session without D1 push.
                # Events stay durable in local SQLite outbox for later delivery.
                print("[live-publisher] CF_ENGINE_INGEST_TOKEN not set — D1 push disabled, local outbox only", flush=True)
                self.transport = None
        self._stop = threading.Event()
        self._pending = threading.Event()
        self._thread = None
        self._push_count = 0
        self._error_count = 0
        self._last_push_time = None
        self.heartbeat = heartbeat
        self._next_heartbeat = 0.0
        self._heartbeat_errors = 0

    def start(self):
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._push_loop, name="engine-d1-outbox", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._pending.set()
        if self._thread:
            self._thread.join(timeout=20)
            if self._thread.is_alive():
                raise RuntimeError("ENGINE_PUBLISHER_STOP_PENDING: keep durable store open")

    def notify(self, reason="event"):
        self._pending.set()

    @property
    def stats(self):
        return dict(push_count=self._push_count, error_count=self._error_count,
                    last_push=self._last_push_time, heartbeat_errors=self._heartbeat_errors)

    def _do_heartbeat(self, *, force=False):
        if self.transport is None or self.heartbeat is None or not force and time.monotonic() < self._next_heartbeat:
            return
        self._next_heartbeat = time.monotonic() + 30
        try:
            self.transport.send_heartbeat(self.heartbeat())
        except Exception:
            self._heartbeat_errors += 1

    def _do_push(self):
        if self.transport is None:
            return 0
        try:
            count = self.outbox.deliver(self.transport)
            self._push_count += count
            if count:
                self._last_push_time = time.monotonic()
            return count
        except Exception:
            # Never print exception bodies: clients may embed credentials/URLs.
            self._error_count += 1
            return 0
        finally:
            # Close this publisher thread's SQLite handle, not another thread's.
            self.outbox.database.close()

    def _push_loop(self):
        while not self._stop.is_set():
            self._do_heartbeat()
            if not self._do_push():
                self._pending.wait(timeout=1)
                self._pending.clear()
        # One final bounded attempt; failures remain durable PENDING events.
        self._do_push()
        self._do_heartbeat(force=True)
