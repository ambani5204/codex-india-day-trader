"""One-time READ-ONLY fetch of market data missing for the ST1 replication study.
Public market prices only -> PRIVATE journals repo research/nextera/. No orders, no configs."""
import csv, datetime as dt, gzip, io, os
from urllib.parse import quote
from india_trader.upstox import UpstoxReader
from tools._dl_base import get, upload, exists, call, DEST

NF, VX = 'NSE_INDEX|Nifty 50', 'NSE_INDEX|India VIX'
q = lambda k: quote(k, safe='')

def save(tok, name, rows, head):
    p = f'research/nextera/{name}.csv.gz'
    if not rows: print(name, 'EMPTY', flush=True); return
    if exists(tok, p): print(name, 'exists'); return
    b = io.StringIO(); w = csv.writer(b); w.writerow(head); w.writerows(rows)
    upload(tok, p, gzip.compress(b.getvalue().encode())); print(name, len(rows), rows[0][0], rows[-1][0], flush=True)

def hist(r, key, unit, n, a, b, step):
    out = []; cur = a
    while cur <= b:
        to = min(cur + dt.timedelta(days=step - 1), b)
        try: d = get(r, f'/v3/historical-candle/{q(key)}/{unit}/{n}/{to}/{cur}', tries=3) or {}
        except Exception as e: print('ERR', key, cur, type(e).__name__, flush=True); d = {}
        out += [[x[0][:16], *x[1:7]] for x in d.get('candles') or []]; cur = to + dt.timedelta(days=1)
    return sorted(out)

def main():
    """Second pass: contracts still listed today (Dec-2026 future, 29 Dec and 5 Jan options)."""
    import json, urllib.request
    tok = os.environ['JOURNAL_REPO_TOKEN']
    if call('/repos/' + DEST, tok).get('private') is not True: raise RuntimeError('destination not private')
    r = UpstoxReader(); D = dt.date
    raw = urllib.request.urlopen('https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz', timeout=60).read()
    L = [x for x in json.loads(gzip.decompress(raw)) if x.get('segment') == 'NSE_FO' and x.get('name') == 'NIFTY']
    day = lambda x: (dt.datetime(1970, 1, 1) + dt.timedelta(milliseconds=x['expiry'], hours=5.5)).date().isoformat()
    print('expiries', sorted({day(x) for x in L})[:6], flush=True)
    fut = sorted((day(x), x['instrument_key']) for x in L if x['instrument_type'] == 'FUT'); print(fut, flush=True)
    rows = []
    for e, k in fut[:2]:
        h = hist(r, k, 'minutes', 1, D(2026, 11, 24), D(2026, 12, 29), 20); print('fut', e, len(h), flush=True); rows += [[x[0], e, *x[1:]] for x in h]
    save(tok, 'nifty_fut_1m_dec26', sorted(rows), ['ts', 'expiry', 'o', 'h', 'l', 'c', 'v', 'oi'])
    for e in ('2026-12-29', '2027-01-05'):
        rows = []
        for x in L:
            if day(x) != e or x['instrument_type'] not in ('CE', 'PE') or not 24900 <= x['strike_price'] <= 26100: continue
            rows += [[c[0], x['strike_price'], x['instrument_type'], *c[1:]] for c in hist(r, x['instrument_key'], 'minutes', 1, D(2026, 12, 14), D(2026, 12, 29), 20)]
        save(tok, f'opt_{e}', sorted(rows), ['ts', 'strike', 'type', 'o', 'h', 'l', 'c', 'v', 'oi'])
    print('ALL DONE', flush=True)

if __name__ == '__main__': main()
