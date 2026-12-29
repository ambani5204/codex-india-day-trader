"""Causal signal library. Works on bars [M, days, 375, OHLCV]; every value at minute k uses minutes <= k only.

A trigger returns (up, dn) booleans [M, days, 375]: True at minute k means "known at the close of minute k".
The order can go in at minute k+1 at the earliest. `intrabar` triggers compare minute k's high/low with a level
fixed before k began, so the order can go in during minute k.
"""
import numpy as np
from scipy.signal import lfilter
from numba import njit

NM = 375


@njit(cache=True)
def _ffill(a):
    for i in range(a.shape[0]):
        last = np.nan
        for j in range(a.shape[1]):
            if a[i, j] == a[i, j]: last = a[i, j]
            else: a[i, j] = last
    return a


@njit(cache=True)
def _roll(a, n, mx):          # max/min of the n values BEFORE j
    M, T = a.shape; r = np.full((M, T), np.nan)
    for i in range(M):
        for j in range(n, T):
            v = a[i, j - n]
            for q in range(j - n + 1, j):
                x = a[i, q]
                if (mx and x > v) or (not mx and x < v): v = x
            r[i, j] = v
    return r


@njit(cache=True)
def _st(h, l, c, atr, m):
    M, T = c.shape; d = np.ones((M, T), np.int8)
    for i in range(M):
        up = lo = np.nan
        for j in range(T):
            if not (atr[i, j] == atr[i, j]): continue
            mid = (h[i, j] + l[i, j]) / 2; bu = mid + m * atr[i, j]; bl = mid - m * atr[i, j]
            pc = c[i, j - 1] if j else c[i, j]
            up = bu if not (up == up) or bu < up or pc > up else up
            lo = bl if not (lo == lo) or bl > lo or pc < lo else lo
            pd = d[i, j - 1] if j else 1
            d[i, j] = (-1 if c[i, j] < lo else 1) if pd == 1 else (1 if c[i, j] > up else -1)
    return d


def ema(x, n, a=None):
    a = 2 / (n + 1) if a is None else a
    x = np.nan_to_num(x, nan=0.0); z = x[:, :1] * (1 - a)
    return lfilter([a], [1, a - 1], x, axis=1, zi=z)[0]


def sma(x, n):
    c = np.cumsum(np.nan_to_num(x), 1); r = np.full(x.shape, np.nan); r[:, n - 1:] = c[:, n - 1:]; r[:, n:] -= c[:, :-n]; return r / n


def cross(a, b):
    x = a > b; p = np.zeros_like(x); p[:, 1:] = x[:, :-1]; y = a < b; q = np.zeros_like(y); q[:, 1:] = y[:, :-1]
    u = x & ~p; d = y & ~q; u[:, 0] = d[:, 0] = False
    return u, d


