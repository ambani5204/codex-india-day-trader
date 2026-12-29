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
    tok = os.environ['JOURNAL_REPO_TOKEN']
    if call('/repos/' + DEST, tok).get('private') is not True: raise RuntimeError('destination not private')
    r = UpstoxReader(); D = dt.date; H = ['ts', 'o', 'h', 'l', 'c', 'v', 'oi']
    save(tok, 'nifty_1m_dec', hist(r, NF, 'minutes', 1, D(2026, 12, 14), D(2026, 12, 29), 20), H)
    save(tok, 'vix_daily', hist(r, VX, 'days', 1, D(2021, 1, 1), D(2026, 12, 29), 360), H)
    save(tok, 'vix_1m', hist(r, VX, 'minutes', 1, D(2022, 1, 1), D(2026, 12, 29), 27), H)
    # options for sessions after the previous download
    exps = get(r, '/v2/expired-instruments/expiries', {'instrument_key': NF}) or []
    print('last expired', sorted(exps)[-3:], flush=True)
    for e in ('2026-12-22', '2026-12-29'):
        if e not in exps: print(e, 'not listed as expired yet', flush=True); continue
        cs = get(r, '/v2/expired-instruments/option/contract', {'instrument_key': NF, 'expiry_date': e}) or []
        rows = []
        for c in cs:
            if not 25000 <= float(c['strike_price']) <= 26100: continue
            d = get(r, f"/v2/expired-instruments/historical-candle/{q(c['instrument_key'])}/1minute/{e}/2026-12-14") or {}
            rows += [[x[0][:16], c['strike_price'], c['instrument_type'], *x[1:7]] for x in d.get('candles') or []]
        save(tok, f'opt_{e}', sorted(rows), ['ts', 'strike', 'type', 'o', 'h', 'l', 'c', 'v', 'oi'])
    # monthly futures (volume -> VWAP hypotheses)
    fut = []; prev = None
    for e in sorted(x for x in exps if x >= '2024-10-01'):
        try: cs = get(r, '/v2/expired-instruments/future/contract', {'instrument_key': NF, 'expiry_date': e}, tries=2) or []
        except Exception: continue
        for c in cs[:1]:
            d = get(r, f"/v2/expired-instruments/historical-candle/{q(c['instrument_key'])}/1minute/{e}/{dt.date.fromisoformat(e) - dt.timedelta(days=34)}") or {}
            fut += [[x[0][:16], e, *x[1:7]] for x in d.get('candles') or []]; print('fut', e, len(d.get('candles') or []), flush=True)
    save(tok, 'nifty_fut_1m', sorted(fut), ['ts', 'expiry', 'o', 'h', 'l', 'c', 'v', 'oi'])
    print('ALL DONE', flush=True)

if __name__ == '__main__': main()
