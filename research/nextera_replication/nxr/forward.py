"""Paper-only forward test. Writes version A's prediction to an append-only, hash-chained log at the moment it is made.
There is no order code in this package. A prediction stamped later than its own minute + 60 s is refused, so the log
cannot be filled in after an alert arrives.

    python -m nxr.forward --log predictions.jsonl --history market.npz      (from this folder, repo root on PYTHONPATH, token in the environment)
"""
import argparse, datetime as dt, hashlib, json, os, time
import numpy as np
from .market import Market
from .engine import Engine

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def append(path, pred, now):
    """pred needs session and k (minute after 09:15). now = aware datetime."""
    due = dt.datetime.fromisoformat(pred['session']).replace(tzinfo=IST) + dt.timedelta(minutes=555 + int(pred['k']))
    if now > due + dt.timedelta(seconds=60): raise ValueError('late prediction refused')
    prev = '0' * 64
    if os.path.exists(path):
        L = open(path).read().splitlines(); prev = json.loads(L[-1])['hash'] if L else prev
    r = dict(pred, logged_at=now.astimezone(IST).isoformat(timespec='seconds'), prev=prev); r['hash'] = hashlib.sha256(json.dumps(r, sort_keys=True).encode()).hexdigest()
    with open(path, 'a') as f: f.write(json.dumps(r, sort_keys=True) + '\n'); f.flush(); os.fsync(f.fileno())
    return r


def verify(path):
    prev = '0' * 64
    for l in open(path).read().splitlines():
        r = json.loads(l); h = r.pop('hash')
        if r['prev'] != prev or hashlib.sha256(json.dumps(r, sort_keys=True).encode()).hexdigest() != h: return False
        prev = h
    return True


def as_of(M, i, k):
    """Blank every price after minute k of session i. Used live and by the look-ahead tests."""
    import copy
    N = copy.copy(M); N.spot = M.spot.copy(); N.fut = M.fut.copy(); N.vix = M.vix.copy(); N.opt = M.opt.copy()
    N.spot[i, k + 1:] = N.spot[i, k, 3]; N.fut[i, k + 1:] = np.nan; N.vix[i, k + 1:] = N.vix[i, k]; N.opt[M.ri[i], :, :, k + 1:] = np.nan; return N


def decide(M, i, k, rule, cfg):
    """Signals of `rule` known at the close of minute k (order minute k+1)."""
    g = Engine(as_of(M, i, k), [i], cfg); E = g.entries(rule); r = M.ri[i]
    return [dict(session=str(M.days[i]), k=int(e[1]), expiry=str(M.exp[r]), strike=int(M.K0[r] + 50 * e[2]), option_type='CE' if e[3] == 0 else 'PE', rule=rule['id'], mode='PAPER PREDICTION ONLY') for e in E if e[1] == k + 1]


class Live:
    """Read-only one-minute candles for the index and ATM +-6 strikes from the project's existing Upstox reader."""
    def __init__(s, reader, hist, today, pad=6):
        from urllib.parse import quote
        s.r, s.q, s.pad, s.today = reader, lambda x: quote(x, safe=''), pad, today; M = s.M = Market(hist); s.n = len(M.days); M.days = np.append(M.days, today)
        for a in ('spot', 'fut', 'vix'): x = getattr(M, a); setattr(M, a, np.concatenate([x[-60:], np.full((1,) + x.shape[1:], np.nan, x.dtype)]))
        M.days = M.days[-61:]; M.ri = np.append(M.ri[-60:], len(M.opt)); s.i = 60; M.opt = np.concatenate([M.opt, np.full((1,) + M.opt.shape[1:], np.nan, np.float32)]); M.vix[-1] = M.vix[-2, -1]; s.keys = None

    def candles(s, key):
        d = s.r.get(f'/v3/historical-candle/intraday/{s.q(key)}/minutes/1') or {}; return sorted(d.get('candles') or [])

    def refresh(s, k, contracts):
        """contracts: {(strike, 'CE'|'PE'): instrument_key} of the front expiry; first call fixes the strike grid."""
        M = s.M
        def put(dst, rows, cols):
            for x in rows:
                m = int(x[0][11:13]) * 60 + int(x[0][14:16]) - 555
                if 0 <= m <= k: dst[m, :cols] = x[1:1 + cols]
        put(M.spot[s.i], s.candles('NSE_INDEX|Nifty 50'), 4)
        px = float(M.spot[s.i, k, 3])
        if not px == px: return False
        M.spot[s.i, k + 1:] = px
        if s.keys is None: M.K0 = np.append(M.K0, int(round(px / 50) * 50 - 1000)); M.exp = np.append(M.exp, contracts['expiry']); M.src = np.append(M.src, 'live'); s.keys = {}
        a = int(round(px / 50) * 50)
        for st in range(a - 50 * s.pad, a + 50 * s.pad + 1, 50):
            for c, t in enumerate(('CE', 'PE')):
                y = contracts.get((st, t)); j = (st - M.K0[-1]) // 50
                if y and 0 <= j < 40: put(M.opt[-1, j, c], s.candles(y), 5)
        return True


def main():
    p = argparse.ArgumentParser(); p.add_argument('--log', required=True); p.add_argument('--history', required=True); a = p.parse_args(); H = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = json.load(open(H + '/config.json')); rule = json.load(open(H + '/frozen.json'))['version_A']
    from india_trader.upstox import UpstoxReader, load_today_master
    now = lambda: dt.datetime.now(IST); today = now().date().isoformat(); rows = [x for x in load_today_master() if x.get('segment') == 'NSE_FO' and x.get('underlying_symbol') == 'NIFTY' and x.get('instrument_type') in ('CE', 'PE')]
    from india_trader.upstox import normalize_expiry
    e = min(str(normalize_expiry(x['expiry'])) for x in rows if str(normalize_expiry(x['expiry'])) >= today); C = {(int(x['strike_price']), x['instrument_type']): x['instrument_key'] for x in rows if str(normalize_expiry(x['expiry'])) == e}; C['expiry'] = e; L = Live(UpstoxReader(), a.history, today); done = -1
    while True:
        t = now(); k = t.hour * 60 + t.minute - 556
        if k >= 345: break
        if k >= 10 and k != done and t.second >= 2:
            done = k
            if L.refresh(k, C):
                for d in decide(L.M, L.i, k, rule, cfg): print(append(a.log, d, now()))
        time.sleep(1)


if __name__ == '__main__': main()
