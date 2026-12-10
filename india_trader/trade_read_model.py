"""Stateless paper-execution reporting. Never edits or qualifies source records."""
import datetime as dt
import hashlib
import json
import math

from india_trader.core import IST
from deploy.journal_identity import normalize, phase, reduce_events


def number(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None


def _time(value):
    try:
        result = dt.datetime.fromisoformat(value)
        return result if result.tzinfo is not None else None
    except (ValueError, TypeError):
        return None


def _short(value):
    time = _time(value)
    return time.astimezone(IST).strftime("%H:%M") if time else ""


def _one(rows, field):
    values = [row[field] for row in rows if row.get(field) is not None]
    return values[0] if values and all(value == values[0] for value in values) else None


def link_receipts(rows, receipts):
    """Attach only a unique exact recorded execution match, never a price/time guess."""
    def key(row):
        fee = row.get("fees")
        return tuple(row.get(field) for field in
                     ("action", "timestamp", "strategy", "underlying", "symbol", "quantity",
                      "buy_price", "sell_price", "gross_pnl", "net_pnl", "reason")) + (
                          fee.get("total") if isinstance(fee, dict) else fee,)
    index, claims, owners, invalid_identities = {}, {}, {}, set()
    for receipt in receipts:
        receipt = dict(receipt)
        if receipt.get("type") in ("OPEN", "CLOSE"):
            receipt.update(event="SUITE_AUDIT", action=receipt["type"])
            if receipt.get("exit_reason") is not None:
                receipt.setdefault("exit_type", receipt["exit_reason"])
        if phase(receipt) not in ("OPEN", "CLOSE") or not receipt.get("trade_id"):
            continue
        try:
            normalized = normalize(receipt)
            fingerprint = key(normalized)
            identity = normalized["trade_id"]
            phase_key = (identity, phase(normalized))
            if phase_key in claims and claims[phase_key] != fingerprint:
                invalid_identities.add(identity)
            claims[phase_key] = fingerprint
            ownership = owners.setdefault(identity, {})
            for field in ("session_id", "engine_instance_id", "strategy", "underlying", "symbol", "side"):
                value = normalized.get(field)
                if value is not None:
                    if field in ownership and ownership[field] != value:
                        invalid_identities.add(identity)
                    ownership[field] = value
            index.setdefault(fingerprint, {}).setdefault(identity, []).append(normalized)
        except (ValueError, TypeError):
            continue
    # A receipt is not proof that two otherwise unidentified source executions
    # are one trade. Require a unique compatible source row for identity repair.
    source_matches = {}
    for source in rows:
        try:
            fingerprint = key(normalize({**source, "event": "SUITE_AUDIT"}))
            hash(fingerprint)
        except (ValueError, TypeError):
            continue
        for identity, candidates in index.get(fingerprint, {}).items():
            if any(candidate.get("session_id") not in (None, source.get("session_id")) for candidate in candidates):
                continue
            if source.get("side") is not None and any(candidate.get("side") not in (None, source["side"]) for candidate in candidates):
                continue
            source_matches[(fingerprint, identity)] = source_matches.get((fingerprint, identity), 0) + 1
    result = []
    for row in rows:
        output = dict(row)
        try:
            extra = json.loads(row.get("extra") or "{}")
            if not isinstance(extra, dict):
                raise ValueError()
            normalized = normalize({**row, "event": "SUITE_AUDIT"})
            matches = index.get(key(normalized), {})
            if len(matches) == 1:
                identity, candidates = next(iter(matches.items()))
                if not extra.get("trade_id") and source_matches.get((key(normalized), identity), 0) > 1:
                    result.append(output)
                    continue
                try:
                    if identity in invalid_identities:
                        raise ValueError()
                    # This links identity only; do not choose a receipt's rounded
                    # stop/target over the database's recorded execution fields.
                    for field in ("session_id", "engine_instance_id", "strategy", "underlying", "symbol"):
                        present = [candidate[field] for candidate in candidates if candidate.get(field) is not None]
                        if present and any(value != present[0] for value in present):
                            raise ValueError()
                    if any(candidate.get("session_id") not in (None, row.get("session_id")) for candidate in candidates):
                        raise ValueError()
                    if row.get("side") is not None and any(candidate.get("side") is not None and candidate["side"] != row["side"] for candidate in candidates):
                        raise ValueError()
                except ValueError:
                    extra["_conflict"] = True
                    output["extra"] = json.dumps(extra)
                    result.append(output)
                    continue
                if extra.get("trade_id") not in (None, identity):
                    extra["_conflict"] = True
                else:
                    extra["trade_id"] = identity
                    extra["identity_source"] = "EXACT_JOURNAL_RECEIPT"
                    extra["receipt_digest"] = hashlib.sha256("\n".join(sorted(json.dumps(candidate, sort_keys=True) for candidate in candidates)).encode()).hexdigest()
                    owners = [candidate["engine_instance_id"] for candidate in candidates if candidate.get("engine_instance_id")]
                    if owners:
                        if extra.get("engine_instance_id") not in (None, owners[0]):
                            extra["_conflict"] = True
                        else:
                            extra["engine_instance_id"] = owners[0]
            output["extra"] = json.dumps(extra)
        except (ValueError, TypeError):
            # Preserve malformed/contradictory input for the projection's conflict path.
            pass
        result.append(output)
    return result


def project(events, sessions, scope, revision):
    """One record per explicit trade ID; unidentified source events stay separate."""
    groups, reasons = {}, set()
    invalid = 0
    for index, original in enumerate(events):
        if phase(original) not in ("OPEN", "CLOSE", "SL_UPDATE"):
            continue
        try:
            row = normalize(original)
        except ValueError:
            row = dict(original)
            row["_conflict"] = True
            invalid += 1
        identity = row.get("trade_id")
        if not isinstance(identity, str) or not identity.strip():
            identity = None
        row["trade_id"] = identity
        row.setdefault("_source_id", f"event:{index}")
        key = ("trade", identity) if identity else ("unidentified", row["_source_id"])
        groups.setdefault(key, []).append(row)
    records, replay_count = [], 0
    for rows in groups.values():
        identity = rows[0].get("trade_id")
        conflict = any(row.get("_conflict") for row in rows)
        try:
            reduced = reduce_events(rows) if not conflict else rows
        except ValueError:
            reduced, conflict = rows, True
        # Exact same-ID stop delivery can be replayed through multiple stores.
        # Retain every source ID while rendering the financial lifecycle once.
        stop_seen, unique_events = set(), []
        for item in reduced:
            if identity and phase(item) == "SL_UPDATE":
                signature = json.dumps({key:item.get(key) for key in (
                    "trade_id", "timestamp", "old_sl", "new_sl", "strategy", "symbol",
                    "underlying", "session_id", "engine_instance_id", "event_sequence")}, sort_keys=True)
                if signature in stop_seen:
                    continue
                stop_seen.add(signature)
            unique_events.append(item)
        reduced = unique_events
        replay_count += len(rows) - len(reduced)
        opens = [row for row in reduced if phase(row) == "OPEN"]
        closes = [row for row in reduced if phase(row) == "CLOSE"]
        if identity:
            for field in ("side", "buy_price", "signal_id"):
                values = [row[field] for row in opens + closes if row.get(field) is not None]
                if values and any(value != values[0] for value in values):
                    conflict = True
        local_reasons = []
        if conflict:
            local_reasons.append("CONFLICTING_EXECUTION_RECORDS")
        if identity is None:
            local_reasons.append("MISSING_TRADE_IDENTITY")
        if (closes or any(phase(row) == "SL_UPDATE" for row in reduced)) and not opens:
            local_reasons.append("MISSING_ENTRY_PROVENANCE")
        opening = opens[0] if len(opens) == 1 else {}
        closing = closes[0] if len(closes) == 1 and not conflict else {}
        entry_at = opening.get("timestamp") or closing.get("buy_time")
        exit_at = closing.get("timestamp")
        if opening and closing:
            start, end = _time(entry_at), _time(exit_at)
            if start is None or end is None or end < start:
                local_reasons.append("EXECUTION_TIME_UNCONFIRMED")
            if opening.get("quantity") != closing.get("quantity"):
                local_reasons.append("EXIT_QUANTITY_REQUIRES_RECONCILIATION")
        stop = number(opening.get("sl"))
        for adjustment in reduced:
            if phase(adjustment) == "SL_UPDATE":
                when, start, end = _time(adjustment.get("timestamp")), _time(entry_at), _time(exit_at)
                if when is None or start is None:
                    local_reasons.append("STOP_UPDATE_TIME_UNCONFIRMED")
                elif when < start or (end is not None and when > end):
                    local_reasons.append("STOP_UPDATE_OUTSIDE_EXECUTION")
                new_stop = number(adjustment.get("new_sl"))
                if new_stop is None or (stop is not None and new_stop < stop):
                    local_reasons.append("STOP_UPDATE_REQUIRES_RECONCILIATION")
                elif when is not None and start is not None and when >= start and (end is None or when <= end):
                    stop = new_stop
        status = "CLOSED" if closing else "OPEN" if opening else "RECOVERY_REQUIRED"
        if local_reasons:
            status = "RECOVERY_REQUIRED"
        net = number(closing.get("net_pnl"))
        # A missing-ID CLOSE retains its recorded loss; it is never a fabricated zero.
        if not closing and not conflict and len(closes) == 1:
            net = number(closes[0].get("net_pnl"))
        gross = number(closing.get("gross_pnl"))
        fee = closing.get("fees")
        charges = number(closing.get("options_charges", fee.get("total") if isinstance(fee, dict) else fee))
        has_close = bool(closes)
        timeline = [{"action": phase(row), "at": row.get("timestamp"),
                     "source_record_id": row.get("_source_id"),
                     **({"old_sl": number(row.get("old_sl")),
                         "new_sl": number(row.get("new_sl"))} if phase(row) == "SL_UPDATE" else {})}
                    for row in reduced]
        record = {
            "trade_id": identity, "source_record_ids": [row["_source_id"] for row in rows],
            "identity_source": _one(rows, "identity_source"),
            "session_id": _one(rows, "session_id"), "engine_instance_id": _one(rows, "engine_instance_id"),
            "strategy": _one(rows, "strategy"), "market": _one(rows, "underlying"),
            "symbol": _one(rows, "symbol"), "status": status,
            "identity_status": "CONFLICT" if conflict else "IDENTIFIED" if identity else "MISSING",
            "entry_price": number(opening.get("buy_price", closing.get("buy_price"))),
            "exit_price": number(closing.get("sell_price")),
            "quantity": opening.get("quantity", closing.get("quantity")),
            "entry_at": entry_at, "exit_at": exit_at,
            "current_stop_loss": stop, "target": number(opening.get("tp")),
            "exit_reason": closing.get("reason"), "gross_pnl": gross, "charges": charges,
            "net_pnl": net, "realized_pnl_eligible": status == "CLOSED" and net is not None,
            "event_timeline": timeline,
            "stop_updates": [item for item in timeline if item["action"] == "SL_UPDATE"],
            "recorded_close": has_close, "reconciliation_reasons": sorted(set(local_reasons)),
        }
        records.append(record)
        reasons.update(local_reasons)
    if invalid:
        reasons.add("INVALID_SOURCE_RECORDS")
    if scope.get("kind") == "DAY" and len(sessions) > 1:
        reasons.add("MULTIPLE_RECORDED_SESSIONS")
    source_exists = bool(sessions)
    closed = [record for record in records if record["recorded_close"]]
    known = [record["net_pnl"] for record in closed if record["net_pnl"] is not None]
    recorded_net = round(sum(known), 2) if known or (not closed and source_exists) else None
    complete_net = source_exists and len(known) == len(closed)
    if not complete_net and closed:
        reasons.add("UNKNOWN_CLOSED_PNL")
    reconciliation = "CONFLICT" if any(r["identity_status"] == "CONFLICT" for r in records) else "REQUIRED" if reasons else "RECORDED"
    status = "NO_SESSION" if not source_exists else "RUNNING" if any(s.get("status") == "RUNNING" for s in sessions) else "COMPLETE"
    if reconciliation != "RECORDED" or (status == "COMPLETE" and any(r["status"] != "CLOSED" for r in records)):
        status = "RECOVERY_REQUIRED" if source_exists else "NO_SESSION"
    if any(s.get("status") == "RECOVERY_REQUIRED" for s in sessions):
        status = "RECOVERY_REQUIRED"
    by_strategy = {}
    for record in closed:
        by_strategy.setdefault(record["strategy"] or "Unknown", []).append(record["net_pnl"])
    strategies = []
    for name, values in sorted(by_strategy.items()):
        present = [v for v in values if v is not None]
        strategies.append({"name": name, "trades": len(values),
                           "pnl": round(sum(present), 2) if len(present) == len(values) else None,
                           "win": f"{round(100 * sum(v > 0 for v in present) / len(present))}%" if present and len(present) == len(values) else "—"})
    costs_known = all(record["gross_pnl"] is not None and record["charges"] is not None
                      and record["net_pnl"] is not None and record["charges"] >= 0
                      and abs(record["gross_pnl"] - record["charges"] - record["net_pnl"]) <= 0.011
                      for record in closed)
    if closed and not costs_known:
        reasons.add("COST_COMPONENTS_UNCONFIRMED")
        if reconciliation == "RECORDED":
            reconciliation = "REQUIRED"
            if status == "COMPLETE":
                status = "RECOVERY_REQUIRED"
    output = {
        "session_date": scope.get("date"), "status": status, "source": "RECORDED_PAPER_DATA",
        "report_schema_version": 2, "report_revision": revision, "report_scope": scope,
        "summary_basis": "RECORDED_PAPER_EXECUTIONS_NOT_RECONCILED_PORTFOLIO",
        "reconciliation": {"status": reconciliation, "reasons": sorted(reasons),
                           "duplicate_replays": replay_count, "source_records": len(events),
                           "known_pnl_records": len(known), "unknown_pnl_records": len(closed)-len(known)},
        "trade_records": records,
        "day": {"net_pnl": recorded_net if complete_net else None,
                "gross_pnl": round(sum(r["gross_pnl"] for r in closed), 2) if costs_known and source_exists else None,
                "options_charges": round(sum(r["charges"] for r in closed), 2) if costs_known and source_exists else None,
                "recorded_net_pnl": recorded_net, "trades": len(closed),
                "win_rate": f"{round(100 * sum(v > 0 for v in known) / len(known))}%" if known and complete_net else "—"},
        "strategies": strategies,
        "open_positions": [{"trade_id": r["trade_id"], "strategy": r["strategy"], "symbol": r["symbol"],
                            "entry": r["entry_price"], "sl": r["current_stop_loss"], "tp": r["target"],
                            "qty": r["quantity"], "time": _short(r["entry_at"]), "status": r["status"]}
                           for r in records if r["status"] == "OPEN"],
        "history": [[_short(r["exit_at"]), r["strategy"], r["symbol"], r["entry_price"], r["exit_price"],
                     r["exit_reason"], r["net_pnl"], _short(r["entry_at"]), r["quantity"], r["status"]]
                    for r in closed],
    }
    output["report_digest"] = hashlib.sha256(json.dumps(output, sort_keys=True, default=str).encode()).hexdigest()
    output["generated_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    return output
