"""Build local market arrays (no trade evidence is read here).

spot[D,375,4]  NIFTY 1-min OHLC            vix[D,375]  India VIX close (previous value carried)
fut[D,375,5]   front-month future OHLCV    opt[R,40,2,375,5]  front-expiry option OHLCV (CE=0, PE=1)
front expiry = nearest expiry on or after the session date (expiry day trades the expiring contract).
"""
import glob, gzip, json, os, sys
import numpy as np, pandas as pd

NS, NM = 40, 375


def minute(ts):
    return ts.str[11:13].astype(int) * 60 + ts.str[14:16].astype(int) - 555


def grid(g, cols):
    return g.drop_duplicates('k', keep='last').set_index('k')[cols].reindex(range(NM)).to_numpy(np.float32)


def main(cfg):
    J, R, OUT = cfg['private_dir'], cfg['refit_dir'], cfg['work_dir']
    s = pd.read_csv(cfg['spot_csv'], header=None, names=['ts', 'o', 'h', 'l', 'c'])
    g = pd.read_csv(f'{J}/research/nextera/nifty_1m_dec.csv.gz')[['ts', 'o', 'h', 'l', 'c']]
    g = g[g.ts.str[:10].isin(cfg['spot_gap_sessions'])]
    s = s[~s.ts.str[:10].isin(cfg['spot_gap_sessions'])]
    s = pd.concat([s, g]); s['d'] = s.ts.str[:10]; s['k'] = minute(s.ts)
    s = s[(s.k >= 0) & (s.k < NM)]
    days, spot, dropped = [], [], {}
    for d, x in s.groupby('d'):
        if len(x) < 370:
            dropped[d] = len(x); continue
        a = pd.DataFrame(grid(x, list('ohlc')), columns=list('ohlc')); a['c'] = a.c.ffill().bfill()
        for c in 'ohl': a[c] = a[c].fillna(a.c)
        days.append(d); spot.append(a.to_numpy(np.float32))
    spot = np.array(spot); ix = {d: i for i, d in enumerate(days)}
    v = pd.read_csv(f'{J}/research/nextera/vix_1m.csv.gz'); v['d'] = v.ts.str[:10]; v['k'] = minute(v.ts)
    vix = np.full((len(days), NM), np.nan, np.float32); v = v[(v.k >= 0) & (v.k < NM) & v.d.isin(ix)]
    vix[v.d.map(ix), v.k] = v.c
    vix = pd.Series(vix.ravel()).ffill().to_numpy(np.float32).reshape(vix.shape)
    fut = np.full((len(days), NM, 5), np.nan, np.float32)
    parts = [pd.read_csv(x) for x in sorted(glob.glob(f'{J}/research/nextera/nifty_fut_1m*.csv.gz'))]
    if parts:
        f = pd.concat(parts); f['d'] = f.ts.str[:10]; f['k'] = minute(f.ts)
        f = f[(f.k >= 0) & (f.k < NM) & f.d.isin(ix)]
        f = f[f.expiry == f.groupby('d').expiry.transform('min')]
        fut[f.d.map(ix), f.k] = f[list('ohlcv')].to_numpy(np.float32)
    files = {os.path.basename(p)[:10]: p for p in glob.glob(f'{J}/research/options_v2/NIFTY/*.csv.gz')}
    for p in glob.glob(f'{J}/research/nextera/opt_*.csv.gz'): files[os.path.basename(p)[4:14]] = p
    exps = sorted(set(files) | set(cfg['tick_expiry'].values()))
    first = min(files)
    front = {d: next(e for e in exps if e >= d) for d in days if d > cfg['options_from']}
    ri = np.full(len(days), -1, int); opt, K0, E, src = [], [], [], []
    def add(d, x, source):
        i = ix[d]; k0 = int(round(float(spot[i, :, 3].mean()) / 50) * 50 - NS // 2 * 50)
        c = np.full((NS, 2, NM, 5), np.nan, np.float32); j = ((x.strike - k0) / 50).round().astype(int).to_numpy()
        m = (j >= 0) & (j < NS); c[j[m], (x.type == 'PE').to_numpy(int)[m], x.k.to_numpy()[m]] = x[list('ohlcv')].to_numpy(np.float32)[m]
        ri[i] = len(opt); opt.append(c); K0.append(k0); E.append(front[d]); src.append(source)
    for e in sorted(set(front.values())):
        ds = [d for d in days if front.get(d) == e]
        if e in files:
            x = pd.read_csv(files[e]); x['d'] = x.ts.str[:10]; x['k'] = minute(x.ts); x = x[(x.k >= 0) & (x.k < NM)]
            for d, y in x[x.d.isin(ds)].groupby('d'):
                if len(y) > 2000: add(d, y, 'candle')
        for d in ds:
            p = f'{R}/{d}.pkl'
            if ri[ix[d]] >= 0 or not os.path.exists(p): continue
            m = {k: v for k, v in json.load(open(f'{R}/{d}.meta.json')).items() if v['expiry'] == e}
            t = pd.read_pickle(p); t = t[t.key.isin(m) & (t.ltp > 0)].copy(); t['k'] = t.t.dt.hour * 60 + t.t.dt.minute - 555
            q = t.groupby(['key', 'k']); y = q.ltp.ohlc(); y.columns = list('ohlc'); y['v'] = q.vtt.last()
            y = y.reset_index(); y['v'] = y.groupby('key').v.diff().clip(lower=0).fillna(0)
            y['strike'] = y.key.map(lambda z: m[z]['strike']); y['type'] = y.key.map(lambda z: m[z]['type']); add(d, y, 'ticks')
    np.savez(f'{OUT}/market.npz', days=np.array(days), spot=spot, vix=vix, fut=fut, ri=ri, opt=np.array(opt), K0=np.array(K0), expiry=np.array(E), src=np.array(src))
    miss = [d for d in front if ri[ix[d]] < 0]
    json.dump(dict(sessions=len(days), first=days[0], last=days[-1], dropped_partial=dropped, option_sessions=len(opt),
                   option_first=min(d for d in days if ri[ix[d]] >= 0), option_missing=miss,
                   futures_sessions=int((~np.isnan(fut[:, 0, 3])).sum())), open(f'{OUT}/coverage.json', 'w'), indent=1)
    print(open(f'{OUT}/coverage.json').read())
