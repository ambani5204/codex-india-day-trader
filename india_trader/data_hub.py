"""Shared market data hub — single Upstox connection for all strategies.

Replaces the duplicate API calls from multiple sidecars. One thread fetches
candles for all markets, stores in memory + SQLite, and notifies strategy
threads via threading.Event when new bars arrive.

PAPER ONLY — read-only market data, never places orders.
"""
from __future__ import annotations

import datetime as dt
import threading
import time
from typing import Callable, Dict, List, Optional

from india_trader.core import Bar, IST
from india_trader.db import AlgobaniDB
from india_trader.upstox import INDICES, UpstoxError, UpstoxReader


class MarketDataHub:
    """Single-threaded market data fetcher shared across all strategies.

    Usage:
        hub = MarketDataHub(api, db, session_id)
        hub.start()      # spawns background fetch thread
        # ... strategies read via hub.bars("NIFTY") ...
        hub.stop()
    """

    def __init__(self, api: UpstoxReader, db: AlgobaniDB,
                 session_id: int,
                 markets: tuple[str, ...] = ("NIFTY", "SENSEX"),
                 poll_interval: float = 15.0,
                 on_new_bars: Optional[Callable] = None):
        self.api = api
        self.db = db
        self.session_id = session_id
        self.markets = markets
        self.poll_interval = poll_interval
        self.on_new_bars = on_new_bars  # callback(market, bars, now)

        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._new_data = threading.Event()  # signaled on each new bar
        self._thread: Optional[threading.Thread] = None

        # In-memory bar cache: market -> list of today's Bar objects
        self._bars: Dict[str, List[Bar]] = {m: [] for m in markets}
        self._last_bar_time: Dict[str, Optional[dt.datetime]] = {m: None for m in markets}

        # Error tracking
        self._consecutive_errors: Dict[str, int] = {m: 0 for m in markets}
        self._last_error: Dict[str, str] = {}
        self._last_success: Dict[str, dt.datetime] = {}

    def health_snapshot(self, now=None):
        now = now or dt.datetime.now(IST)
        with self._lock:
            candles = {m: self._last_bar_time[m].isoformat() if self._last_bar_time[m] else None for m in self.markets}
            healthy = bool(self._thread and self._thread.is_alive()) and all(
                self._consecutive_errors[m] == 0 and m in self._last_success
                and 0 <= (now - self._last_success[m]).total_seconds() <= 45
                and self._last_bar_time[m] is not None
                and 300 <= (now - self._last_bar_time[m]).total_seconds() <= 600
                for m in self.markets)
            return {"data_healthy": healthy, "last_candle_at": candles,
                    "warming_up": any(len(self._bars[m]) < 21 for m in self.markets)}

    def start(self):
        """Start the background data fetch thread."""
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._fetch_loop, name="data-hub", daemon=True
        )
        self._thread.start()

    def stop(self):
        """Stop the background fetch thread."""
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=10)

    def wait_for_data(self, timeout: float = 30.0) -> bool:
        """Block until new bars arrive. Returns False on timeout."""
        self._new_data.clear()
        return self._new_data.wait(timeout=timeout)

    def bars(self, market: str) -> List[Bar]:
        """Get today's bars for a market (thread-safe copy)."""
        with self._lock:
            return list(self._bars.get(market, []))

    def last_bar_time(self, market: str) -> Optional[dt.datetime]:
        with self._lock:
            return self._last_bar_time.get(market)

    @property
    def is_alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _fetch_loop(self):
        """Main fetch loop — runs in background thread."""
        while not self._stop.is_set():
            now = dt.datetime.now(IST)
            any_new = False

            for market in self.markets:
                try:
                    raw = self.api.candles(INDICES[market])
                    with self._lock:
                        self._consecutive_errors[market] = 0
                        self._last_success[market] = now
                except UpstoxError as exc:
                    with self._lock:
                        self._consecutive_errors[market] += 1
                        self._last_error[market] = str(exc)
                    self.db.record_event(
                        self.session_id, now.isoformat(), "DATA_ERROR",
                        {"market": market, "error": str(exc),
                         "consecutive": self._consecutive_errors[market]},
                    )
                    continue

                # Filter to today's completed bars only
                today_bars = sorted(
                    (b for b in raw
                     if b.time.date() == now.date()
                     and b.time + dt.timedelta(minutes=5) <= now),
                    key=lambda b: b.time,
                )

                if not today_bars:
                    continue

                latest = today_bars[-1].time
                with self._lock:
                    prev_latest = self._last_bar_time.get(market)
                    if prev_latest == latest:
                        continue  # no new bar
                    self._bars[market] = today_bars
                    self._last_bar_time[market] = latest
                    any_new = True

                # Store in SQLite
                self.db.upsert_candles(market, [
                    {"ts": b.time.isoformat(), "open": b.open, "high": b.high,
                     "low": b.low, "close": b.close, "volume": b.volume}
                    for b in today_bars
                ])

                # Notify callback
                if self.on_new_bars:
                    try:
                        self.on_new_bars(market, today_bars, now)
                    except Exception:
                        pass  # don't crash data thread on callback error

            if any_new:
                self._new_data.set()

            # Sleep in short intervals so stop is responsive
            for _ in range(int(self.poll_interval * 2)):
                if self._stop.is_set():
                    return
                time.sleep(0.5)
