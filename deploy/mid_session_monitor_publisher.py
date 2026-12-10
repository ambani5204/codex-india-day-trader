"""Periodically rebuild and push data.json to the monitor-data branch mid-session.

Runs as a background sidecar alongside the paper session. Every INTERVAL seconds
it re-runs the monitor feed builder (deploy.monitor_feed) and pushes the updated
data.json to the `monitor-data` branch on GitHub, so the monitor app sees live
updates during market hours instead of waiting for the post-session publish.

Requires: GITHUB_TOKEN with contents:write for this repository, and the
journals to be accumulating in trader/paper_upstox/ on the runner.

PAPER ONLY — reports what the journals contain, never invents trades or prices.
"""
from __future__ import annotations

import datetime as dt
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from india_trader.core import IST

STOP = False
INTERVAL = 300  # 5 minutes

CF_KV_NAMESPACE = "8fa3d9bebdaa4d83b05ed53f6862d2be"


def _push_to_cloudflare_kv(feed_dir: Path):
    """Best-effort push of feed files to Cloudflare KV."""
    cf_token = os.environ.get("CLOUDFLARE_API_TOKEN")
    cf_account = os.environ.get("CLOUDFLARE_ACCOUNT_ID")
    if not cf_token or not cf_account:
        return  # Cloudflare not configured — skip silently
    import urllib.request
    import urllib.error
    for f in feed_dir.iterdir():
        if not f.is_file():
            continue
        try:
            url = (f"https://api.cloudflare.com/client/v4/accounts/{cf_account}"
                   f"/storage/kv/namespaces/{CF_KV_NAMESPACE}/values/{f.name}")
            req = urllib.request.Request(
                url, data=f.read_bytes(), method="PUT",
                headers={
                    "Authorization": f"Bearer {cf_token}",
                    "Content-Type": "application/octet-stream",
                },
            )
            urllib.request.urlopen(req, timeout=10)
        except Exception as exc:
            print(f"[mid-session-publisher] CF KV put {f.name} failed: {exc}",
                  flush=True)


def _fetch_existing_history_from_kv() -> Optional[Path]:
    """Download current daily_history.json from Cloudflare KV (the single
    source of truth for all historical day records).  Falls back to the
    CF Worker HTTP endpoint so it works even without API credentials.
    Returns a temp-file path, or None on failure."""
    import urllib.request
    import urllib.error

    # 1) Try CF KV API (needs CLOUDFLARE_API_TOKEN + CLOUDFLARE_ACCOUNT_ID)
    cf_token = os.environ.get("CLOUDFLARE_API_TOKEN")
    cf_account = os.environ.get("CLOUDFLARE_ACCOUNT_ID")
    if cf_token and cf_account:
        try:
            url = (f"https://api.cloudflare.com/client/v4/accounts/{cf_account}"
                   f"/storage/kv/namespaces/{CF_KV_NAMESPACE}/values/daily_history.json")
            req = urllib.request.Request(url, headers={
                "Authorization": f"Bearer {cf_token}",
                "User-Agent": "algobani-publisher",
            })
            resp = urllib.request.urlopen(req, timeout=15)
            data = resp.read()
            if len(data) > 10:
                tmp = Path(tempfile.mktemp(suffix=".json", prefix="kv-hist-"))
                tmp.write_bytes(data)
                return tmp
        except Exception as exc:
            print(f"[mid-session-publisher] KV API history fetch: {exc}",
                  flush=True)

    # 2) Fall back to the Worker HTTP endpoint (no auth needed)
    try:
        url = "https://algobani-monitor-api.ambani5204.workers.dev/feed/daily_history.json"
        req = urllib.request.Request(url, headers={
            "User-Agent": "algobani-publisher",
        })
        resp = urllib.request.urlopen(req, timeout=15)
        data = resp.read()
        if len(data) > 10:
            tmp = Path(tempfile.mktemp(suffix=".json", prefix="worker-hist-"))
            tmp.write_bytes(data)
            return tmp
    except Exception as exc:
        print(f"[mid-session-publisher] Worker history fetch: {exc}",
              flush=True)
    return None


