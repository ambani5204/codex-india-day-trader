#!/usr/bin/env bash
# Railway unified paper session — single 09:15–15:30 run, NO split.
# PAPER-ONLY; never places real orders.
#
# Required env (set in Railway dashboard):
#   UPSTOX_ACCESS_TOKEN, FIREBASE_SERVICE_ACCOUNT_STOCK_MARKET,
#   FIREBASE_PROJECT_ID, GITHUB_TOKEN (PAT for monitor-data push),
#   CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID
#
# No PAPER_SESSION_END / PAPER_FLAT_BY overrides → defaults to 15:30/15:25
# (full day, no forced lunch exit).
set -uo pipefail

echo "=== Algobani Railway session starting ==="
echo "Time (IST): $(TZ=Asia/Kolkata date)"

# ---- Setup Firebase credentials ----
TMPDIR="${TMPDIR:-/tmp}"
if [ -z "${FIREBASE_SERVICE_ACCOUNT_STOCK_MARKET:-}" ]; then
  echo "WARN: Firebase service account missing; dashboard will not update"
else
  printf '%s' "$FIREBASE_SERVICE_ACCOUNT_STOCK_MARKET" > "$TMPDIR/firebase-sa.json"
  chmod 600 "$TMPDIR/firebase-sa.json"
  export GOOGLE_APPLICATION_CREDENTIALS="$TMPDIR/firebase-sa.json"
fi

# ---- Install runtime deps ----
pip -q install -e . google-auth requests 2>/dev/null

# ---- Git config for monitor-data push ----
git config --global user.name "algobani-bot"
git config --global user.email "algobani-bot@users.noreply.github.com"
export GITHUB_REPOSITORY="${GITHUB_REPOSITORY:-ambani5204/codex-india-day-trader}"
# GITHUB_STEP_SUMMARY not available on Railway; use /dev/null
export GITHUB_STEP_SUMMARY="${GITHUB_STEP_SUMMARY:-/dev/null}"

# ---- Env for full-day session (no split) ----
export PAPER_MARKET="BOTH"
export PAPER_STATE_FILE="$TMPDIR/paper-state"
export PAPER_STOP_FILE="$TMPDIR/paper-stop"
export RUNNER_TEMP="$TMPDIR"
# Full day — no PAPER_SESSION_END or PAPER_FLAT_BY override
# Defaults: session ends 15:30, flat by 15:25
unset PAPER_SESSION_END 2>/dev/null || true
unset PAPER_FLAT_BY 2>/dev/null || true
export RUN_SIDECARS="1"
export RUN_STRATEGY_SUITE="1"

echo STARTING > "$PAPER_STATE_FILE"

# ---- Instrument sync ----
python tools/india.py upstox-sync || echo "WARN: instrument refresh failed"
export PAPER_SESSION_START_IST="$(TZ=Asia/Kolkata date +%H%M)"

# ---- Background publishers ----
python -m deploy.private_journal_checkpoint &
CHECKPOINT_PID=$!

if [ -n "${GOOGLE_APPLICATION_CREDENTIALS:-}" ]; then
  PAPER_MARKET=NIFTY python -m deploy.firebase_live_publisher &
  NIFTY_PUB_PID=$!
  PAPER_MARKET=SENSEX python -m deploy.firebase_live_publisher &
  SENSEX_PUB_PID=$!
else
  NIFTY_PUB_PID=""
  SENSEX_PUB_PID=""
fi

python -m deploy.mid_session_monitor_publisher &
MID_PUB_PID=$!

