"""One-time READ-ONLY fetch of 5 years of BANKNIFTY 1-minute index candles (Upstox V3).
Research only: places no orders, writes no config, prints no secrets.
Emits gzip+base64 compact CSV of public index prices to the job log."""
import base64, datetime as dt, gzip, time
from urllib.parse import quote
from india_trader.upstox import UpstoxReader

KEY = 'NSE_INDEX|Nifty Bank'

def main():
    r = UpstoxReader(); enc = quote(KEY, safe='')
    start, end = dt.date(2022, 1, 1), dt.date(2026, 12, 15)
    seen, rows = set(), []
    cur = start
    while cur <= end:
        fin = min(cur + dt.timedelta(days=27), end)
        for attempt in range(4):
            try:
                d = r.get(f'/v3/historical-candle/{enc}/minutes/1/{fin.isoformat()}/{cur.isoformat()}')
                break
            except Exception as e:
                print(f'retry {cur} {type(e).__name__}'); time.sleep(3 * (attempt + 1)); d = {}
        n = 0
        for c in (d or {}).get('candles') or []:
            if c[0] in seen: continue
            seen.add(c[0]); n += 1
            rows.append(f"{c[0][:16]},{c[1]},{c[2]},{c[3]},{c[4]}")
        print(f'{cur}..{fin}: {n}', flush=True)
        cur = fin + dt.timedelta(days=1); time.sleep(0.3)
    rows.sort()
    print('TOTAL', len(rows), rows[0][:16] if rows else '', rows[-1][:16] if rows else '')
    blob = base64.b64encode(gzip.compress('\n'.join(rows).encode(), 9)).decode()
    print('CANDLES_BEGIN')
    for i in range(0, len(blob), 3000):
        print('CANDLES ' + blob[i:i+3000])
    print('CANDLES_END')

if __name__ == '__main__':
    main()
