"""SQLite database for Algobani session data — WAL mode for concurrent access.

Replaces JSONL journals with structured storage. Single writer thread,
multiple reader threads. PAPER ONLY — stores observed data, never fabricates.

Tables:
  sessions     — one row per trading day session
  candles      — 1-min / 5-min OHLCV bars per market
  signals      — strategy detector signals
  trades       — paper trade lifecycle (open/close/blocked)
  events       — catch-all event log (replaces JSONL lines)
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
import threading
from pathlib import Path
from typing import Optional


_DB_PATH = Path("trader/algobani.db")
_SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS sessions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    date        TEXT NOT NULL,
    start_time  TEXT NOT NULL,
    end_time    TEXT,
    status      TEXT DEFAULT 'RUNNING',
    mode        TEXT DEFAULT 'PAPER_ONLY',
    enabled     TEXT,  -- JSON list of enabled strategy names
    capital     TEXT,  -- 'UNCAPPED_PAPER_RESEARCH' or numeric
    UNIQUE(date, start_time)
);

CREATE TABLE IF NOT EXISTS candles (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    market      TEXT NOT NULL,          -- NIFTY | SENSEX
    timeframe   TEXT NOT NULL DEFAULT '5m',
    ts          TEXT NOT NULL,          -- bar open time ISO
    open        REAL NOT NULL,
    high        REAL NOT NULL,
    low         REAL NOT NULL,
    close       REAL NOT NULL,
    volume      REAL DEFAULT 0,
    UNIQUE(market, timeframe, ts)
);

CREATE TABLE IF NOT EXISTS signals (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER REFERENCES sessions(id),
    ts          TEXT NOT NULL,
    strategy    TEXT NOT NULL,
    market      TEXT NOT NULL,
    action      TEXT NOT NULL,          -- OPEN | CLOSE
    side        INTEGER,               -- 1=LONG, -1=SHORT
    price       REAL,
    bar_time    TEXT,
    reason      TEXT
);

CREATE TABLE IF NOT EXISTS trades (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      INTEGER REFERENCES sessions(id),
    strategy        TEXT NOT NULL,
    market          TEXT NOT NULL,
    action          TEXT NOT NULL,      -- OPEN | CLOSE | OPEN_BLOCKED | OPEN_SKIPPED
    ts              TEXT NOT NULL,
    symbol          TEXT,
    exchange        TEXT,
    side            INTEGER,
    entry_premium   REAL,
    exit_premium    REAL,
    qty             INTEGER,
    sl              REAL,
    tp              REAL,
    exit_type       TEXT,               -- SL | TP | TRAIL | EOD | MANUAL_EXIT
    gross_pnl       REAL,
    fees            REAL,
    net_pnl         REAL,
    reason          TEXT,               -- for blocked/skipped
    signal_time     TEXT,
    extra           TEXT                -- JSON blob for additional fields
);

CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER REFERENCES sessions(id),
    ts          TEXT NOT NULL,
    event       TEXT NOT NULL,
    data        TEXT                    -- JSON blob
);

CREATE INDEX IF NOT EXISTS idx_candles_market_ts ON candles(market, ts);
CREATE INDEX IF NOT EXISTS idx_trades_session ON trades(session_id, strategy);
CREATE INDEX IF NOT EXISTS idx_trades_ts ON trades(ts);
CREATE INDEX IF NOT EXISTS idx_signals_session ON signals(session_id, strategy);
CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id, event);
"""