class Src:
    """One price source; caches resampled bars and indicators."""
    def __init__(s, X):
        s.M, s.nd = X.shape[:2]; s.X = X.astype(float); s.c = {}

    def bars(s, tf):
        if ('b', tf) in s.c: return s.c['b', tf]
        nb = -(-NM // tf); M, nd = s.M, s.nd; o = np.empty((M, nd, nb)); h, l, c, v = (np.empty_like(o) for _ in range(4))
        with np.errstate(all='ignore'):
            import warnings; warnings.simplefilter('ignore')
            for b in range(nb):
                w = s.X[:, :, b * tf:(b + 1) * tf]
                o[:, :, b] = w[:, :, 0, 0]; h[:, :, b] = np.nanmax(w[..., 1], 2); l[:, :, b] = np.nanmin(w[..., 2], 2)
                q = w[..., 3]; c[:, :, b] = q[:, :, -1]; v[:, :, b] = np.nansum(w[..., 4], 2)
                bad = np.isnan(c[:, :, b]); c[:, :, b] = np.where(bad, np.nanmax(np.where(np.arange(q.shape[2]) == (~np.isnan(q) * np.arange(q.shape[2])).max(2)[..., None], q, np.nan), 2), c[:, :, b])
        r = [a.reshape(M, nd * nb) for a in (o, h, l, c, v)]
        cc = _ffill(r[3].copy()); r = [np.where(np.isnan(a), cc, a) for a in r[:3]] + [cc, r[4]]
        s.c['b', tf] = r + [nb]; return s.c['b', tf]

    def tr(s, tf):
        o, h, l, c, v, nb = s.bars(tf); p = np.c_[c[:, :1], c[:, :-1]]
        return np.maximum(h - l, np.maximum(abs(h - p), abs(l - p)))

    def atr(s, tf, n): 
        k = ('atr', tf, n)
        if k not in s.c: s.c[k] = ema(s.tr(tf), n, 1 / n)
        return s.c[k]

    def rsi(s, tf, n):
        k = ('rsi', tf, n)
        if k not in s.c:
            c = s.bars(tf)[3]; d = np.diff(c, axis=1, prepend=c[:, :1])
            u = ema(np.maximum(d, 0), n, 1 / n); w = ema(np.maximum(-d, 0), n, 1 / n); s.c[k] = 100 * u / np.maximum(u + w, 1e-9)
        return s.c[k]

    def vwap(s, tf):          # session VWAP; equal weights when the source has no volume (index)
        k = ('vw', tf)
        if k not in s.c:
            o, h, l, c, v, nb = s.bars(tf); t = ((h + l + c) / 3).reshape(s.M, s.nd, nb); w = v.reshape(s.M, s.nd, nb)
            w = np.where(np.nansum(w, 2, keepdims=True) > 0, w, 1.0); s.c[k] = (np.cumsum(t * w, 2) / np.maximum(np.cumsum(w, 2), 1e-9)).reshape(s.M, -1)
        return s.c[k]

    def day(s, tf):           # bar index in session, session index
        nb = s.bars(tf)[5]; return np.tile(np.arange(nb), s.nd)[None], np.repeat(np.arange(s.nd), nb)[None]

    def to_min(s, a, tf):     # event known at the bar's last minute
        nb = s.bars(tf)[5]; r = np.zeros((s.M, s.nd, NM), bool); e = np.minimum((np.arange(nb) + 1) * tf, NM) - 1
        r[:, :, e] = a.reshape(s.M, s.nd, nb); return r

    def state(s, a, tf):      # value of the last COMPLETED bar at every minute
        nb = s.bars(tf)[5]; q = np.arange(s.nd * NM).reshape(s.nd, NM); k = np.arange(NM); done = (k + 1) // tf
        done = np.where(k == NM - 1, nb, done); i = (np.arange(s.nd)[:, None] * nb + done - 1).ravel()
        r = np.where(i >= 0, a[:, np.maximum(i, 0)], 0); return r.reshape(s.M, s.nd, NM)


def levels(s):                # previous-session high/low/close -> per-day levels [M, nd]
    h, l, c = (np.nanmax(s.X[..., 1], 2), np.nanmin(s.X[..., 2], 2), s.bars(1)[3].reshape(s.M, s.nd, NM)[:, :, -1])
    sh = lambda a: np.concatenate([np.full((s.M, 1), np.nan), a[:, :-1]], 1); H, L, C = sh(h), sh(l), sh(c)
    P = (H + L + C) / 3; B = (H + L) / 2; T = 2 * P - B; R = H - L
    return dict(pdh=H, pdl=L, piv=P, tc=np.maximum(T, B), bc=np.minimum(T, B), r1=2 * P - L, s1=2 * P - H,
                f382u=P + .382 * R, f382d=P - .382 * R, f618u=P + .618 * R, f618d=P - .618 * R)


def trigger(s, name, tf, p):
    """(up, dn) at minute resolution. p = parameters. Formulas mirror the usual chart definitions."""
    o, h, l, c, v, nb = s.bars(tf); bi, di = s.day(tf); M = s.M
    if name == 'ema_cross': u, d = cross(ema(c, p[0]), ema(c, p[1]))
    elif name == 'price_ema': u, d = cross(c, ema(c, p[0]))
    elif name == 'pullback':
        f, w = ema(c, p[0]), ema(c, p[1]); u = (f > w) & (l <= f) & (c > f) & (c > o); d = (f < w) & (h >= f) & (c < f) & (c < o)
    elif name == 'ema_slope':
        e = ema(c, p[0]); a = s.atr(tf, 14); q = np.zeros_like(e); q[:, 3:] = (e[:, 3:] - e[:, :-3]) / np.maximum(a[:, 3:], 1e-9)
        u, _ = cross(q, np.full_like(q, p[1])); _, d = cross(q, np.full_like(q, -p[1]))
    elif name == 'supertrend': x = _st(h, l, c, s.atr(tf, p[0]), p[1]).astype(float); u, d = cross(x, np.zeros_like(x))
    elif name == 'donchian':
        a, b = _roll(h, p[0], True), _roll(l, p[0], False); u = c > a; d = c < b
        pu = np.zeros_like(u); pu[:, 1:] = u[:, :-1]; pd = np.zeros_like(d); pd[:, 1:] = d[:, :-1]; u &= ~pu; d &= ~pd
    elif name == 'orb':
        n = max(1, p[0] // tf); r = lambda a: a.reshape(M, s.nd, nb)
        a = np.repeat(r(h)[:, :, :n].max(2), nb, 1); b = np.repeat(r(l)[:, :, :n].min(2), nb, 1); u, _ = cross(c, a); _, d = cross(c, b)
        if len(p) > 1 and p[1] == 'fail': u2, _ = cross(c, b); _, d2 = cross(c, a); u, d = u2, d2
        if len(p) > 1 and p[1] == 'retest': u = (l <= a) & (c > a) & (c > o); d = (h >= b) & (c < b) & (c < o)
        u &= bi >= n; d &= bi >= n
    elif name == 'level':
        L = levels(s); a, b = (np.repeat(L[x], nb, 1) for x in p[:2]); u, _ = cross(c, a); _, d = cross(c, b)
        if len(p) > 2: u2, _ = cross(c, b); _, d2 = cross(c, a); u, d = u2, d2
    elif name == 'inside':
        ph, pl = (np.concatenate([a[:, :2] * np.nan, a[:, :-2]], 1) for a in (h, l)); ih, il = (np.concatenate([a[:, :1] * np.nan, a[:, :-1]], 1) for a in (h, l))
        i = (ih <= ph) & (il >= pl); u = i & (c > ih); d = i & (c < il)
    elif name == 'three':
        g = (c > o); r = (c < o); s1 = lambda a, n: np.concatenate([np.zeros((M, n), bool), a[:, :-n]], 1)
        u = g & s1(g, 1) & s1(g, 2) & ~s1(g, 3); d = r & s1(r, 1) & s1(r, 2) & ~s1(r, 3)
    elif name == 'swing':      # fractal of 2 bars each side, usable only after confirmation
        n = p[0]; H = np.full_like(h, np.nan); Lw = H.copy(); mid = slice(n, h.shape[1] - n)
        a, b = _roll(h, n, True), _roll(l, n, False); fh = np.full_like(h, np.nan); fl = fh.copy()
        for j in range(2 * n, h.shape[1]):
            q = j - n; ok = h[:, q] >= h[:, q - n:j + 1].max(1); fh[ok, j] = h[ok, q]; ok = l[:, q] <= l[:, q - n:j + 1].min(1); fl[ok, j] = l[ok, q]
        fh, fl = _ffill(fh), _ffill(fl); pc = np.c_[c[:, :1], c[:, :-1]]; u = (c > fh) & (pc <= fh); d = (c < fl) & (pc >= fl)
    elif name == 'rsi': x = s.rsi(tf, p[0]); u, _ = cross(x, np.full_like(x, p[1])); _, d = cross(x, np.full_like(x, p[2]))
    elif name == 'macd':
        m = ema(c, 12) - ema(c, 26); u, d = cross(m, ema(m, 9) if p[0] == 'sig' else np.zeros_like(m))
    elif name == 'adx':
        ph, pl = np.c_[h[:, :1], h[:, :-1]], np.c_[l[:, :1], l[:, :-1]]; a, b = h - ph, pl - l; pdm = np.where((a > b) & (a > 0), a, 0); ndm = np.where((b > a) & (b > 0), b, 0)
        t = np.maximum(ema(s.tr(tf), 14, 1 / 14), 1e-9); pi, ni = ema(pdm, 14, 1 / 14) / t, ema(ndm, 14, 1 / 14) / t; ax = ema(abs(pi - ni) / np.maximum(pi + ni, 1e-9), 14, 1 / 14) * 100
        x, y = (pi > ni) & (ax > p[0]), (ni > pi) & (ax > p[0]); z = np.zeros_like(c); u, _ = cross(x.astype(float), z); d, _ = cross(y.astype(float), z)
    elif name == 'vwap': u, d = cross(c, s.vwap(tf))
    elif name == 'boll':
        m = sma(c, 20); q = np.sqrt(np.maximum(sma(c * c, 20) - m * m, 0)); a, b = m + p[0] * q, m - p[0] * q
        if p[1] == 'break': u, _ = cross(c, a); _, d = cross(c, b)
        else: u, _ = cross(c, b); _, d = cross(c, a)
    elif name == 'expand':
        a = np.c_[np.full((M, 1), np.inf), s.atr(tf, 14)[:, :-1]]; b = (h - l) > p[0] * a; m = (h + l) / 2; u = b & (c > m) & (c > o); d = b & (c < m) & (c < o)
    elif name == 'relvol':
        a = np.c_[np.full((M, 1), np.inf), sma(v, 20)[:, :-1]]; b = v > p[0] * a; u = b & (c > o); d = b & (c < o)
    elif name == 'burst':
        a = np.zeros_like(c); a[:, p[0]:] = c[:, p[0]:] - c[:, :-p[0]]; q = p[1] * s.atr(tf, 14); u, _ = cross(a, q); _, d = cross(a, -q)
    elif name == 'clock': u = d = np.isin(bi * tf + tf - 1, p[0]) & np.ones((M, 1), bool)
    else: raise KeyError(name)
    if tf < 60: pass
    return s.to_min(u, tf), s.to_min(d, tf)


def intrabar(s, name, p):
    """Level break seen inside minute k; the level is fixed at the close of k-1."""
    o, h, l, c, v, nb = s.bars(1); M = s.M
    if name == 'donchian': a, b = _roll(h, p[0], True), _roll(l, p[0], False)
    elif name == 'orb':
        r = lambda x: x.reshape(M, s.nd, NM); a = np.repeat(r(h)[:, :, :p[0]].max(2), NM, 1); b = np.repeat(r(l)[:, :, :p[0]].min(2), NM, 1)
    elif name == 'level': L = levels(s); a, b = (np.repeat(L[x], NM, 1) for x in p[:2])
    elif name == 'dayhl':
        r = lambda x: x.reshape(M, s.nd, NM); a = np.concatenate([np.full((M, s.nd, 1), np.nan), np.maximum.accumulate(r(h), 2)[:, :, :-1]], 2).reshape(M, -1)
        b = np.concatenate([np.full((M, s.nd, 1), np.nan), np.minimum.accumulate(r(l), 2)[:, :, :-1]], 2).reshape(M, -1)
    pc = np.c_[c[:, :1], c[:, :-1]]; k = np.tile(np.arange(NM), s.nd)[None]; ok = k >= (p[0] if name == 'orb' else 1)
    u = (h > a) & (pc <= a) & ok; d = (l < b) & (pc >= b) & ok
    return u.reshape(M, s.nd, NM), d.reshape(M, s.nd, NM)
