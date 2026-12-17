"""One-time READ-ONLY probe of Upstox expired-instruments coverage (research).
Prints only counts/dates of public contract metadata; no orders, no secrets."""
import time, datetime as dt
from urllib.parse import quote
from india_trader.upstox import UpstoxReader

KEYS = {'NIFTY': 'NSE_INDEX|Nifty 50', 'BANKNIFTY': 'NSE_INDEX|Nifty Bank', 'SENSEX': 'BSE_INDEX|SENSEX'}

def main():
    r = UpstoxReader()
    for name, key in KEYS.items():
        try:
            exps = sorted(r.get('/v2/expired-instruments/expiries', {'instrument_key': key}) or [])
        except Exception as e:
            print(name, 'expiries ERROR', type(e).__name__, str(e)[:120]); continue
        print(name, 'expiries', len(exps), 'first', exps[:3], 'last', exps[-3:], flush=True)
        for exp in ([exps[0], exps[len(exps)//2], exps[-1]] if exps else []):
            try:
                cs = r.get('/v2/expired-instruments/option/contract', {'instrument_key': key, 'expiry_date': exp}) or []
                strikes = sorted({c.get('strike_price') for c in cs})
                print(f'  {name} {exp}: {len(cs)} contracts, strikes {strikes[:1]}..{strikes[-1:]}', flush=True)
                if cs:
                    c = cs[len(cs)//2]; k = quote(c['instrument_key'], safe='')
                    e = dt.date.fromisoformat(exp)
                    d = r.get(f'/v2/expired-instruments/historical-candle/{k}/1minute/{e.isoformat()}/{(e - dt.timedelta(days=6)).isoformat()}') or {}
                    cn = d.get('candles') or []
                    print(f'    sample {c.get("trading_symbol")}: {len(cn)} 1-min candles', (cn[-1][0], cn[0][0]) if cn else '', flush=True)
            except Exception as e:
                print('  ', name, exp, 'ERROR', type(e).__name__, str(e)[:120])
            time.sleep(0.5)

if __name__ == '__main__':
    main()