class AlgobaniDB:
    """Thread-safe SQLite database with WAL mode.

    Use as context manager for auto-close, or call close() explicitly.
    All writes go through the single _write_lock to serialize.
    Reads are concurrent thanks to WAL.
    """

    def __init__(self, path: Optional[str | Path] = None):
        self.path = Path(path) if path else _DB_PATH
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._write_lock = threading.Lock()
        self._local = threading.local()
        # Initialize schema on the main connection
        conn = self._conn()
        conn.executescript(SCHEMA)
        # Set schema version
        conn.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)",
            ("schema_version", str(_SCHEMA_VERSION)),
        )
        conn.commit()

    def _conn(self) -> sqlite3.Connection:
        """Per-thread connection with WAL mode."""
        if not hasattr(self._local, "conn") or self._local.conn is None:
            conn = sqlite3.connect(str(self.path), timeout=30)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA busy_timeout=5000")
            conn.row_factory = sqlite3.Row
            self._local.conn = conn
        return self._local.conn

    def close(self):
        if hasattr(self._local, "conn") and self._local.conn:
            self._local.conn.close()
            self._local.conn = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ---------------------------------------------------------------- sessions
    def start_session(self, date: str, start_time: str, enabled: list[str],
                      capital: str = "UNCAPPED_PAPER_RESEARCH") -> int:
        with self._write_lock:
            conn = self._conn()
            cur = conn.execute(
                "INSERT INTO sessions(date, start_time, status, enabled, capital) "
                "VALUES (?, ?, 'RUNNING', ?, ?)",
                (date, start_time, json.dumps(enabled), capital),
            )
            conn.commit()
            return cur.lastrowid

    def end_session(self, session_id: int, end_time: str, status: str = "COMPLETE"):
        with self._write_lock:
            conn = self._conn()
            conn.execute(
                "UPDATE sessions SET end_time=?, status=? WHERE id=?",
                (end_time, status, session_id),
            )
            conn.commit()

    def get_session(self, session_id: int) -> Optional[dict]:
        row = self._conn().execute(
            "SELECT * FROM sessions WHERE id=?", (session_id,)
        ).fetchone()
        return dict(row) if row else None

    # ---------------------------------------------------------------- candles
    def upsert_candles(self, market: str, bars: list[dict], timeframe: str = "5m"):
        """Bulk upsert candle bars. Each bar: {ts, open, high, low, close, volume}."""
        if not bars:
            return
        with self._write_lock:
            conn = self._conn()
            conn.executemany(
                "INSERT OR REPLACE INTO candles(market, timeframe, ts, open, high, low, close, volume) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [(market, timeframe, b["ts"], b["open"], b["high"], b["low"],
                  b["close"], b.get("volume", 0)) for b in bars],
            )
            conn.commit()

    def get_candles(self, market: str, date: str, timeframe: str = "5m") -> list[dict]:
        rows = self._conn().execute(
            "SELECT * FROM candles WHERE market=? AND timeframe=? AND ts LIKE ? ORDER BY ts",
            (market, timeframe, f"{date}%"),
        ).fetchall()
        return [dict(r) for r in rows]

    # ---------------------------------------------------------------- signals
    def record_signal(self, session_id: int, ts: str, strategy: str,
                      market: str, action: str, side: int = None,
                      price: float = None, bar_time: str = None,
                      reason: str = None) -> int:
        with self._write_lock:
            conn = self._conn()
            cur = conn.execute(
                "INSERT INTO signals(session_id, ts, strategy, market, action, side, price, bar_time, reason) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (session_id, ts, strategy, market, action, side, price, bar_time, reason),
            )
            conn.commit()
            return cur.lastrowid

    # ---------------------------------------------------------------- trades
    def record_trade(self, session_id: int, **kwargs) -> int:
        """Record a trade event. Required: strategy, market, action, ts."""
        extra_keys = set(kwargs) - {
            "strategy", "market", "action", "ts", "symbol", "exchange",
            "side", "entry_premium", "exit_premium", "qty", "sl", "tp",
            "exit_type", "gross_pnl", "fees", "net_pnl", "reason",
            "signal_time",
        }
        extra = json.dumps({k: kwargs.pop(k) for k in extra_keys}) if extra_keys else None
        cols = ["session_id"] + list(kwargs.keys()) + ["extra"]
        vals = [session_id] + list(kwargs.values()) + [extra]
        placeholders = ", ".join("?" * len(cols))
        col_names = ", ".join(cols)
        with self._write_lock:
            conn = self._conn()
            cur = conn.execute(
                f"INSERT INTO trades({col_names}) VALUES ({placeholders})", vals
            )
            conn.commit()
            return cur.lastrowid

    def get_trades(self, session_id: int, strategy: str = None) -> list[dict]:
        if strategy:
            rows = self._conn().execute(
                "SELECT * FROM trades WHERE session_id=? AND strategy=? ORDER BY ts",
                (session_id, strategy),
            ).fetchall()
        else:
            rows = self._conn().execute(
                "SELECT * FROM trades WHERE session_id=? ORDER BY ts",
                (session_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    # ---------------------------------------------------------------- events
    def record_event(self, session_id: int, ts: str, event: str, data: dict = None) -> int:
        with self._write_lock:
            conn = self._conn()
            cur = conn.execute(
                "INSERT INTO events(session_id, ts, event, data) VALUES (?, ?, ?, ?)",
                (session_id, ts, event, json.dumps(data, default=str) if data else None),
            )
            conn.commit()
            return cur.lastrowid

    def get_events(self, session_id: int, event_type: str = None) -> list[dict]:
        if event_type:
            rows = self._conn().execute(
                "SELECT * FROM events WHERE session_id=? AND event=? ORDER BY ts",
                (session_id, event_type),
            ).fetchall()
        else:
            rows = self._conn().execute(
                "SELECT * FROM events WHERE session_id=? ORDER BY ts",
                (session_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    # ---------------------------------------------------------------- queries
    def session_summary(self, session_id: int) -> dict:
        """Build a summary dict for the monitor feed from DB data."""
        trades = self.get_trades(session_id)
        opens = [t for t in trades if t["action"] == "OPEN"]
        closes = [t for t in trades if t["action"] == "CLOSE"]
        blocked = [t for t in trades if t["action"] in ("OPEN_BLOCKED", "OPEN_SKIPPED")]
        pnls = [t["net_pnl"] for t in closes if t["net_pnl"] is not None]
        wins = [p for p in pnls if p > 0]
        by_strat = {}
        for t in closes:
            s = t["strategy"]
            by_strat.setdefault(s, []).append(t.get("net_pnl"))
        strategies = []
        for strat, ps in sorted(by_strat.items()):
            good = [x for x in ps if x is not None]
            w = [x for x in good if x > 0]
            strategies.append({
                "name": strat,
                "pnl": round(sum(good), 2),
                "trades": len(ps),
                "win": f"{round(100 * len(w) / len(good))}%" if good else "—",
            })

        # Open positions
        open_positions = []
        for t in opens:
            # Check if this position was closed
            sym = t.get("symbol", "")
            is_closed = any(
                c.get("symbol") == sym and c.get("strategy") == t.get("strategy")
                for c in closes
            )
            if not is_closed:
                open_positions.append({
                    "strategy": t["strategy"],
                    "symbol": sym,
                    "entry": t.get("entry_premium"),
                    "sl": t.get("sl"),
                    "tp": t.get("tp"),
                    "qty": t.get("qty"),
                    "time": t.get("ts", "")[:16],
                    "status": "OPEN",
                })

        session = self.get_session(session_id)
        return {
            "session_date": session["date"] if session else "",
            "status": session["status"] if session else "NO_SESSION",
            "source": "LIVE",
            "day": {
                "net_pnl": round(sum(pnls), 2) if pnls else 0,
                "trades": len(closes),
                "win_rate": f"{round(100 * len(wins) / len(pnls))}%" if pnls else "—",
            },
            "strategies": strategies,
            "open_positions": open_positions,
            "history": [
                [
                    t.get("ts", "")[:16], t["strategy"], t.get("symbol", ""),
                    t.get("entry_premium"), t.get("exit_premium"),
                    t.get("exit_type", ""), round(t["net_pnl"], 2) if t["net_pnl"] else None,
                    t.get("signal_time", ""), t.get("qty"), "CLOSED",
                ]
                for t in closes[-60:]
            ],
        }
