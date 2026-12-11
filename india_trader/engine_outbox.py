"""Native PAPER observations -> durable outbox -> authenticated Worker/D1.

No historical table scans, identity inference, broker orders, GitHub or KV writes.
The caller commits its domain row and append_native() in one SQLite transaction.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request


SCHEMA = """
CREATE TABLE IF NOT EXISTS engine_native_identity (
 trade_id TEXT PRIMARY KEY, identity_json TEXT NOT NULL, open_at TEXT NOT NULL,
 last_at TEXT NOT NULL, last_sequence INTEGER NOT NULL, closed INTEGER NOT NULL,
 current_stop REAL
);
CREATE TABLE IF NOT EXISTS engine_outbox (
 id INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL UNIQUE,
 trade_id TEXT NOT NULL, event_sequence INTEGER NOT NULL,
 observation_hash TEXT NOT NULL UNIQUE, payload_json TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT 'PENDING' CHECK(state IN ('PENDING','ACKED')),
 attempts INTEGER NOT NULL DEFAULT 0, next_attempt REAL NOT NULL DEFAULT 0,
 last_error TEXT, acknowledged_at REAL,
 UNIQUE(trade_id,event_sequence)
);
CREATE TABLE IF NOT EXISTS engine_observation_quarantine (
 id INTEGER PRIMARY KEY AUTOINCREMENT, reason TEXT NOT NULL,
 payload_json TEXT NOT NULL, created_at TEXT NOT NULL
);
"""
ACTIONS = {"OPEN", "SL_UPDATE", "CLOSE"}
DEFAULT_ENGINE_HOST = "algobani-monitor-api.ambanihimanshupatidar.workers.dev"
IDENTITY = ("trade_id", "engine_instance_id", "session_id", "strategy", "market", "symbol", "qty", "side")
AUDIT_FIELDS = set(IDENTITY) | {"action", "at", "ts", "underlying", "entry_premium", "exit_premium",
                              "sl", "tp", "old_sl", "new_sl", "gross_pnl", "net_pnl", "fees",
                              "options_charges", "exit_type", "entry_time", "paper_only"}


class EngineObservationError(ValueError):
    """Static reason code only: never includes credentials or raw observations."""


class TransportError(RuntimeError):
    pass


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _text(value):
    if not isinstance(value, str) or not value or value != value.strip() or len(value.encode("utf-16-le")) > 360 or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise EngineObservationError("MISSING_ENGINE_IDENTITY")
    return value


def _identity(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:@-]{0,127}", value):
        raise EngineObservationError("MISSING_ENGINE_IDENTITY")
    return value


def _stamp(value):
    try:
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})", value):
            raise ValueError()
        stamp = dt.datetime.fromisoformat(value)
        if stamp.year < 2000 or stamp.tzinfo is None or stamp.utcoffset() is None:
            raise ValueError()
        return stamp
    except (ValueError, TypeError):
        raise EngineObservationError("INVALID_OBSERVATION_TIME") from None


def _number(value, *, positive=False, nonnegative=False, nullable=False):
    if nullable and value is None:
        return None
    if type(value) not in (int, float) or not math.isfinite(value) or positive and value <= 0 or nonnegative and value < 0:
        raise EngineObservationError("INVALID_OBSERVATION_AMOUNT")
    return value


def quarantine(conn, row, reason):
    safe = {key: value for key, value in row.items() if key in AUDIT_FIELDS} if isinstance(row, dict) else {}
    # NaN is retained as diagnostic text rather than being sent as JSON numbers.
    conn.execute("INSERT INTO engine_observation_quarantine(reason,payload_json,created_at) VALUES(?,?,?)",
                 (reason, json.dumps(safe, sort_keys=True, default=str), dt.datetime.now(dt.timezone.utc).isoformat()))


def prepare_native(conn, session_id, row):
    """Validate only the supplied native observation; never infer an ID."""
    if not isinstance(row, dict) or row.get("action") not in ACTIONS:
        raise EngineObservationError("INVALID_ENGINE_ACTION")
    trade_id = _identity(row.get("trade_id"))
    engine_id = _identity(row.get("engine_instance_id"))
    sid = row.get("session_id")
    if sid is None or isinstance(sid, bool) or str(sid) != str(session_id):
        raise EngineObservationError("MISSING_ENGINE_IDENTITY")
    sid = _identity(str(sid))
    action = row["action"]
    at = row.get("at", row.get("ts"))
    stamp = _stamp(at)
    if row.get("at") is not None and row.get("ts") is not None and _stamp(row["ts"]) != stamp:
        raise EngineObservationError("EVENT_ALIAS_CONFLICT")
    market = row.get("market", row.get("underlying"))
    if row.get("market") is not None and row.get("underlying") is not None and row["market"] != row["underlying"]:
        raise EngineObservationError("EVENT_ALIAS_CONFLICT")
    state = conn.execute("SELECT * FROM engine_native_identity WHERE trade_id=?", (trade_id,)).fetchone()
    prior = json.loads(state["identity_json"]) if state else {}
    qty, side = row.get("qty", prior.get("qty")), row.get("side", prior.get("side"))
    if type(qty) is not int or not 0 < qty <= 2**53-1 or type(side) is not int or side not in (-1, 1):
        raise EngineObservationError("INVALID_CONTRACT_QUANTITY_OR_SIDE")
    if row.get("paper_only", True) is not True:
        raise EngineObservationError("PAPER_ONLY_REQUIRED")
    event = dict(trade_id=trade_id, engine_instance_id=engine_id, session_id=sid,
                 action=action, at=at, market=_text(market), strategy=_text(row.get("strategy")),
                 symbol=_text(row.get("symbol")), qty=qty, side=side, paper_only=True)
    if prior and any(event[key] != prior[key] for key in IDENTITY):
        raise EngineObservationError("TRADE_IDENTITY_CONFLICT")
    if action == "OPEN":
        event["entry_premium"] = _number(row.get("entry_premium"), positive=True)
        for key in ("sl", "tp"):
            if row.get(key) is not None:
                event[key] = _number(row[key], positive=True)
    elif action == "SL_UPDATE":
        event["new_sl"] = _number(row.get("new_sl"), positive=True)
        if row.get("old_sl") is not None:
            event["old_sl"] = _number(row["old_sl"], positive=True)
    else:
        event["exit_premium"] = _number(row.get("exit_premium"), positive=True)
        for key in ("gross_pnl", "net_pnl"):
            event[key] = _number(row.get(key), nullable=True)
        fees = row.get("fees")
        fees = fees.get("total") if isinstance(fees, dict) else fees
        fees = _number(fees, nonnegative=True, nullable=True)
        if row.get("options_charges") is not None and row["options_charges"] != fees:
            raise EngineObservationError("EVENT_ALIAS_CONFLICT")
        event["fees"] = fees
        if row.get("exit_type") is not None:
            event["exit_type"] = _text(row["exit_type"])
        if event["gross_pnl"] is not None and event["net_pnl"] is not None and fees is not None and abs(event["gross_pnl"] - fees - event["net_pnl"]) > 0.011:
            raise EngineObservationError("CLOSE_ACCOUNTING_CONFLICT")
    digest = hashlib.sha256(canonical(event).encode()).hexdigest()
    duplicate = conn.execute("SELECT event_id,payload_json FROM engine_outbox WHERE observation_hash=?", (digest,)).fetchone()
    if duplicate:
        return json.loads(duplicate["payload_json"]), digest, True
    session = conn.execute("SELECT status FROM sessions WHERE id=?", (session_id,)).fetchone()
    if session is None or session[0] != "RUNNING":
        raise EngineObservationError("NATIVE_SESSION_NOT_ACTIVE")
    if state:
        if action == "OPEN" or state["closed"]:
            raise EngineObservationError("REPEATED_OR_CLOSED_LIFECYCLE")
        if stamp < _stamp(state["last_at"]):
            raise EngineObservationError("OBSERVATION_TIME_REGRESSION")
        if action == "SL_UPDATE" and state["current_stop"] is not None:
            if event["new_sl"] < state["current_stop"] or "old_sl" in event and event["old_sl"] != state["current_stop"]:
                raise EngineObservationError("STOP_STATE_CONFLICT")
        sequence = state["last_sequence"] + 1
    else:
        if action != "OPEN":
            raise EngineObservationError("NATIVE_OPEN_REQUIRED")
        sequence = 1
    event["event_sequence"] = sequence
    event["event_id"] = hashlib.sha256(canonical(event).encode()).hexdigest()
    return event, digest, False


def append_native(conn, event, digest):
    """Must share the caller's domain-write transaction."""
    conn.execute("INSERT INTO engine_outbox(event_id,trade_id,event_sequence,observation_hash,payload_json) VALUES(?,?,?,?,?)",
                 (event["event_id"], event["trade_id"], event["event_sequence"], digest, canonical(event)))
    if event["action"] == "OPEN":
        identity = {key: event[key] for key in IDENTITY}
        conn.execute("INSERT INTO engine_native_identity VALUES(?,?,?,?,?,?,?)",
                     (event["trade_id"], canonical(identity), event["at"], event["at"], 1, 0, event.get("sl")))
    else:
        conn.execute("UPDATE engine_native_identity SET last_at=?,last_sequence=?,closed=?,current_stop=COALESCE(?,current_stop) WHERE trade_id=?",
                     (event["at"], event["event_sequence"], int(event["action"] == "CLOSE"), event.get("new_sl"), event["trade_id"]))


