#!/usr/bin/env bash
# Unified PAPER-ONLY session runner — single process, multi-threaded.
# Replaces the 11-process run_paper_session.sh orchestration.
#
# PAPER ONLY. NEVER places real orders.
#
# Required env: UPSTOX_ACCESS_TOKEN, GITHUB_TOKEN
# Optional env: PAPER_SESSION_END, PAPER_FLAT_BY (HHMM),
#   CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID,
#   ALGOBANI_ENABLE_STRATEGIES (default: ALL),
#   ALGOBANI_CAPITAL_INR (default: 0 = uncapped paper research)
set -uo pipefail

echo "=== Algobani Unified Session Runner (PAPER ONLY) ==="

# Sync instruments first
python tools/india.py upstox-sync || echo "::warning::Instrument refresh failed"

# Private journal checkpoint (background, independent)
if [ -n "${JOURNAL_REPO_TOKEN:-}" ]; then
  python -m deploy.private_journal_checkpoint &
  CHECKPOINT_PID=$!
fi

# Run the unified session runner (single process — strategies + data + publisher)
export RUN_STRATEGY_SUITE=1
set +e
python -m india_trader.session_runner
RUNNER_STATUS=$?
set -e

# Cleanup checkpoint
if [ -n "${CHECKPOINT_PID:-}" ]; then
  kill "$CHECKPOINT_PID" 2>/dev/null || true
  wait "$CHECKPOINT_PID" 2>/dev/null || true
fi

# Summary
{
  echo "### Unified Session Runner"
  echo "| Component | Status |"
  echo "|---|---:|"
  echo "| Session Runner | $RUNNER_STATUS |"
} >> "${GITHUB_STEP_SUMMARY:-/dev/null}"

if [ "$RUNNER_STATUS" -ne 0 ]; then
  echo "::error::Unified session runner failed with exit code $RUNNER_STATUS"
  exit "$RUNNER_STATUS"
fi

echo "=== Session complete ==="
exit 0