def _merge_archive_into_existing(existing_path: Optional[Path],
                                  repo: str, token: str):
    """Merge archived_history.json days into existing daily_history.json so
    old days appear in the calendar even when their journal files are gone.
    Modifies the file at existing_path in-place."""
    import urllib.request
    import urllib.error
    if existing_path is None:
        return
    try:
        url = (f"https://raw.githubusercontent.com/{repo}/"
               f"monitor-data/archived_history.json")
        req = urllib.request.Request(url, headers={
            "Authorization": f"token {token}",
            "User-Agent": "algobani-publisher",
        })
        resp = urllib.request.urlopen(req, timeout=15)
        archive = json.loads(resp.read())
        archive_days = {d["date"]: d for d in archive.get("days", [])
                        if d.get("trades", 0) > 0}
        if not archive_days:
            return
        try:
            existing = json.loads(existing_path.read_text())
        except Exception:
            existing = {"days": []}
        existing_dates = {d["date"] for d in existing.get("days", [])}
        for date, rec in sorted(archive_days.items()):
            if date not in existing_dates:
                existing.setdefault("days", []).append(rec)
        existing["days"] = sorted(existing.get("days", []),
                                  key=lambda d: d.get("date", ""))
        existing_path.write_text(json.dumps(existing, indent=2))
    except Exception as exc:
        print(f"[mid-session-publisher] archive merge: {exc}", flush=True)


def request_stop(*_args):
    global STOP
    STOP = True


def _git(*args, cwd=None, check=True):
    """Run a git command, return stdout."""
    r = subprocess.run(
        ["git"] + list(args),
        cwd=cwd, capture_output=True, text=True,
        timeout=120,
    )
    if check and r.returncode != 0:
        raise RuntimeError(f"git {args[0]} failed: {r.stderr.strip()}")
    return r.stdout.strip()


