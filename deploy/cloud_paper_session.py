"""Cloud CE/PE paper session with public-safe aggregate diagnostics only.

Raw quotes/journals stay on the ephemeral runner and are NEVER uploaded.
GitHub Actions artifacts in a public repository must be treated as public.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import os
from pathlib import Path
import subprocess
import sys

from india_trader.core import IST

ROOT = Path(__file__).resolve().parents[1]
JOURNALS = ROOT / "trader" / "paper_upstox"
REPORT = ROOT / "trader" / "cloud_paper_summary.json"


def summarize(day: str, market: str, worker_exit: int, startup: str) -> dict:
    """Whitelist aggregate fields; never expose quotes, strikes or API responses."""
    counts = collections.Counter()
    by_strategy = collections.Counter()
    exit_reasons = collections.Counter()
    closed = 0
    unresolved = 0
    sessions = 0
    for path in sorted(JOURNALS.glob(f"{day}_{market}_*.jsonl")):
        sessions += 1
        events = []
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                try:
                    event = json.loads(line)
                except (ValueError, TypeError):
                    continue
                if isinstance(event, dict):
                    events.append(event)
        if not any(e.get("event") == "SESSION_SUMMARY" for e in events):
            unresolved += 1
        else:
            terminal = events[-1]
            try:
                stamp = dt.datetime.fromisoformat(terminal["timestamp"])
                # Each session certifies against its OWN planned end (two-job
                # split: morning ends ~12:20, afternoon ~15:20). Legacy journals
                # without session_end_ist default to the full-day 15:30 close.
                required = dt.time(15, 30)
                raw_end = terminal.get("session_end_ist")
                if isinstance(raw_end, str) and len(raw_end) == 5 and raw_end[2] == ":":
                    required = dt.time(int(raw_end[:2]), int(raw_end[3:]))
                valid = (terminal.get("event") == "SESSION_SUMMARY"
                         and stamp.tzinfo is not None
                         and stamp.astimezone(IST).date().isoformat() == day
                         and stamp.astimezone(IST).time() >= required)
            except (KeyError, TypeError, ValueError):
                valid = False
            if not valid:
                unresolved += 1
        for e in events:
            kind = e.get("event")
            if kind in ("INDEX_SIGNAL", "SIGNAL_REJECTED", "STRUCTURE_REJECTED",
                        "MARKET_DATA_ERROR", "UNRESOLVED_POSITION",
                        "PAPER_TRADE_CLOSED", "ENTRY_REJECTED", "ENTRY_BLOCKED"):
                counts[kind] += 1
            if kind == "INDEX_SIGNAL":
                strategy = str(e.get("strategy", "UNKNOWN"))
                if strategy in ("OPENING_RANGE_BREAKOUT", "OPENING_RANGE_FAKEOUT",
                                "OPENING_RANGE_TRAP", "EMA_8_21_CROSS",
                                "MEAN_REVERSION"):
                    by_strategy[strategy] += 1
            if kind == "UNRESOLVED_POSITION":
                unresolved += 1
            if kind == "PAPER_TRADE_CLOSED":
                closed += 1
                reason = str(e.get("reason") or "")
                if reason in ("STOP", "STOP_LOSS", "TARGET", "TARGET_HIT",
                              "INDEX_STOP", "TIME_EXIT", "FLAT_BY",
                              "EOD", "TRAILING_STOP"):
                    exit_reasons[reason] += 1
                else:
                    exit_reasons["OTHER"] += 1
    return {
        "date_ist": day, "market": market,
        "mode": "READ_ONLY_SIMULATED_OPTIONS_NOT_EXCHANGE_FILLS",
        "status": "FAILED_OR_INCOMPLETE" if worker_exit or unresolved else (
            "NO_SESSION" if not sessions else "COMPLETE"),
        "startup": startup, "worker_exit_code": worker_exit,
        "sessions": sessions, "closed_trades": closed,
        "event_counts": dict(sorted(counts.items())),
        "signal_counts_by_strategy": dict(sorted(by_strategy.items())),
        "exit_reason_counts": dict(sorted(exit_reasons.items())),
        "unresolved_events_or_sessions": unresolved,
        "data_warning": "Public aggregate only. No raw quotes or individual trades stored. "
                        "API errors and missed sessions require private log review.",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--market", choices=["AUTO", "BOTH", "NIFTY", "SENSEX"], default="AUTO")
    args = parser.parse_args()
    now = dt.datetime.now(IST)
    market = "BOTH" if args.market == "AUTO" else args.market
    day = now.date().isoformat()
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    config_path = ROOT / "trader" / "config.json"
    config = json.loads((ROOT / "trader" / "config.example.json").read_text())
    config.update(paper=True, allow_derivatives=True, allow_live_orders=False)
    config_path.write_text(json.dumps(config), encoding="utf-8")
    os.chmod(config_path, 0o600)
    markets = ("NIFTY", "SENSEX") if market == "BOTH" else (market,)
    startup = "READY"
    code = 1
    failure_detail = None
    statuses = {}
    if not market or now.weekday() >= 5:
        startup = "NON_TRADING_WEEKDAY"
    elif not (dt.time(9, 0) <= now.time() < dt.time(15, 25)):
        startup = "START_OUTSIDE_ALLOWED_WINDOW"
    elif not os.environ.get("UPSTOX_ACCESS_TOKEN"):
        startup = "MISSING_UPSTOX_TOKEN"
    else:
        try:
            sync = subprocess.run([sys.executable, "tools/india.py", "upstox-sync"],
                                  cwd=ROOT, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, timeout=100)
            if sync.returncode:
                startup = "INSTRUMENT_SYNC_FAILED"
                failure_detail = "Instrument sync returned exit code " + str(sync.returncode)
            else:
                # Wait until 09:14 IST so workers don't need their own pre-open sleep.
                # The workflow dispatches as early as 09:07; instrument sync takes ~10-30s.
                import time as _time
                _now = dt.datetime.now(IST)
                _target = dt.datetime.combine(_now.date(), dt.time(9, 14), tzinfo=IST)
                if _now < _target:
                    _wait = (_target - _now).total_seconds()
                    if _wait <= 600:  # at most 10 min
                        print(f"Waiting {int(_wait)}s for 09:14 IST before launching workers", flush=True)
                        _time.sleep(_wait)
                try:
                    workers = {}
                    worker_logs = {}
                    for selected in markets:
                        env = dict(os.environ, PAPER_MARKET_PARTITIONS=str(len(markets)))
                        worker_logs[selected] = open(ROOT / "trader" / ("worker_" + selected + ".log"), "w", encoding="utf-8")
                        workers[selected] = subprocess.Popen(
                            [sys.executable, "tools/india.py", "paper-advanced",
                             "--market", selected, "--poll-seconds", "30",
                             "--cooldown-minutes", "15"],
                            cwd=ROOT, env=env, stdout=worker_logs[selected],
                            stderr=subprocess.STDOUT)
                    # Workers stop trading at 15:30; allow two minutes to write SESSION_SUMMARY.
                    deadline = dt.datetime.combine(now.date(), dt.time(15, 32), tzinfo=IST)
                    for selected, worker in workers.items():
                        remaining = max(1, int((deadline - dt.datetime.now(IST)).total_seconds()))
                        try:
                            statuses[selected] = worker.wait(timeout=remaining)
                        except subprocess.TimeoutExpired:
                            worker.terminate()
                            try:
                                worker.wait(timeout=10)
                            except subprocess.TimeoutExpired:
                                worker.kill()
                                worker.wait()
                            statuses[selected] = 124
                    for log in worker_logs.values():
                        log.close()
                    code = 0 if all(status == 0 for status in statuses.values()) else 1
                    for selected, exit_code in statuses.items():
                        log_path = ROOT / "trader" / ("worker_" + selected + ".log")
                        if exit_code:
                            import re
                            tail = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-40:]
                            safe = []
                            for line in tail:
                                line = re.sub(r"(?i)(token|authorization|api[_-]?key|secret|password)\\s*[:=]\\s*[^\\s,]+", r"\\1=[REDACTED]", line)
                                safe.append(line[:350])
                            print("WORKER_DIAGNOSTIC " + selected + " exit=" + str(exit_code) +
                                  " log_tail=" + json.dumps(safe), flush=True)
                        (ROOT / "trader" / ("worker_status_" + selected + ".json")).write_text(
                            json.dumps({"market": selected, "exit_code": exit_code,
                                        "failure_reason": "WORKER_EXIT_" + str(exit_code) if exit_code else None,
                                        "run_id": os.environ.get("GITHUB_RUN_ID", "")}), encoding="utf-8")
                    if code:
                        failure_detail = "Market worker exit codes: " + json.dumps(statuses)
                except OSError:
                    for worker in workers.values():
                        if worker.poll() is None:
                            worker.terminate()
                    raise
        except subprocess.TimeoutExpired:
            startup = "INSTRUMENT_SYNC_TIMEOUT"
            failure_detail = "Instrument sync exceeded 100 seconds"
        except OSError as exc:
            startup = "PROCESS_START_FAILED"
            failure_detail = type(exc).__name__ + ": " + str(exc)[:150]
    market_results = {selected: summarize(day, selected, statuses.get(selected, 1), startup) for selected in markets}
    result = summarize(day, market or "NONE", code, startup) if len(markets) == 1 else {
        "date_ist": day, "market": "BOTH",
        "status": "COMPLETE" if all(r["status"] == "COMPLETE" for r in market_results.values()) else "FAILED_OR_INCOMPLETE",
        "startup": startup, "worker_exit_code": code,
        "sessions": sum(r["sessions"] for r in market_results.values()),
        "closed_trades": sum(r["closed_trades"] for r in market_results.values()),
        "markets": market_results,
    }
    result["failure_detail"] = failure_detail or (startup if startup != "READY" else None)
    REPORT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "COMPLETE" else 1


if __name__ == "__main__":
    raise SystemExit(main())
