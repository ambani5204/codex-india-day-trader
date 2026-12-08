"""One-time READ-ONLY fetch of 1-minute index candles from Upstox V3.

Purpose: research only (compare third-party ST1 signals against NIFTY price
action). Places no orders, writes no config, prints no secrets.

Usage:
    python -m tools.fetch_index_1min_once --from 2026-11-20 --to 2026-12-08 \
        --out trader/backtests/nifty_1min.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
from urllib.parse import quote

from india_trader.upstox import INDICES, UpstoxReader


def _rows(data):
    if not isinstance(data, dict):
        return []
    return [r for r in (data.get('candles') or []) if isinstance(r, list) and len(r) >= 5]


def fetch(reader, key, start, end, include_today):
    enc = quote(key, safe='')
    rows = []
    # historical endpoint (completed days); 1-minute supports up to ~1 month
    rows += _rows(reader.get(f'/v3/historical-candle/{enc}/minutes/1/{end.isoformat()}/{start.isoformat()}'))
    if include_today:
        try:
            rows += _rows(reader.get(f'/v3/historical-candle/intraday/{enc}/minutes/1'))
        except Exception as exc:  # intraday may be empty outside market hours
            print(f'intraday fetch skipped: {type(exc).__name__}')
    seen, out = set(), []
    for r in rows:
        if r[0] in seen:
            continue
        seen.add(r[0])
        out.append({'t': r[0], 'o': float(r[1]), 'h': float(r[2]), 'l': float(r[3]),
                    'c': float(r[4]), 'v': float(r[5]) if len(r) > 5 else 0.0})
    out.sort(key=lambda b: b['t'])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--from', dest='start', required=True)
    ap.add_argument('--to', dest='end', required=True)
    ap.add_argument('--markets', default='NIFTY')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    start, end = dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end)
    reader = UpstoxReader()
    result = {'source': 'UPSTOX_V3_HISTORICAL_1MIN_READ_ONLY', 'from': a.start, 'to': a.end, 'markets': {}}
    for m in a.markets.split(','):
        bars = fetch(reader, INDICES[m], start, end, include_today=True)
        days = sorted({b['t'][:10] for b in bars})
        print(f'{m}: {len(bars)} bars, days={days}')
        result['markets'][m] = bars
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(result))


if __name__ == '__main__':
    main()