PUBLISHER_STATUS=0
cleanup() {
  touch "$PAPER_STOP_FILE"
  [ -n "${NIFTY_PUB_PID:-}" ] && { wait "$NIFTY_PUB_PID" || PUBLISHER_STATUS=$?; }
  [ -n "${SENSEX_PUB_PID:-}" ] && { wait "$SENSEX_PUB_PID" || PUBLISHER_STATUS=$?; }
  kill "$MID_PUB_PID" 2>/dev/null; wait "$MID_PUB_PID" 2>/dev/null || true
  kill "$CHECKPOINT_PID" 2>/dev/null; wait "$CHECKPOINT_PID" 2>/dev/null || true
  rm -f "${GOOGLE_APPLICATION_CREDENTIALS:-/dev/null}"
}
trap cleanup EXIT

echo RUNNING > "$PAPER_STATE_FILE"

# ---- Sidecars (all run full day — no morning-only restriction) ----
EMA9_STATUS=0; THREE_STATUS=0; EMA_STATUS=0
python -m india_trader.ema9_v2_live_sidecar &
EMA9_PID=$!
python -m deploy.three_candle_live_publisher &
THREE_PUBLISHER_PID=$!
python -m deploy.ema9_ema15_live_publisher &
EMA_PUBLISHER_PID=$!
python -m india_trader.three_candle_live_sidecar &
THREE_PID=$!
python -m india_trader.ema9_ema15_live_sidecar &
EMA_PID=$!

# ---- Strategy suite (S1-S9) ----
SUITE_STATUS=0; SUITE_PID=""
ALGOBANI_EXCLUDE_DEDICATED=1 python -m india_trader.strategies.suite_live_sidecar &
SUITE_PID=$!

# ---- Main CE/PE worker (runs until 15:30 IST) ----
set +e
python -m deploy.cloud_paper_session --market BOTH
MAIN_STATUS=$?
set -e

if [ "$MAIN_STATUS" -ne 0 ]; then echo FAILED > "$PAPER_STATE_FILE"; fi

# ---- Wait for sidecars ----
TODAY="$(TZ=Asia/Kolkata date +%F)"
wait "$EMA9_PID" || EMA9_STATUS=$?
[ -f "trader/ema9_v2_live/$TODAY.jsonl" ] && { python -m deploy.publish_ema9_v2_paper || EMA9_STATUS=$?; }

wait "$THREE_PID" || THREE_STATUS=$?
wait "$EMA_PID" || EMA_STATUS=$?

[ -s "trader/three_candle_live/$TODAY.jsonl" ] && { python -m deploy.publish_three_candle_paper || THREE_STATUS=$?; }
[ -s "trader/ema9_ema15_live/$TODAY.jsonl" ] && { python -m deploy.publish_ema9_ema15_paper || EMA_STATUS=$?; }

kill "$THREE_PUBLISHER_PID" "$EMA_PUBLISHER_PID" 2>/dev/null || true
wait "$THREE_PUBLISHER_PID" 2>/dev/null || true
wait "$EMA_PUBLISHER_PID" 2>/dev/null || true

[ -n "$SUITE_PID" ] && { wait "$SUITE_PID" || SUITE_STATUS=$?; }

# ---- Final publish (monitor feed + archive) ----
echo "=== Running final monitor publish ==="
python -m deploy.monitor_feed 2>/dev/null || echo "WARN: monitor_feed failed"

# Push to monitor-data branch
if [ -n "${GITHUB_TOKEN:-}" ]; then
  python -m deploy.publish_monitor_data 2>/dev/null || echo "WARN: monitor-data push failed"
fi

# ---- Summary ----
echo "=== Session complete ==="
echo "Main: $MAIN_STATUS | EMA9: $EMA9_STATUS | 3Candle: $THREE_STATUS | EMA9/15: $EMA_STATUS | Suite: $SUITE_STATUS"

cleanup
trap - EXIT

if [ "$THREE_STATUS" -ne 0 ] || [ "$EMA_STATUS" -ne 0 ] || [ "$MAIN_STATUS" -ne 0 ]; then
  echo FAILED > "$PAPER_STATE_FILE"
  exit 1
fi
echo FINISHED > "$PAPER_STATE_FILE"
echo "=== Algobani Railway session done ==="
