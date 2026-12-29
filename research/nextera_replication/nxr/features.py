"""Direction-signed features, value at minute k uses closes <= k. Shape [sessions, 375, 2] (0 = CE view, 1 = PE view)."""
import numpy as np, pandas as pd
from .signals import ema, sma, _roll, _st

DESC = dict(mv1='1-min NIFTY move toward the trade, in 5-min ATR', mv5='5-min move toward the trade, in 5-min ATR', mv15='15-min move toward the trade, in 5-min ATR', mv30='30-min move toward the trade, in 5-min ATR',
    twap='distance from session average price on the trade side, in ATR', ema1='EMA9 minus EMA21 on 1 min, trade side, in ATR', ema5='EMA9 minus EMA21 on 5 min, trade side, in ATR', ema15='EMA9 minus EMA21 on 15 min, trade side, in ATR',
    rsi1='RSI14 on 1 min, trade side', rsi5='RSI14 on 5 min, trade side', brk20='distance beyond the last 20-min extreme, trade side, in ATR', rng='position in today\'s range, trade side (1 = extreme)',
    openmv='move since the open toward the trade, in ATR', p1='1-min premium change %', p5='5-min premium change %', p15='15-min premium change %', pbrk20='premium vs its last 20-min high %', pvwap='premium vs its session VWAP %', prsi='RSI14 of premium on 1 min',
    rvol='option 5-min volume / its last 100-min average', frvol='future 5-min volume / its last 100-min average', fvwap='future vs session VWAP, trade side, in ATR', strad5='5-min change of CE+PE premium %', vix30='30-min change of India VIX %', atrx='5-min ATR / session average ATR', prem='ATM-1 premium, points')


def build(g):
    M, s = g.M, g.s; n = len(s); F = {}; S = g.spot; T = lambda a: np.asarray(a, float).reshape(-1, 375)[s]
    c = S.bars(1)[3]; h, l = S.bars(1)[1:3]; at = T(S.state(S.atr(5, 14), 5)); at = np.maximum(at, 1.0); sg = lambda a: np.stack([a, -a], 2)
    mv = lambda x, w: np.concatenate([np.zeros((len(x), w)), x[:, w:] - x[:, :-w]], 1)
    C = T(c)
    for w in (1, 5, 15, 30): F[f'mv{w}'] = sg(mv(C, w) / at)
    F['twap'] = sg((C - T(S.vwap(1))) / at); F['openmv'] = sg((C - M.spot[s, :1, 0]) / at)
    for tf in (1, 5, 15):
        q = S.bars(tf)[3]; F[f'ema{tf}'] = sg(S.state(ema(q, 9) - ema(q, 21), tf)[0][s] / at)
    for tf in (1, 5): r = S.state(S.rsi(tf, 14), tf)[0][s]; F[f'rsi{tf}'] = np.stack([r, 100 - r], 2)
    hh, ll = T(_roll(h, 20, True)), T(_roll(l, 20, False)); F['brk20'] = np.stack([(C - hh) / at, (ll - C) / at], 2)
    H, L = np.maximum.accumulate(M.spot[s, :, 1], 1), np.minimum.accumulate(M.spot[s, :, 2], 1); r = (C - L) / np.maximum(H - L, 1); F['rng'] = np.stack([r, 1 - r], 2)
    O = g.opt; oc, oh, _, ov = (O.bars(1)[3].reshape(-1, 2, 375), O.bars(1)[1].reshape(-1, 2, 375), 0, O.bars(1)[4].reshape(-1, 2, 375))
    fl = lambda a: a.reshape(len(a), -1); P = fl(oc); a5 = sma(fl(ov), 5); a100 = sma(fl(ov), 100); vw = O.vwap(1); rs = O.rsi(1, 14); hi = _roll(fl(oh), 20, True)
    ch = lambda w: 100 * (P / np.maximum(np.c_[P[:, :1].repeat(w, 1), P[:, :-w]], .05) - 1)
    src = dict(p1=ch(1), p5=ch(5), p15=ch(15), pbrk20=100 * (P / np.maximum(hi, .05) - 1), pvwap=100 * (P / np.maximum(vw, .05) - 1), prsi=rs, rvol=a5 / np.maximum(a100, 1), prem=P)
    a = np.clip(g.atmk, 1, 38); i, k = np.indices(a.shape)
    for nm, x in src.items(): x = x[:, 375:].reshape(n, 40, 2, 375); F[nm] = np.stack([x[i, a - 1, 0, k], x[i, a + 1, 1, k]], 2)
    st = P[:, 375:].reshape(n, 40, 2, 375); q = np.stack([st[i, a, 0, k], st[i, a, 1, k]], 2).sum(2)
    def lagst(w):
        z = np.full_like(q, np.nan)
        for y in range(w, 375): j = a[:, y]; z[:, y] = st[np.arange(n), j, 0, y - w] + st[np.arange(n), j, 1, y - w]
        return z
    x = 100 * (q / np.maximum(lagst(5), 1) - 1); F['strad5'] = np.stack([x, x], 2)
    f = g.fut; fv = f.bars(1)[4]; ok = M.fut_ok[s][:, None]; x = np.where(ok, T(sma(fv, 5) / np.maximum(sma(fv, 100), 1)), np.nan); F['frvol'] = np.stack([x, x], 2)
    F['fvwap'] = sg(np.where(ok, (T(f.bars(1)[3]) - T(f.vwap(1))) / at, np.nan))
    v = M.vix[s].astype(float); x = 100 * mv(v, 30) / v; F['vix30'] = np.stack([x, x], 2); m = np.cumsum(at, 1) / np.arange(1, 376); F['atrx'] = np.stack([at / m] * 2, 2)
    return F