def publish_once(session_date: str, token: str, repo: str):
    """Build data.json and push to monitor-data branch."""
    from deploy.monitor_feed import build
    import json

    # Read from ALL journal directories so strategy-suite and sidecar trades
    # are included alongside the legacy CE/PE worker trades.
    journal_dirs = [
        "trader/paper_upstox",
        "trader/strategy_suite_live",
        "trader/three_candle_live",
        "trader/ema9_ema15_live",
    ]
    # Keep only dirs that exist; bail if none do.
    journal_dirs = [d for d in journal_dirs if Path(d).exists()]
    if not journal_dirs:
        return

    data = build(journal_dirs, session_date, public=True)
    from deploy.strategy_coverage import coverage
    data["strategy_coverage"] = coverage(session_date, main_feed=data)
    if data["status"] == "NO_SESSION":
        return

    # Also build goal_check.json
    goal_data = None
    try:
        from deploy.daily_goal_check import build as goal_build
        goal_data = goal_build(journal_dirs, session_date)
    except Exception:
        pass

    # Build the per-day performance archive (date-range KPIs).
    # Single database: daily_history.json in KV is the one source of truth.
    # Fetch from KV first, merge archived_history for backward compat,
    # then merge today's journal data.
    hist_data = None
    try:
        from deploy.daily_history import build_history
        # Fetch existing daily_history from KV (primary) or Worker endpoint
        existing_hist = _fetch_existing_history_from_kv()
        # If KV had nothing, create a seed file
        if existing_hist is None:
            _tmp = Path(tempfile.mktemp(suffix=".json", prefix="seed-hist-"))
            _tmp.write_text('{"days":[]}')
            existing_hist = _tmp
        # Merge archived_history days (backward compat — ensures old archive
        # days are folded into the single database)
        _merge_archive_into_existing(existing_hist, repo, token)
        hist_data = build_history(journal_dirs, existing_path=existing_hist)
    except Exception:
        pass

    # Write feeds to a temp dir
    feed_dir = Path(tempfile.mkdtemp(prefix="monitor-feed-"))
    (feed_dir / "data.json").write_text(json.dumps(data, indent=2))
    if goal_data:
        (feed_dir / "goal_check.json").write_text(json.dumps(goal_data, indent=2))
    # Only write daily_history if it actually has day records — an empty push
    # would overwrite the CI-built archive in KV and wipe the calendar view.
    if hist_data and hist_data.get("days"):
        (feed_dir / "daily_history.json").write_text(json.dumps(hist_data, indent=2))

    # Clone/fetch the monitor-data branch into a worktree
    wt = Path(tempfile.mkdtemp(prefix="monitor-wt-"))
    remote_url = f"https://x-access-token:{token}@github.com/{repo}.git"

    # Check if branch exists
    ls = subprocess.run(
        ["git", "ls-remote", "--heads", remote_url, "monitor-data"],
        capture_output=True, text=True, timeout=30,
    )
    if ls.returncode != 0:
        raise RuntimeError("monitor-data remote probe failed")
    branch_exists = "monitor-data" in ls.stdout

    if branch_exists:
        _git("clone", "--depth=1", "--branch", "monitor-data",
             "--single-branch", remote_url, str(wt))
    else:
        _git("clone", "--depth=1", remote_url, str(wt))
        _git("checkout", "--orphan", "monitor-data", cwd=str(wt))
        _git("rm", "-rf", ".", cwd=str(wt), check=False)

    _git("config", "user.name", "algobani-feed-bot", cwd=str(wt))
    _git("config", "user.email", "noreply@anthropic.com", cwd=str(wt))

    # Copy feeds
    for f in feed_dir.iterdir():
        (wt / f.name).write_bytes(f.read_bytes())

    _git("add", "-f", "data.json", cwd=str(wt))
    if goal_data:
        _git("add", "-f", "goal_check.json", cwd=str(wt))
    if hist_data:
        _git("add", "-f", "daily_history.json", cwd=str(wt))

    # Check if there are changes
    diff = subprocess.run(
        ["git", "diff", "--cached", "--quiet"],
        cwd=str(wt), capture_output=True,
    )
    if diff.returncode == 0:
        print(f"[mid-session-publisher] No feed changes at "
              f"{dt.datetime.now(IST).strftime('%H:%M:%S')}", flush=True)
    else:
        ts = dt.datetime.now(IST).strftime("%H:%M:%S")
        _git("commit", "-q", "-m",
             f"feed: mid-session {dt.datetime.now(dt.timezone.utc).strftime('%FT%TZ')}",
             cwd=str(wt))
        _git("push", "-q", "origin", "monitor-data", cwd=str(wt))
        print(f"[mid-session-publisher] Pushed data.json at {ts} IST — "
              f"trades={data['day']['trades']} status={data['status']}",
              flush=True)

    # Push to Cloudflare KV (best-effort, non-blocking)
    _push_to_cloudflare_kv(feed_dir)

    # Cleanup
    import shutil
    shutil.rmtree(wt, ignore_errors=True)
    shutil.rmtree(feed_dir, ignore_errors=True)


def main():
    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)

    # The private archive credential must never be used for the public feed.
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        print("[mid-session-publisher] Repository token unavailable", flush=True)
        raise SystemExit(1)

    repo = os.environ.get("GITHUB_REPOSITORY", "ambani5204/codex-india-day-trader")
    session_date = dt.datetime.now(IST).date().isoformat()

    print(f"[mid-session-publisher] Starting for {session_date}, "
          f"interval={INTERVAL}s", flush=True)

    # Wait 2 minutes before first publish to let journals accumulate
    for _ in range(24):
        if STOP:
            return
        time.sleep(5)

    failures = 0
    while not STOP:
        try:
            publish_once(session_date, token, repo)
            failures = 0
        except Exception as exc:
            failures += 1
            detail = str(exc).replace(token, "[REDACTED]")
            print(f"[mid-session-publisher] Error: {type(exc).__name__}: {detail}",
                  flush=True)
            if failures >= 3:
                raise SystemExit(1)
        for _ in range(INTERVAL // 5):
            if STOP:
                return
            time.sleep(5)

    print("[mid-session-publisher] Stopped", flush=True)


if __name__ == "__main__":
    main()
