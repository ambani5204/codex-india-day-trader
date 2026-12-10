"""Strict replay identity checks. No prices, IDs or missing fills are invented."""
import datetime as dt
import math


def _time(value):
    try:
        return dt.datetime.fromisoformat(value)
    except (ValueError, TypeError):
        return value


def _fee(value):
    return value.get("total") if isinstance(value, dict) else value


def _number(value):
    try:
        if isinstance(value, bool):
            raise ValueError()
        result = float(value)
        if not math.isfinite(result):
            raise ValueError()
        return result
    except (TypeError, ValueError):
        raise ValueError("EVENT_PNL_INVALID: reconciliation required") from None


def normalize(event):
    row = dict(event)
    groups = {
        "timestamp": ("ts",), "buy_price": ("entry_premium",),
        "net_pnl": ("net_pnl_inr", "Total", "total"),
        "sell_price": ("exit_premium",), "quantity": ("qty",),
        "reason": ("exit_type",), "buy_time": ("entry_time", "open_time"),
        "sl": ("stop", "stop_price"), "tp": ("target", "target_price"),
        "underlying": ("market",),
    }
    if phase(row) in ("OPEN", "CLOSE"):
        groups["buy_price"] = ("entry_premium", "entry_price", "price", "avg_price")
        groups["sell_price"] = ("exit_premium", "exit_price")
    for target, aliases in groups.items():
        keys = (target,) + aliases
        present = [(key, row[key]) for key in keys if row.get(key) is not None]
        if not present:
            continue
        value = present[0][1]
        compare = _time if target in ("timestamp", "buy_time") else (_number if target == "net_pnl" else lambda v: v)
        if any(compare(other) != compare(value) for _, other in present[1:]):
            raise ValueError("EVENT_ALIAS_CONFLICT: reconciliation required")
        if target == "net_pnl":
            value = _number(value)
        for key in keys:
            row[key] = value
    fees = [_fee(row[k]) for k in ("fees", "options_charges") if row.get(k) is not None]
    fees = [value for value in fees if value is not None]
    if len(fees) == 2 and fees[0] != fees[1]:
        raise ValueError("EVENT_CHARGES_CONFLICT: reconciliation required")
    if fees:
        row.setdefault("options_charges", fees[0])
        row.setdefault("fees", fees[0])
    return row


def phase(row):
    if row.get("event") == "SUITE_AUDIT":
        return row.get("action")
    if row.get("event") in ("PAPER_TRADE_CLOSED", "OPTION_PAPER_CLOSED"):
        return "CLOSE"
    if row.get("event") in ("PAPER_BUY_FILLED", "OPTION_PAPER_OPENED"):
        return "OPEN"
    return None


def _signature(row):
    keys = ("strategy", "symbol", "underlying", "mode", "session", "session_id", "engine_instance_id",
            "side", "buy_price", "sell_price", "quantity", "reason", "sl", "tp",
            "net_pnl", "gross_pnl", "event_sequence")
    return ([row.get(k) for k in keys] + [_time(row.get("timestamp")), _time(row.get("buy_time")),
            _fee(row.get("fees")), row.get("options_charges")])


def reduce_events(events):
    result, seen, identities = [], {}, {}
    immutable = ("strategy", "symbol", "underlying", "mode", "session", "session_id", "engine_instance_id")
    for event in events:
        row = normalize(event)
        kind, identity = phase(row), row.get("trade_id")
        if identity and kind in ("OPEN", "CLOSE", "SL_UPDATE"):
            known = identities.setdefault(identity, {})
            for field in immutable:
                value = row.get(field)
                if value is not None:
                    if field in known and known[field] != value:
                        raise ValueError("TRADE_IDENTITY_CONFLICT: reconciliation required")
                    known[field] = value
        if identity and kind in ("OPEN", "CLOSE"):
            key = (identity, kind)
            signature = _signature(row)
            if key in seen:
                if seen[key] != signature:
                    raise ValueError("TRADE_ID_CONFLICT: reconciliation required")
                continue
            seen[key] = signature
        result.append(row)
    # All timestamped state-dependent events must move together: sorting fills
    # alone can move a close past the signal that identified its strategy.
    slots, dated = [], []
    precedence = {"OPEN": 2, "SL_UPDATE": 3, "CLOSE": 4}
    for i, row in enumerate(result):
        timestamp = _time(row.get("timestamp"))
        if not isinstance(timestamp, dt.datetime) or timestamp.tzinfo is None:
            continue  # preserve unknown/naive legacy time; never assume a timezone
        rank = precedence.get(phase(row), 1)
        if row.get("event") == "SESSION_START":
            rank = 0
        elif row.get("event") == "SESSION_SUMMARY":
            rank = 5
        slots.append(i)
        dated.append((timestamp, rank, str(row.get("trade_id") or ""), i, row))
    for slot, item in zip(slots, sorted(dated, key=lambda x: x[:4])):
        result[slot] = item[-1]
    return result
