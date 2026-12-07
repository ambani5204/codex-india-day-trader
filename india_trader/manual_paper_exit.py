"""Isolated PAPER-only exit adapter; not connected to a live or scheduled runner."""
from __future__ import annotations
import hashlib
import json
from datetime import datetime
from .core import IST, parse_time
from .paper_sim import PaperEngine, Quote

def position_id(session, instrument_key, engine):
    if not isinstance(engine, PaperEngine) or not engine.position or not session or not instrument_key:
        return None
    p=engine.position
    fields=[session,instrument_key,engine.symbol,p["buy_time"],p["quantity"],p["buy_price"]]
    return hashlib.sha256(json.dumps(fields,separators=(",",":"),ensure_ascii=True).encode()).hexdigest()

def request_manual_exit(*, command, session, contract, engine, settings, reader, now, max_age_seconds=20):
    """Signal a simulated sell only for the matching currently open one-lot position.
    Subsequent fresh ticks use the existing engine latency, depth and fee checks.
    Caller must journal returned events durably; this adapter cannot acknowledge execution.
    """
    if not (settings.get("paper") is True and settings.get("allow_derivatives") is True
            and settings.get("allow_live_orders") is False):
        return {"status":"REJECTED","reason":"PAPER_MODE_REQUIRED","executed":False}
    if not isinstance(engine,PaperEngine) or not engine.position:
        return {"status":"REJECTED","reason":"NO_OPEN_POSITION","executed":False}
    if not isinstance(now,datetime) or now.tzinfo is None or not 0<max_age_seconds<=20:
        return {"status":"REJECTED","reason":"INVALID_CLOCK","executed":False}
    key=contract.get("instrument_key")
    expected=position_id(session,key,engine)
    payload=command.get("payload",{})
    if command.get("kind")!="EXIT_POSITION" or not isinstance(payload,dict) or set(payload)!={"position_id"} or not expected or payload["position_id"]!=expected:
        return {"status":"REJECTED","reason":"POSITION_MISMATCH","executed":False}
    lot=contract.get("lot_size")
    if type(lot) is not int or lot<=0 or engine.quantity!=lot or engine.position["quantity"]!=lot or contract.get("symbol")!=engine.symbol:
        return {"status":"REJECTED","reason":"ONE_LOT_CONTRACT_REQUIRED","executed":False}
    entry=parse_time(engine.position["buy_time"])
    if entry.astimezone(IST).date()!=now.astimezone(IST).date():
        return {"status":"REJECTED","reason":"HISTORICAL_RECOVERY_REQUIRED","executed":False}
    if engine.pending:
        return {"status":"PENDING_EXISTING_EXIT","executed":False}
    try:
        quote=reader.full_quote(key)
        if not isinstance(quote,Quote) or quote.timestamp<entry or quote.timestamp.astimezone(IST).date()!=now.astimezone(IST).date():
            return {"status":"REJECTED","reason":"QUOTE_NOT_VERIFIED","executed":False}
        if not -3<=(now-quote.timestamp).total_seconds()<=max_age_seconds:
            return {"status":"REJECTED","reason":"STALE_OR_FUTURE_QUOTE","executed":False}
        if now.astimezone(IST).time()>=engine.flat_by:
            return {"status":"MANDATORY_EXIT_PATH_REQUIRED","executed":False}
        event=engine.process(quote,now=now,max_age_seconds=max_age_seconds,force_exit_reason="MANUAL_EXIT")
    except (ValueError,KeyError,TypeError,RuntimeError,OSError):
        return {"status":"REJECTED","reason":"QUOTE_NOT_VERIFIED","executed":False}
    if not event or event.get("event")!="EXIT_SIGNAL":
        return {"status":"REJECTED","reason":"EXIT_NOT_SIGNALLED","executed":False}
    return {"status":"EXIT_SIGNALLED_NOT_EXECUTED","executed":False,"event":event}
