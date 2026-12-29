"""One-time READ-ONLY download of Upstox expired option 1-min candles (research).

For each expired expiry of an index: take the days it was the front expiry
(previous expiry +1 .. expiry), read the index range on those days, keep strikes
within +-PAD of that range (CE+PE), fetch their 1-min candles, and store one
gzip CSV per expiry in the PRIVATE journals repo under research/options/.
Public market prices only. No orders, no configs, no secrets written."""
import base64, csv, datetime as dt, gzip, io, os, sys, time, urllib.error
from urllib.parse import quote
from india_trader.upstox import UpstoxReader, UpstoxError
from deploy.private_journal_sync import DEST, call

KEYS = {'NIFTY': 'NSE_INDEX|Nifty 50', 'BANKNIFTY': 'NSE_INDEX|Nifty Bank', 'SENSEX': 'BSE_INDEX|SENSEX'}
PAD = {'NIFTY': 100, 'BANKNIFTY': 200, 'SENSEX': 200}   # ATM picks only need the range + 2 strikes
PACE = 0.95   # Upstox: ~2000 requests / 30 min per user -> stay near 1 req/s

_last = [0.0]
def get(r, path, query=None, tries=6):
    limited_since = None; i = 0
    while True:
        wait = _last[0] + PACE - time.time()
        if wait > 0: time.sleep(wait)
        _last[0] = time.time()
        try:
            return r.get(path, query)
        except (UpstoxError, OSError, urllib.error.URLError) as e:
            if '429' in str(e):          # rate window exhausted: wait it out (Upstox window = 30 min)
                limited_since = limited_since or time.time()
                if time.time() - limited_since > 35 * 60: raise
                print('rate limited; waiting', flush=True); time.sleep(120); continue
            i += 1
            if i >= tries: raise
            time.sleep(3 * i)

def index_range(r, key, start, end):
    d = get(r, f'/v3/historical-candle/{quote(key, safe="")}/days/1/{end}/{start}') or {}
    rows = d.get('candles') or []
    if not rows: return None
    return min(float(x[3]) for x in rows), max(float(x[2]) for x in rows)

def exists(token, path):
    try:
        call('/repos/' + DEST + '/contents/' + path, token); return True
    except urllib.error.HTTPError as e:
        if e.code == 404: return False
        raise

def upload(token, path, data):
    import random
    body = {'message': f'research options: {path}', 'content': base64.b64encode(data).decode('ascii')}
    for i in range(8):   # parallel jobs commit to the same repo: retry on ref conflicts
        try:
            call('/repos/' + DEST + '/contents/' + path, token, 'PUT', body); return
        except urllib.error.HTTPError as e:
            if e.code not in (409, 422, 500, 502, 503) or i == 7: raise
            if exists(token, path): return
            time.sleep(2 + random.random() * 6 * (i + 1))

def main(names, max_minutes):
    t_end = time.time() + 60 * max_minutes
    for name in names.split(','):
        if time.time() > t_end: break
        one(name, t_end)

def one(name, t_end):
    token = os.environ['JOURNAL_REPO_TOKEN']
    if call('/repos/' + DEST, token).get('private') is not True:
        raise RuntimeError('destination not private: refusing')
    r = UpstoxReader(); key = KEYS[name]
    exps = sorted(get(r, '/v2/expired-instruments/expiries', {'instrument_key': key}) or [])
    print(name, 'expiries', len(exps), flush=True)
    done = 0
    for j, exp in enumerate(exps):
        if time.time() > t_end:
            print('time budget reached; rerun to continue', flush=True); break
        path = f'research/options_v2/{name}/{exp}.csv.gz'
        if exists(token, path):
            done += 1; continue
        e = dt.date.fromisoformat(exp)
        # include the previous expiry day: the paper runner trades the NEXT expiry on expiry days
        start = dt.date.fromisoformat(exps[j - 1]) if j else e - dt.timedelta(days=7)
        rng = index_range(r, key, start.isoformat(), exp)
        if rng is None:
            print(exp, 'no index data; skipped', flush=True); continue
        lo, hi = rng[0] - PAD[name], rng[1] + PAD[name]
        cs = get(r, '/v2/expired-instruments/option/contract', {'instrument_key': key, 'expiry_date': exp}) or []
        cs = [c for c in cs if lo <= float(c.get('strike_price', 0)) <= hi and c.get('instrument_type') in ('CE', 'PE')]
        buf = io.StringIO(); w = csv.writer(buf); w.writerow(['ts', 'strike', 'type', 'o', 'h', 'l', 'c', 'v', 'oi'])
        n = 0
        for c in cs:
            k = quote(c['instrument_key'], safe='')
            cur = start
            while cur <= e:
                to = min(cur + dt.timedelta(days=29), e)
                d = get(r, f'/v2/expired-instruments/historical-candle/{k}/1minute/{to}/{cur}') or {}
                for row in d.get('candles') or []:
                    w.writerow([row[0][:16], c['strike_price'], c['instrument_type'], *row[1:7]]); n += 1
                cur = to + dt.timedelta(days=1)
        data = gzip.compress(buf.getvalue().encode(), 6)
        upload(token, path, data); done += 1
        print(f'{exp}: {len(cs)} contracts, {n} rows, {len(data)//1024} KB  ({done}/{len(exps)})', flush=True)
    print(name, 'DONE' if done == len(exps) else 'PARTIAL', done, '/', len(exps), flush=True)

if __name__ == '__main__':
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 330)
