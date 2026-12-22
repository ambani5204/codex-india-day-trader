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

from contextlib import closing, contextmanager
import datetime as dt
import json
import sqlite3
import threading
from pathlib import Path
from typing import Optional

from india_trader.engine_outbox import (SCHEMA as OUTBOX_SCHEMA, EngineOutbox,
                                       EngineObservationError, append_native,
                                       prepare_native, quarantine)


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

    def __init__(self, path: Optional[str | Path] = None, *, read_only: bool = False):
        self.path = Path(path) if path else _DB_PATH
        self.read_only = read_only
        if not read_only and self.path.is_file():
            self._check_engine_schema()
        if not read_only:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._write_lock = threading.Lock()
        self._local = threading.local()
        # Initialize schema on the main connection
        conn = self._conn()
        if read_only:
            return
        conn.executescript(SCHEMA + OUTBOX_SCHEMA)
        # Set schema version
        conn.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)",
            ("schema_version", str(_SCHEMA_VERSION)),
        )
        conn.commit()
        self.engine_outbox = EngineOutbox(self)

    def _check_engine_schema(self):
        """Read-only preflight before WAL/schema writes to a replacement report DB."""
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as probe:
            for table, required in {
                "trades": {"id", "session_id", "strategy", "market", "action", "ts", "symbol", "extra"},
                "sessions": {"id", "date", "start_time", "status"},
                "events": {"id", "session_id", "ts", "event", "data"},
            }.items():
                columns = probe.execute(f"PRAGMA table_info({table})").fetchall()
                extra_required = any(row[3] and row[4] is None and not row[5] and row[1] not in required and row[1] not in {"qty", "side"} for row in columns)
                if columns and (not required <= {row[1] for row in columns} or extra_required):
                    raise RuntimeError("ENGINE_DB_SCHEMA_INCOMPATIBLE: preserve source DB; use an explicitly admitted separate engine store")

    def _conn(self) -> sqlite3.Connection:
        """Per-thread connection with WAL mode."""
        if not hasattr(self._local, "conn") or self._local.conn is None:
            if self.read_only:
                conn = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)
                conn.execute("PRAGMA query_only=ON")
            else:
                conn = sqlite3.connect(str(self.path), timeout=30)
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA synchronous=FULL")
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

    def startup_blockers(self) -> list[dict]:
        """Read-only admission evidence; never repair or complete prior sessions."""
        blockers = []
        owners = {}
        for session in self._conn().execute("SELECT id,date,status FROM sessions ORDER BY id"):
            reason = None
            # A session blocks startup only while it is still in a non-terminal
            # state. STOPPED is terminal: the session crashed or was killed and
            # will never resume, so it must not wedge every later session.
            # Trade-identity evidence below is still checked for both terminal
            # states, so this relaxes liveness only, never integrity.
            if session["status"] not in ("COMPLETE", "STOPPED"):
                reason = "UNFINISHED_SESSION"
            else:
                identities = {"OPEN": set(), "CLOSE": set()}
                contracts = {}
                for trade in self.get_trades(session["id"]):
                    action = trade.get("action")
                    if action not in identities:
                        continue
                    try:
                        extra = json.loads(trade.get("extra") or "{}")
                        identity = extra.get("trade_id")
                        if not isinstance(identity, str) or not identity:
                            raise ValueError()
                    except (ValueError, TypeError, AttributeError):
                        reason = "MISSING_TRADE_IDENTITY"
                        break
                    if identity in owners and owners[identity] != session["id"]:
                        reason = "REUSED_TRADE_IDENTITY"
                        break
                    owners[identity] = session["id"]
                    contract = tuple(trade.get(field) for field in ("strategy", "market", "symbol"))
                    if any(not isinstance(value, str) or not value for value in contract):
                        reason = "MISSING_CONTRACT_IDENTITY"
                        break
                    if identity in contracts and contracts[identity] != contract:
                        reason = "TRADE_IDENTITY_CONFLICT"
                        break
                    contracts[identity] = contract
                    if identity in identities[action]:
                        reason = "REPEATED_TRADE_LIFECYCLE"
                        break
                    identities[action].add(identity)
                if reason is None and identities["OPEN"] != identities["CLOSE"]:
                    reason = "UNMATCHED_TRADE_LIFECYCLE"
            if reason:
                blockers.append({"session_id": session["id"], "date": session["date"],
                                 "status": session["status"], "reason": reason})
        return blockers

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
    def record_engine_observation(self, session_id: int, row: dict) -> str:
        """Domain observation, identity/sequence, and outbox commit atomically.

        Legacy record_trade/record_event remain local recovery APIs, never upload
        sources. Only this strict native path creates engine outbox entries.
        """
        with self._write_lock:
            conn = self._conn()
            conn.execute("BEGIN IMMEDIATE")
            try:
                try:
                    event, digest, duplicate = prepare_native(conn, session_id, row)
                except EngineObservationError as exc:
                    quarantine(conn, row, str(exc))
                    conn.commit()
                    raise
                if not duplicate:
                    if row["action"] in ("OPEN", "CLOSE"):
                        fields = {k: row[k] for k in ("strategy", "symbol", "side", "entry_premium", "exit_premium", "qty", "sl", "tp", "exit_type", "gross_pnl", "fees", "net_pnl", "reason", "signal_time") if row.get(k) is not None}
                        fields.update(strategy=event["strategy"], symbol=event["symbol"], qty=event["qty"], side=event["side"], market=event["market"], action=event["action"], ts=event["at"])
                        if isinstance(fields.get("fees"), dict):
                            fields["fees"] = fields["fees"].get("total")
                        extra = {key: row.get(key) for key in ("trade_id", "engine_instance_id", "entry_time") if row.get(key) is not None}
                        extra.update(event_id=event["event_id"], event_sequence=event["event_sequence"], provenance="NATIVE_ENGINE")
                        columns = ["session_id", *fields, "extra"]
                        conn.execute(f"INSERT INTO trades({','.join(columns)}) VALUES({','.join('?' for _ in columns)})", [session_id, *fields.values(), json.dumps(extra)])
                    else:
                        conn.execute("INSERT INTO events(session_id,ts,event,data) VALUES(?,?,?,?)", (session_id, event["at"], "SL_UPDATE", json.dumps({**row, "event_id": event["event_id"], "event_sequence": event["event_sequence"]})))
                    append_native(conn, event, digest)
                conn.commit()
                return event["event_id"]
            except BaseException:
                if conn.in_transaction:
                    conn.rollback()
                raise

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
    def _execution_report(self, sessions: list[dict], scope: dict, receipt_events=None, trailing_events=None) -> dict:
        from india_trader.trade_read_model import project
        rows, events = [], []
        for session in sessions:
            rows.extend(self.get_trades(session["id"]))
            for event in self.get_events(session["id"], "SL_UPDATE"):
                try:
                    data = json.loads(event.get("data") or "{}")
                    if not isinstance(data, dict):
                        raise ValueError()
                except (ValueError, TypeError):
                    data = {"_conflict": True}
                events.append({**data, "event": "SUITE_AUDIT", "action": "SL_UPDATE",
                               "session_id": session["id"], "ts": event["ts"],
                               "_source_id": f"sqlite-events:{event['id']}"})
        if receipt_events is not None:
            from india_trader.trade_read_model import link_receipts
            rows = link_receipts(rows, receipt_events)
        known_ids = set()
        for row in rows:
            try:
                extra = json.loads(row.get("extra") or "{}")
                if not isinstance(extra, dict):
                    raise ValueError()
            except (ValueError, TypeError):
                extra = {"_conflict": True}
            metadata = {key: extra[key] for key in
                        ("trade_id", "engine_instance_id", "entry_time", "signal_id", "event_sequence", "identity_source", "receipt_digest", "_conflict")
                        if key in extra}
            if isinstance(metadata.get("trade_id"), str) and metadata["trade_id"].strip():
                known_ids.add(metadata["trade_id"])
            elif metadata.get("trade_id") is not None:
                metadata["trade_id"] = None
                metadata["_conflict"] = True
            events.append({**row, **metadata, "event": "SUITE_AUDIT",
                           "_source_id": f"sqlite-trades:{row['id']}"})
        for index, event in enumerate(trailing_events or []):
            if event.get("trade_id") not in known_ids:
                continue
            if event.get("type") == "SL_UPDATE" or (event.get("event") == "SUITE_AUDIT" and event.get("action") == "SL_UPDATE"):
                events.append({**event, "event": "SUITE_AUDIT", "action": "SL_UPDATE",
                               "_source_id": event.get("_source_id", f"trailing-evidence:{index}")})
        return project(events, sessions, scope, len(events))

    @contextmanager
    def _report_snapshot(self):
        """All report queries see one consistent SQLite snapshot."""
        conn = self._conn()
        own_transaction = not conn.in_transaction
        if own_transaction:
            conn.execute("BEGIN")
        try:
            yield
        finally:
            if own_transaction:
                conn.rollback()

    def session_summary(self, session_id: int, *, receipt_events=None, trailing_events=None) -> dict:
        """Read-only identity-aware projection; no heuristic trade merging."""
        with self._report_snapshot():
            session = self.get_session(session_id)
            return self._execution_report([session] if session else [],
                                          {"kind": "SESSION", "date": session["date"] if session else None,
                                           "session_ids": [session_id] if session else []}, receipt_events, trailing_events)

    def day_summary(self, day: str, *, receipt_events=None, trailing_events=None) -> dict:
        dt.date.fromisoformat(day)
        with self._report_snapshot():
            sessions = [dict(row) for row in self._conn().execute(
                "SELECT * FROM sessions WHERE date=? ORDER BY id", (day,))]
            return self._execution_report(sessions, {"kind": "DAY", "date": day,
                                                   "session_ids": [row["id"] for row in sessions]}, receipt_events, trailing_events)
