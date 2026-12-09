"""Download 1-minute NIFTY/SENSEX candles from Upstox V3 historical API.

Fetches day-by-day, saves each day as a JSON file + a merged CSV per index.
Upstox V3 historical-candle endpoint: max 1 month per request; 1-minute
interval key is 'minutes/1'. PAPER/READ-ONLY: no orders, no account changes.

Usage:
    python -m india_trader.download_1min_candles --days 30 --output /path/to/dir
    python -m india_trader.download_1min_candles --from-date 2026-11-01 --to-date 2026-12-08
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import time
from pathlib import Path
from urllib.parse import quote as urlencode_path

from india_trader.upstox import (API_BASE, INDICES, UpstoxError, _json_request)
from india_trader.core import IST


def fetch_1min_candles(token: str, index_key: str, from_date: dt.date,
                       to_date: dt.date) -> list[dict]:
    """Fetch 1-minute candles for a date range (max 27 calendar days)."""
    if (to_date - from_date).days > 26:
        raise ValueError("Max 27 calendar days per request")

    path = (f'/v3/historical-candle/{urlencode_path(index_key, safe="")}'
            f'/minutes/1/{to_date.isoformat()}/{from_date.isoformat()}')
    url = API_BASE + path
    headers_token = token

    response = _json_request(url, headers_token)
    if not isinstance(response, dict) or response.get('status') != 'success':
        raise UpstoxError(f'Unexpected Upstox API response for 1-min candles')

    data = response.get('data')
    if not isinstance(data, dict):
        raise UpstoxError('Missing candle data payload')

    rows = data.get('candles') or []
    candles = []
    for row in rows:
        try:
            candles.append({
                'timestamp': str(row[0]),
                'open': float(row[1]),
                'high': float(row[2]),
                'low': float(row[3]),
                'close': float(row[4]),
                'volume': int(row[5]) if len(row) > 5 else 0,
            })
        except (IndexError, TypeError, ValueError):
            continue

    # Sort chronologically
    candles.sort(key=lambda c: c['timestamp'])
    return candles


def download_index(token: str, index_name: str, index_key: str,
                   from_date: dt.date, to_date: dt.date,
                   output_dir: Path) -> int:
    """Download 1-min candles for one index, chunked into 25-day windows."""
    daily_dir = output_dir / f"{index_name.lower()}-1min" / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)

    all_candles = []
    chunk_start = from_date
    total_fetched = 0

    while chunk_start <= to_date:
        chunk_end = min(chunk_start + dt.timedelta(days=24), to_date)
        print(f"  Fetching {index_name} {chunk_start} → {chunk_end} ...", end=" ", flush=True)

        try:
            candles = fetch_1min_candles(token, index_key, chunk_start, chunk_end)
            print(f"{len(candles)} bars")
            all_candles.extend(candles)
            total_fetched += len(candles)
        except UpstoxError as e:
            print(f"ERROR: {e}")

        # Respect rate limits
        time.sleep(0.5)
        chunk_start = chunk_end + dt.timedelta(days=1)

    # Save daily JSON files
    by_date: dict[str, list] = {}
    for c in all_candles:
        day = c['timestamp'][:10]
        by_date.setdefault(day, []).append(c)

    for day, bars in sorted(by_date.items()):
        daily_file = daily_dir / f"{day}.json"
        with open(daily_file, 'w') as f:
            json.dump({'index': index_name, 'date': day, 'interval': '1min',
                       'bars': bars}, f, indent=2)

    # Save merged CSV
    csv_file = output_dir / f"{index_name.lower()}-1min" / f"{index_name.lower()}_1min_{from_date}_{to_date}.csv"
    with open(csv_file, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
        writer.writeheader()
        for c in sorted(all_candles, key=lambda x: x['timestamp']):
            writer.writerow(c)

    print(f"  ✓ {index_name}: {total_fetched} bars, {len(by_date)} days → {csv_file}")
    return total_fetched


def main():
    parser = argparse.ArgumentParser(description='Download 1-minute index candles from Upstox V3')
    parser.add_argument('--days', type=int, default=30, help='Number of trading days to fetch (from today backwards)')
    parser.add_argument('--from-date', type=str, help='Start date (YYYY-MM-DD)')
    parser.add_argument('--to-date', type=str, help='End date (YYYY-MM-DD)')
    parser.add_argument('--output', type=str, default='candle-data', help='Output directory')
    parser.add_argument('--index', type=str, choices=['NIFTY', 'SENSEX', 'ALL'], default='ALL',
                        help='Which index to download')
    args = parser.parse_args()

    token = os.environ.get('UPSTOX_ACCESS_TOKEN', '')
    if not token:
        print("ERROR: UPSTOX_ACCESS_TOKEN not set")
        return

    if args.from_date and args.to_date:
        from_date = dt.date.fromisoformat(args.from_date)
        to_date = dt.date.fromisoformat(args.to_date)
    else:
        to_date = dt.date.today()
        from_date = to_date - dt.timedelta(days=args.days)

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    indices_to_fetch = INDICES if args.index == 'ALL' else {args.index: INDICES[args.index]}

    print(f"Downloading 1-min candles: {from_date} → {to_date}")
    print(f"Output: {output_dir.resolve()}")
    print()

    total = 0
    for name, key in indices_to_fetch.items():
        total += download_index(token, name, key, from_date, to_date, output_dir)

    print(f"\nDone. Total: {total} bars downloaded.")


if __name__ == '__main__':
    main()
