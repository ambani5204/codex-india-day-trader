"""Instant monitor publisher — pushes to Cloudflare KV on every state change.

Replaces the 5-minute timer (mid_session_monitor_publisher). Pushes happen:
  1. On every trade OPEN/CLOSE event (instant)
  2. On every new signal detection (instant)
  3. On session start/end (instant)
  4. Fallback heartbeat every 60s (keeps status fresh)

The monitor app polls CF KV every 5-10 seconds, so total latency is:
  trade event → ~200ms CF KV PUT → ~5s app poll = ~5s end-to-end

Also pushes to GitHub monitor-data branch every 5 minutes (backup).

PAPER ONLY — publishes what the engine observed, never invents data.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import urllib.error
from pathlib import Path
from typing import Callable, Optional

from india_trader.core import IST

CF_KV_NAMESPACE = "8fa3d9bebdaa4d83b05ed53f6862d2be"
CF_WORKER_BASE = "https://algobani-monitor-api.ambani5204.workers.dev"


class LivePublisher:
    """Event-driven publisher that pushes to CF KV instantly on state changes.

    Thread-safe: multiple strategy threads can call notify() concurrently.
    """

    def __init__(self, build_feed: Callable[[], dict],
                 session_date: str,
                 github_push_interval: int = 300):
        self.build_feed = build_feed
        self.session_date = session_date
        self.github_push_interval = github_push_interval

        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._pending = threading.Event()  # set when a push is needed
        self._thread: Optional[threading.Thread] = None
        self._gh_thread: Optional[threading.Thread] = None

        self._last_push_time: Optional[float] = None
        self._push_count = 0
        self._error_count = 0
        self._last_feed: Optional[dict] = None

        # Rate limiting: min 2 seconds between pushes
        self._min_interval = 2.0

    def start(self):
        """Start publisher threads."""
        self._stop.clear()
        # Instant push thread (CF KV)
        self._thread = threading.Thread(
            target=self._push_loop, name="live-publisher", daemon=True
        )
        self._thread.start()
        # GitHub backup push thread
        self._gh_thread = threading.Thread(
            target=self._github_loop, name="github-publisher", daemon=True
        )
        self._gh_thread.start()

    def stop(self):
        """Stop publisher threads. Does one final push."""
        self._stop.set()
        self._pending.set()  # wake up for final push
        if self._thread:
            self._thread.join(timeout=15)
        if self._gh_thread:
            self._gh_thread.join(timeout=15)

    def notify(self, reason: str = "event"):
        """Signal that a push is needed (called from strategy threads)."""
        self._pending.set()

    @property
    def stats(self) -> dict:
        return {
            "push_count": self._push_count,
            "error_count": self._error_count,
            "last_push": self._last_push_time,
        }

    def _push_loop(self):
        """Main loop: wait for notify(), then push to CF KV."""
        # Initial push on start
        self._do_push()

        while not self._stop.is_set():
            # Wait for a notification or heartbeat timeout
            triggered = self._pending.wait(timeout=60.0)
            self._pending.clear()

            # Rate limit
            if self._last_push_time:
                elapsed = time.monotonic() - self._last_push_time
                if elapsed < self._min_interval:
                    time.sleep(self._min_interval - elapsed)

            self._do_push()

        # Final push on stop
        self._do_push()

    def _do_push(self):
        """Build feed and push to CF KV."""
        try:
            feed = self.build_feed()
            if feed is None:
                return
            feed["generated_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")

            with self._lock:
                self._last_feed = feed

            self._push_to_cf_kv(feed)
            self._last_push_time = time.monotonic()
            self._push_count += 1
        except Exception as exc:
            self._error_count += 1
            # Don't crash the publisher thread on errors
            print(f"[live-publisher] push error: {exc}", flush=True)

    def _push_to_cf_kv(self, feed: dict):
        """Push feed data to Cloudflare KV via the worker API."""
        # Method 1: Push via CF Worker authenticated endpoint (preferred)
        auth_token = os.environ.get("CF_WORKER_AUTH_TOKEN") or os.environ.get("MONITOR_AUTH_TOKEN")
        if auth_token:
            self._push_via_worker(feed, auth_token)
            return

        # Method 2: Push via Cloudflare KV API directly
        cf_token = os.environ.get("CLOUDFLARE_API_TOKEN")
        cf_account = os.environ.get("CLOUDFLARE_ACCOUNT_ID")
        if cf_token and cf_account:
            self._push_via_cf_api(feed, cf_token, cf_account)
            return

    def _push_via_worker(self, feed: dict, auth_token: str):
        """Push via the CF Worker's authenticated PUT endpoint."""
        data = json.dumps(feed).encode("utf-8")
        req = urllib.request.Request(
            f"{CF_WORKER_BASE}/data.json",
            data=data,
            method="PUT",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {auth_token}",
            },
        )
        try:
            urllib.request.urlopen(req, timeout=10)
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError):
            # Fall through to CF API if worker fails
            cf_token = os.environ.get("CLOUDFLARE_API_TOKEN")
            cf_account = os.environ.get("CLOUDFLARE_ACCOUNT_ID")
            if cf_token and cf_account:
                self._push_via_cf_api(feed, cf_token, cf_account)

    def _push_via_cf_api(self, feed: dict, cf_token: str, cf_account: str):
        """Push via Cloudflare KV REST API directly."""
        data = json.dumps(feed).encode("utf-8")
        url = (f"https://api.cloudflare.com/client/v4/accounts/{cf_account}"
               f"/storage/kv/namespaces/{CF_KV_NAMESPACE}/values/data.json")
        req = urllib.request.Request(
            url, data=data, method="PUT",
            headers={
                "Authorization": f"Bearer {cf_token}",
                "Content-Type": "application/octet-stream",
            },
        )
        urllib.request.urlopen(req, timeout=10)

    def _github_loop(self):
        """Backup: push to GitHub monitor-data branch every N seconds."""
        token = os.environ.get("GITHUB_TOKEN")
        repo = os.environ.get("GITHUB_REPOSITORY", "ambani5204/codex-india-day-trader")
        if not token:
            return

        # Wait before first GitHub push
        for _ in range(24):
            if self._stop.is_set():
                return
            time.sleep(5)

        while not self._stop.is_set():
            try:
                with self._lock:
                    feed = self._last_feed
                if feed:
                    self._push_to_github(feed, token, repo)
            except Exception as exc:
                detail = str(exc)
                if token and token in detail:
                    detail = detail.replace(token, "[REDACTED]")
                print(f"[live-publisher] github push error: {detail}", flush=True)

            for _ in range(self.github_push_interval // 5):
                if self._stop.is_set():
                    return
                time.sleep(5)

        # Final GitHub push
        try:
            with self._lock:
                feed = self._last_feed
            if feed and token:
                self._push_to_github(feed, token, repo)
        except Exception:
            pass

    def _push_to_github(self, feed: dict, token: str, repo: str):
        """Push feed to monitor-data branch on GitHub."""
        from deploy.mid_session_monitor_publisher import publish_once
        try:
            publish_once(self.session_date, token, repo)
        except Exception:
            # Non-critical — CF KV is the primary channel
            pass