class EngineOutbox:
    """At-least-once, FIFO delivery; ACKED rows retained for audit/replay."""
    def __init__(self, database):
        self.database = database
        self._send_lock = threading.Lock()

    def pending(self):
        return [json.loads(r[0]) for r in self.database._conn().execute("SELECT payload_json FROM engine_outbox WHERE state='PENDING' ORDER BY id")]

    def quarantine_count(self):
        return self.database._conn().execute("SELECT COUNT(*) FROM engine_observation_quarantine").fetchone()[0]

    def deliver(self, transport, *, now=None, limit=100):
        now = time.time() if now is None else now
        limit = max(1, min(int(limit), 100))
        with self._send_lock:
            rows = self.database._conn().execute("SELECT * FROM engine_outbox WHERE state='PENDING' ORDER BY id LIMIT ?", (limit,)).fetchall()
            batch = []
            for row in rows:
                if row["next_attempt"] > now:
                    break  # Never send SL/CLOSE ahead of a delayed OPEN.
                batch.append(row)
            if not batch:
                return 0
            events = [json.loads(row["payload_json"]) for row in batch]
            ids = [row["event_id"] for row in batch]
            error = None
            try:
                ack = transport.send(events)
                received = ack.get("acknowledged_event_ids") if isinstance(ack, dict) else None
                if not isinstance(ack, dict) or ack.get("ok") is not True or ack.get("persisted") is not True or not isinstance(received, list) or len(received) != len(ids) or any(not isinstance(x, str) for x in received) or set(received) != set(ids):
                    raise TransportError("ACK_INVALID")
            except Exception as exc:
                error = str(exc) if isinstance(exc, TransportError) and str(exc) in {"ACK_INVALID", "HTTP_REJECTED", "REDIRECT_REFUSED", "TRANSPORT_FAILED", "RESPONSE_INVALID"} else "TRANSPORT_FAILED"
            with self.database._write_lock:
                conn = self.database._conn()
                with conn:
                    for row in batch:
                        if error:
                            delay = min(300, 2 ** min(row["attempts"] + 1, 8))
                            conn.execute("UPDATE engine_outbox SET attempts=attempts+1,next_attempt=?,last_error=? WHERE event_id=? AND state='PENDING'", (now + delay, error, row["event_id"]))
                        else:
                            conn.execute("UPDATE engine_outbox SET state='ACKED',acknowledged_at=?,last_error=NULL WHERE event_id=? AND state='PENDING'", (now, row["event_id"]))
            return 0 if error else len(batch)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise TransportError("REDIRECT_REFUSED")


