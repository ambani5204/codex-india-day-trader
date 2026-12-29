"""Rule -> predictions. Used identically for discovery, validation, sealed and five-year runs."""
import json
import numpy as np, pandas as pd
from .signals import Src, trigger, intrabar, ema, _st
from .replay import entries_single, entries_each, walk

EACH_NEAR = (0, 2)


class Engine:
    def __init__(g, M, sess, cfg):
        """M market, sess = indices into M.days with option prices."""
        g.M, g.s, g.cfg = M, np.asarray(sess), cfg; g.spot = M.spot_src(); g._f = g._o = g._t = None; g.cache = {}
        g.atmk = np.array([[M.atm(i, k) for k in range(375)] for i in g.s]); g.flt = {}
        c1 = g.spot.bars(1)[3]; g.twap = (c1 > g.spot.vwap(1)).reshape(-1, 375)

    @property
    def fut(g):
        if g._f is None: g._f = g.M.fut_src()
        return g._f

    @property
    def opt(g):
        if g._o is None: g._o = g.M.opt_src(g.s)
        return g._o

    @property
    def straddle(g):
        if g._t is None:
            X = g.opt.X.reshape(len(g.s), 40, 2, 2, 375, 5); j = np.clip(g.atmk[:, 0], 0, 39)
            Y = X[np.arange(len(g.s)), j].sum(1); Y[..., 1] = np.maximum(Y[..., 0], Y[..., 3]); Y[..., 2] = np.minimum(Y[..., 0], Y[..., 3]); g._t = Src(Y)
        return g._t

    def sig(g, c):
        """(up, dn) [sessions,375] or, for src=each, (up over contracts, None)."""
        if c['trig'] == 'cond': return g.cond(c['p'])
        key = json.dumps([c['src'], c['trig'], c['p'], c['tf'], c['timing']])
        if key in g.cache: return g.cache[key]
        S = dict(spot=lambda: g.spot, fut=lambda: g.fut, atm=lambda: g.opt, each=lambda: g.opt, straddle=lambda: g.straddle)[c['src']]()
        p = c['p'] if c['trig'] != 'clock' else [c['p'][0]]
        u, d = intrabar(S, c['trig'], p) if c['timing'] == 'intrabar' else trigger(S, c['trig'], c['tf'], p)
        n = len(g.s)
        if c['src'] in ('spot', 'fut'):
            u, d = u[0][g.s], d[0][g.s]
            if c['src'] == 'fut': ok = g.M.fut_ok[g.s][:, None]; u, d = u & ok, d & ok
            if c['trig'] == 'clock': t = g.twap[g.s]; u, d = u & t, d & ~t
        elif c['src'] == 'atm':
            v = u[:, 1].reshape(n, 40, 2, 375); lag = c['timing'] == 'close'; a = g.atmk if lag else np.c_[g.atmk[:, :1], g.atmk[:, :-1]]
            ok = (a >= 0) & (a < 40); a = np.clip(a, 0, 39); i, k = np.indices(a.shape); u, d = v[i, a, 0, k] & ok, v[i, a, 1, k] & ok
        elif c['src'] == 'straddle': t = g.twap[g.s]; w = (u | False)[:, 1]; u, d = w & t, w & ~t
        else: u, d = u[:, 1], None
        r = (u, d)
        if len(g.cache) < 400: g.cache[key] = r
        return r

    def cond(g, conds):
        """Fires in the first minute where every [feature, op, threshold] holds (edge trigger, per direction)."""
        if not hasattr(g, 'F'): from .features import build; g.F = build(g)
        a = np.ones((len(g.s), 375, 2), bool)
        for f, op, t in conds:
            v = g.F[f]; a &= (v > t) if op == '>' else (v <= t)
        e = a.copy(); e[:, 1:] &= ~a[:, :-1]; e[:, 0] = False
        return e[:, :, 0], e[:, :, 1]

    def side(g, name):
        """Trend filter: +1/-1/0 per session minute, last completed bar only."""
        if name in g.flt: return g.flt[name]
        s = g.spot
        if name == 'twap': x = np.where(g.twap, 1, -1)
        elif name.startswith('ema'):          # ema9_21@15
            q, tf = name[3:].split('@'); f, w = map(int, q.split('_')); c = s.bars(int(tf))[3]; x = s.state(np.sign(ema(c, f) - ema(c, w)), int(tf))[0]
        elif name.startswith('st'):
            tf = int(name.split('@')[1]); b = s.bars(tf); x = s.state(_st(b[1], b[2], b[3], s.atr(tf, 10), 3.0).astype(float), tf)[0]
        elif name == 'open': x = np.where(g.M.spot[:, :, 3] > g.M.spot[:, :1, 0], 1, -1)
        g.flt[name] = x[g.s]; return g.flt[name]

    def entries(g, c):
        lag = 1 if c['timing'] == 'close' else 0; u, d = g.sig(c)
        if c['src'] == 'each':
            if c.get('filters'):
                u = u.copy().reshape(len(g.s), 40, 2, 375)
                for f in c['filters']: t = g.shift(g.side(f), lag); u[:, :, 0] &= (t > 0)[:, None]; u[:, :, 1] &= (t < 0)[:, None]
                u = u.reshape(-1, 375)
            return entries_each(g.M, g.s, u, c.get('near', EACH_NEAR), lag)
        for f in c.get('filters', []): t = g.shift(g.side(f), lag); u, d = u & (t > 0), d & (t < 0)
        return entries_single(g.M, g.s, u, d, c.get('contract', ['itm', 1]), lag)

    @staticmethod
    def shift(t, lag): return t if lag else np.c_[np.zeros((len(t), 1)), t[:, :-1]]

    def run(g, c, E=None):
        E = g.entries(c) if E is None else E; w = c.get('window', [10, 345]); ex = np.array(g.cfg['exits'][c.get('exit', 'X1')], float)
        return walk(E, g.M.opt, g.M.ri, ex, c.get('max_open', 1 if c['src'] != 'each' else 20), c.get('cooldown', 0), c.get('max_day', 99), True, w[0], w[1])

    def frame(g, W):
        M = g.M; s = W[:, 0].astype(int); r = M.ri[s]
        return pd.DataFrame(dict(session=M.days[s], k=W[:, 1].astype(int), expiry=M.exp[r], strike=M.K0[r] + 50 * W[:, 2].astype(int),
            option_type=np.where(W[:, 3] == 0, 'CE', 'PE'), side='BUY', action='OPEN', fill_k=W[:, 4].astype(int), price=W[:, 5].round(2),
            exit_k=W[:, 6].astype(int), exit_price=W[:, 7].round(2), exit_reason=np.array(['', 'stop', 'target', 'time', 'data end'])[W[:, 8].astype(int)]))
