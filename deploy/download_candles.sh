#!/usr/bin/env bash
# Download 1-min candle data to D:\algobani\candle-data\
# Run from WSL: bash deploy/download_candles.sh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$SCRIPT_DIR"

# Load credentials
if [ -f .env ]; then
    set -a; source .env; set +a
fi

if [ -z "${UPSTOX_ACCESS_TOKEN:-}" ]; then
    echo "ERROR: UPSTOX_ACCESS_TOKEN not set. Check .env file."
    exit 1
fi

# Default: last 30 trading days
FROM_DATE="${1:-$(date -d '-40 days' +%Y-%m-%d)}"
TO_DATE="${2:-$(date +%Y-%m-%d)}"
OUTPUT_DIR="${3:-/mnt/d/algobani/candle-data}"

echo "=== Algobani 1-min Candle Downloader ==="
echo "Period: $FROM_DATE → $TO_DATE"
echo "Output: $OUTPUT_DIR"
echo ""

python3 -m india_trader.download_1min_candles \
    --from-date "$FROM_DATE" \
    --to-date "$TO_DATE" \
    --output "$OUTPUT_DIR" \
    --index ALL

echo ""
echo "=== Done ==="
echo "Data saved to: $OUTPUT_DIR"
ls -la "$OUTPUT_DIR"/nifty-1min/ 2>/dev/null || true
ls -la "$OUTPUT_DIR"/sensex-1min/ 2>/dev/null || true