class EngineTransport:
    def __init__(self, endpoint, token, *, opener=None, timeout=10, allowed_hosts=None):
        parsed = urllib.parse.urlsplit(endpoint)
        hosts = set(allowed_hosts) if allowed_hosts is not None else {DEFAULT_ENGINE_HOST}
        if parsed.scheme != "https" or parsed.hostname not in hosts or parsed.port not in (None, 443) or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path != "/api/engine/events":
            raise ValueError("ENGINE_INGEST_HTTPS_ENDPOINT_REQUIRED")
        if not isinstance(token, str) or not token or token != token.strip() or any(ord(c) < 32 for c in token):
            raise ValueError("CF_ENGINE_INGEST_TOKEN_REQUIRED")
        self.endpoint, self._token, self.timeout = endpoint, token, timeout
        self._opener = opener or urllib.request.build_opener(_NoRedirect()).open

    @classmethod
    def from_environment(cls):
        base = os.environ.get("CF_WORKER_BASE_URL", "https://" + DEFAULT_ENGINE_HOST)
        endpoint = os.environ.get("CF_ENGINE_INGEST_URL", base.rstrip("/") + "/api/engine/events")
        # Additional origins require an explicit, separately reviewed allowlist.
        hosts = {DEFAULT_ENGINE_HOST} | {host.strip() for host in os.environ.get("CF_ENGINE_INGEST_ALLOWED_HOSTS", "").split(",") if host.strip()}
        # Client deployment alias only. The Worker validates the same value
        # against its dedicated CF_ENGINE_INGEST_TOKEN, never generic AUTH_TOKEN.
        token = os.environ.get("CF_ENGINE_INGEST_TOKEN") or os.environ.get("CF_WORKER_AUTH_TOKEN")
        return cls(endpoint, token, allowed_hosts=hosts)

    def send(self, events):
        return self._post(self.endpoint, {"schema_version": 1, "events": events})

    def send_heartbeat(self, heartbeat):
        endpoint = self.endpoint.removesuffix("/events") + "/heartbeat"
        result = self._post(endpoint, heartbeat)
        if result.get("ok") is not True or result.get("persisted") is not True:
            raise TransportError("HEARTBEAT_NOT_ACKNOWLEDGED")
        return result

    def _post(self, endpoint, payload):
        request = urllib.request.Request(endpoint, data=canonical(payload).encode(), method="POST",
                                         headers={"Content-Type": "application/json", "Authorization": "Bearer " + self._token,
                                                  "User-Agent": "AlgobaniPaperEngine/1.0"})
        try:
            with self._opener(request, timeout=self.timeout) as response:
                if not 200 <= response.status < 300:
                    raise TransportError("HTTP_REJECTED")
                raw = response.read(2_000_001)
                if len(raw) > 2_000_000:
                    raise TransportError("RESPONSE_INVALID")
                result = json.loads(raw)
                if not isinstance(result, dict):
                    raise TransportError("RESPONSE_INVALID")
                return result
        except TransportError:
            raise
        except (ValueError, UnicodeError):
            raise TransportError("RESPONSE_INVALID") from None
        except Exception:
            # Never store/log server bodies, credentials, request headers or URLs.
            raise TransportError("TRANSPORT_FAILED") from None
