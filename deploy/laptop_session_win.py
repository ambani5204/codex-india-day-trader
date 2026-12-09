"""Algobani laptop paper session — Windows/cross-platform Python launcher.

PAPER-ONLY; never places real orders.
Runs the full market day (09:15–15:30 IST) in a single process.

Required: .env file with UPSTOX_ACCESS_TOKEN, CLOUDFLARE_API_TOKEN,
CLOUDFLARE_ACCOUNT_ID, and GITHUB_TOKEN (or GH_PAT).

Usage:
    cd codex-india-day-trader
    python deploy/laptop_session_win.py
"""
from __future__ import annotations

import datetime as dt
import os
import subprocess
import sys
import tempfile
import time
import signal
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
os.chdir(PROJECT_DIR)

# ---- Load .env (no external dependency) ----
def _load_env(path):
    """Parse a .env file and inject into os.environ (no dotenv needed)."""
    if not path.exists():
        return
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip()
            # Strip surrounding quotes
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
                val = val[1:-1]
            if key and key not in os.environ:
                os.environ[key] = val

_load_env(PROJECT_DIR / ".env")
print(f"Loaded .env from {PROJECT_DIR / '.env'}")

# ---- Validate required env ----
REQUIRED = ["UPSTOX_ACCESS_TOKEN"]
missing = [k for k in REQUIRED if not os.environ.get(k)]
if missing:
    print(f"FATAL: Missing env vars: {', '.join(missing)}")
    print("Fill them in .env and retry.")
    sys.exit(1)

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
print(f"=== Algobani laptop session starting ===")
print(f"Time (IST): {dt.datetime.now(IST).strftime('%Y-%m-%d %H:%M:%S')}")
print(f"PAPER-ONLY — no real orders")

# ---- Set env for full-day session ----
tmpdir = tempfile.gettempdir()
env_overrides = {
    "PAPER_MARKET": "BOTH",
    "RUNNER_TEMP": tmpdir,
    "PAPER_STATE_FILE": os.path.join(tmpdir, "paper-state"),
    "PAPER_STOP_FILE": os.path.join(tmpdir, "paper-stop"),
    "RUN_SIDECARS": "1",
    "RUN_STRATEGY_SUITE": "1",
    "ALGOBANI_PAPER": "true",
    "ALGOBANI_EXCLUDE_DEDICATED": "1",
    "GITHUB_REPOSITORY": os.environ.get("GITHUB_REPOSITORY", "ambani5204/codex-india-day-trader"),
    "GITHUB_STEP_SUMMARY": os.devnull,
    "PYTHONUNBUFFERED": "1",
}
for k, v in env_overrides.items():
    os.environ[k] = v

# Remove split-session limits — full day until 15:30
os.environ.pop("PAPER_SESSION_END", None)
os.environ.pop("PAPER_FLAT_BY", None)

# Write state file
with open(os.environ["PAPER_STATE_FILE"], "w") as f:
    f.write("STARTING")

# ---- Instrument sync ----
print("--- Instrument sync ---")
subprocess.run([sys.executable, "-m", "tools.india", "upstox-sync"],
               cwd=str(PROJECT_DIR), timeout=60)

now_ist = dt.datetime.now(IST)
os.environ["PAPER_SESSION_START_IST"] = now_ist.strftime("%H%M")

# ---- Clean stale session journals (prevents "duplicate runner blocked") ----
today_str = now_ist.date().isoformat()
stale_dirs = [
    PROJECT_DIR / "trader" / "paper_upstox",
    PROJECT_DIR / "trader" / "three_candle_live",
    PROJECT_DIR / "trader" / "ema9_ema15_live",
    PROJECT_DIR / "trader" / "ema9_v2_live",
    PROJECT_DIR / "trader" / "strategy_suite_live",
]
for d in stale_dirs:
    if not d.exists():
        continue
    for f in d.glob(f"{today_str}*"):
        bak = d / "_old"
        bak.mkdir(exist_ok=True)
        f.rename(bak / f.name)
        print(f"  Moved stale journal: {f.name} -> _old/")

# Also remove stale worker status files
for wf in (PROJECT_DIR / "trader").glob("worker_status_*.json"):
    wf.unlink(missing_ok=True)

# Remove paper stop file from previous run
stop_path = Path(os.environ.get("PAPER_STOP_FILE", ""))
if stop_path.exists():
    stop_path.unlink(missing_ok=True)
    print("  Cleared previous stop file")

print("--- Stale session cleanup done ---")

# ---- Track background processes ----
bg_procs: list[subprocess.Popen] = []


def launch_bg(module: str, extra_env: dict | None = None, label: str = "") -> subprocess.Popen:
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)
    p = subprocess.Popen(
        [sys.executable, "-m", module],
        cwd=str(PROJECT_DIR),
        env=env,
    )
    bg_procs.append(p)
    print(f"  Started {label or module} (PID {p.pid})")
    return p


def cleanup():
    # Signal stop
    stop_file = os.environ.get("PAPER_STOP_FILE", "")
    if stop_file:
        Path(stop_file).touch()
    # Terminate background processes
    for p in bg_procs:
        try:
            p.terminate()
        except OSError:
            pass
    for p in bg_procs:
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            p.kill()


# ---- Launch background publishers ----
print("--- Starting background workers ---")
mid_pub = launch_bg("deploy.mid_session_monitor_publisher", label="Monitor publisher")

# ---- Launch sidecars ----
print("--- Starting strategy sidecars ---")
ema9_sidecar = launch_bg("india_trader.ema9_v2_live_sidecar", label="EMA9 V2 sidecar")
three_sidecar = launch_bg("india_trader.three_candle_live_sidecar", label="3-Candle sidecar")
ema_sidecar = launch_bg("india_trader.ema9_ema15_live_sidecar", label="EMA9/15 sidecar")
three_pub = launch_bg("deploy.three_candle_live_publisher", label="3-Candle publisher")
ema_pub = launch_bg("deploy.ema9_ema15_live_publisher", label="EMA9/15 publisher")

# ---- Strategy Suite (S1-S10) ----
print("--- Starting strategy suite (S1-S10) ---")
suite = launch_bg("india_trader.strategies.suite_live_sidecar", label="Strategy Suite")

# ---- Main CE/PE worker (runs until 15:30 IST) ----
print("--- Starting main CE/PE paper worker ---")
with open(os.environ["PAPER_STATE_FILE"], "w") as f:
    f.write("RUNNING")

try:
    result = subprocess.run(
        [sys.executable, "-m", "deploy.cloud_paper_session", "--market", "BOTH"],
        cwd=str(PROJECT_DIR),
    )
    main_status = result.returncode
except KeyboardInterrupt:
    print("\n=== Session interrupted by user ===")
    main_status = 1
finally:
    cleanup()

# ---- Final publish ----
print("--- Running final monitor publish ---")
subprocess.run([sys.executable, "-m", "deploy.monitor_feed"],
               cwd=str(PROJECT_DIR), timeout=120)

# ---- Summary ----
state = "FINISHED" if main_status == 0 else "FAILED"
with open(os.environ["PAPER_STATE_FILE"], "w") as f:
    f.write(state)

print(f"\n=== Session complete ({state}) ===")
print(f"Main worker exit: {main_status}")
print(f"Time (IST): {dt.datetime.now(IST).strftime('%Y-%m-%d %H:%M:%S')}")
