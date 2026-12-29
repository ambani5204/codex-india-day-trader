"""Rupee replay with real option prices, point-in-time lots and fees. Version A is never changed here."""
import json
import numpy as np, pandas as pd
from .market import Market
from .engine import Engine
from .replay import exit_scan, FORCE
from .signals import _roll, ema


def lot_size(expiry): return 25 if expiry <= '2024-12-26' else 75 if expiry <= '2025-12-30' else 65


def fees(buy, sell, qty, day):
    """One long-option round trip: Rs 20 + 20 brokerage, STT on the sale, exchange, SEBI, GST, stamp duty (estimates)."""
    b, s = buy * qty, sell * qty; stt = round(s * (.0015 if day >= '2026-04-01' else .001 if day >= '2024-10-01' else .000625)); ex = (b + s) * .0003553; se = (b + s) * 1e-6
    return 40 + stt + ex + se + .18 * (40 + ex + se) + b * .00003


def candidates(cfg, path, A, first, last, size=45):
    """All raw entry signals of the rule per session, in chunks, with the decision-time values the B filters need."""
    z = np.load(path); days = z['days'].astype(str); ri = z['ri']; want = [d for d, r in zip(days, ri) if r >= 0 and first <= d <= last]; vd = pd.Series(z['vix'][:, -1].astype(float), index=days); med = vd.shift(1).rolling(60).median(); R = []
    for a in range(0, len(want), size):
        w = want[a:a + size]; M = Market(path, w[0], w[-1], warm=20); ix = {d: i for i, d in enumerate(M.days)}; g = Engine(M, [ix[d] for d in w], cfg)
        for s, k, j, cp, f in g.entries(A):
            c = M.opt[M.ri[s], j, cp]; d = M.days[s]; r = M.ri[s]
            R.append((d, k, j, cp, f, int(r), M.exp[r], int(M.K0[r] + 50 * j), float(M.vix[s, k - 1]), float(med[d]), float(np.nansum(c[max(0, k - 5):k, 4]))))
        del g, M
    return want, pd.DataFrame(R, columns=['session', 'k', 'j', 'cp', 'f', 'r', 'expiry', 'strike', 'vix', 'vix_med', 'vol5']), z['opt']


def trades(C, opt, ex, slip=.5, delay=0, max_day=99, last=345, vix=False, vol=0):
    ex = np.array(ex, float); T = []; day = None; busy = -1; n = 0; noquote = 0
    for x in C.itertuples():
        if x.session != day: day, busy, n = x.session, -1, 0
        if x.k < 10 or x.k >= last or x.k <= busy or n >= max_day: continue
        if vix and not x.vix <= x.vix_med: continue
        if vol and x.vol5 < vol * lot_size(x.expiry): continue
        f = x.f + delay
        if f >= FORCE: continue
        c = opt[x.r, x.j, x.cp]; px = c[f, 0]
        if not px == px: noquote += 1; continue
        e, p, why = exit_scan(c, f, px, ex); busy = e; n += 1; q = lot_size(x.expiry); b, s = px + slip, max(p - slip, .05); fe = fees(b, s, q, x.session)
        T.append((x.session, x.k, f, e, x.expiry, x.strike, 'CE' if x.cp == 0 else 'PE', q, round(float(b), 2), round(float(s), 2), int(why), (s - b) * q, fe, (s - b) * q - fe))
    return pd.DataFrame(T, columns=['session', 'signal_k', 'fill_k', 'exit_k', 'expiry', 'strike', 'type', 'qty', 'buy', 'sell', 'why', 'gross', 'fees', 'net']), noquote


def account(T, days, cash=40000.):
    """Sequential cash account, one lot, no top-ups. Returns daily equity, taken flags and peak capital used."""
    eq = []; ok = np.zeros(len(T), bool); peak = 0; by = {d: g for d, g in T.groupby('session')}
    for d in days:
        for t in (by[d].itertuples() if d in by else ()):
            need = t.buy * t.qty + 50
            if need > cash: continue
            ok[t.Index] = True; peak = max(peak, need); cash += t.net
        eq.append(cash)
    return pd.Series(eq, index=days), ok, peak


def summary(T, days, start=40000.):
    d = T.groupby('session').net.sum().reindex(days, fill_value=0.); e = start + d.cumsum(); hi = np.maximum(e.cummax(), start); dd = hi - e; w = T[T.net > 0].net; l = T[T.net <= 0].net; s = m = 0
    for x in T.net: s = s + 1 if x <= 0 else 0; m = max(m, s)
    return dict(sessions=len(days), trades=len(T), win_rate=round(100 * len(w) / max(len(T), 1), 1), gross=round(T.gross.sum()), costs=round(T.fees.sum()), net=round(T.net.sum()), avg_win=round(w.mean()) if len(w) else 0, avg_loss=round(l.mean()) if len(l) else 0,
                expectancy=round(T.net.mean(), 1) if len(T) else 0, profit_factor=round(w.sum() / max(-l.sum(), 1), 2), max_dd=round(dd.max()), max_dd_pct=round(100 * (dd / hi).max(), 1), worst_day=round(d.min()), losing_streak=m, opening=round(start), closing=round(e.iloc[-1]) if len(e) else round(start),
                net_without_best5=round(d.sum() - d.nlargest(5).sum()), max_premium=round((T.buy * T.qty).max()) if len(T) else 0)


def index_behaviour(path):
    """Five years, index only: the spot part of version A (5-min push, trend side, 20-min break). Option returns: unavailable before Oct 2024."""
    M = Market(path); s = M.spot_src(); c = s.bars(1)[3]; h, l = s.bars(1)[1:3]; at = np.maximum(s.state(s.atr(5, 14), 5).reshape(1, -1), 1); mv = np.zeros_like(c); mv[:, 5:] = c[:, 5:] - c[:, :-5]; vw = s.vwap(1); e = ema(c, 9) - ema(c, 21); H, L = _roll(h, 20, True), _roll(l, 20, False)
    out = []; 
    for sg, a in ((1, (mv > at) & (c > vw) & (c > H) & (e > 0)), (-1, (mv < -at) & (c < vw) & (c < L) & (e < 0))):
        a = a.reshape(-1, 375); a = a & ~np.c_[np.zeros((len(a), 1), bool), a[:, :-1]]; C = c.reshape(-1, 375)
        for i, k in zip(*np.nonzero(a)):
            if 10 <= k < 340: out.append((M.days[i][:4], sg * (C[i, k + 15] - M.spot[i, k + 1, 0])))
    d = pd.DataFrame(out, columns=['year', 'move']); n = pd.Series([x[:4] for x in M.days]).value_counts(); g = d.groupby('year').move
    return [dict(year=y, sessions=int(n[y]), signals=int(len(x)), per_day=round(len(x) / n[y], 1), avg_points_15min=round(float(x.mean()), 2), se=round(float(x.std() / len(x) ** .5), 2), right_side_pct=round(100 * float((x > 0).mean()), 1)) for y, x in g]


def main(cfg, paths):
    E = cfg['economics']; A = json.load(open(paths['out'] + '/frozen.json'))['version_A']; X = cfg['exits'][A['exit']]; days, C, opt = candidates(cfg, paths['market'], A, E['real_option_price_start'], E['holdout'][1])
    dev = [d for d in days if d <= E['development'][1]]; hold = [d for d in days if d >= E['holdout'][0]]; sl = E['slippage_pts_per_side']
    V = {'A': dict(ex=X), 'B1 calm-market filter': dict(ex=X, vix=True), 'B2 re-entry limit': dict(ex=X, max_day=2), 'B3 morning only': dict(ex=X, last=105), 'B4 premium stop': dict(ex=[X[0], X[1], .2, 0, *X[4:]]),
         'B5 wider target': dict(ex=[.2, 0, .2, 0, 0, 0, 60]), 'B6 trailing exit': dict(ex=[0, 0, .2, 0, 10, 5, 60]), 'B7 liquidity filter': dict(ex=X, vol=500)}
    q = lambda d: d[:4] + 'Q' + str((int(d[5:7]) + 2) // 3); D = {}; tab = []; Cd = C[C.session <= dev[-1]]
    for n, v in V.items():
        T, nq = trades(Cd, opt, slip=sl, **v); D[n] = T; s = summary(T, dev); qs = T.groupby(T.session.map(q)).net.sum().reindex(sorted({q(d) for d in dev}), fill_value=0); tab.append(dict(version=n, **s, median_quarter=round(qs.median()), quarters='|'.join(str(round(x)) for x in qs), q=list(qs)))
    a = tab[0]
    for t in tab[1:]: t['quarters_better_than_A'] = int(sum(x > y for x, y in zip(t['q'], a['q']))); t['passes'] = bool(t['quarters_better_than_A'] >= 4 and t['net_without_best5'] > a['net_without_best5'])
    ok = [t for t in tab[1:] if t['passes']]; B = max(ok, key=lambda t: t['median_quarter'])['version'] if ok else None; [t.pop('q') for t in tab]
    print(pd.DataFrame(tab).drop(columns=['opening', 'closing', 'sessions']).to_string()); print('B selected on development:', B)
    json.dump(dict(B=B, spec=V[B] if B else None, table=tab), open(paths['out'] + '/b_selection.json', 'w'), indent=1, default=float)       # frozen before the holdout is computed
    res = dict(A={}, B={}, B_name=B); LED = []
    for lab, v in (('A', V['A']), *((('B', V[B]),) if B else ())):
        T, nq = trades(C, opt, slip=sl, **v); eq, took, peak = account(T, days); res[lab]['no_quote_skipped'] = nq
        for nm, ds in (('development', dev), ('holdout', hold), ('all', days), *((y, [d for d in days if d[:4] == y]) for y in ('2024', '2025', '2026'))): res[lab][nm] = summary(T[T.session.isin(ds)].reset_index(drop=True), ds)
        Tk = T[took].reset_index(drop=True); res[lab]['account'] = dict(**summary(Tk, days), end_cash=round(float(eq.iloc[-1])), unaffordable=int((~took).sum()), first_unaffordable=(T.session[~took].iloc[0] if (~took).any() else None), highest_capital=round(peak))
        by = {}; prev = 40000.
        for y in ('2024', '2025', '2026'): z = eq[[d for d in days if d[:4] == y]]; by[y] = dict(opening=round(prev), closing=round(float(z.iloc[-1]))); prev = float(z.iloc[-1])
        res[lab]['account_by_year'] = by; res[lab]['equity'] = [[d, round(float(x))] for d, x in eq.items()]; u = 40000 + T.groupby('session').net.sum().reindex(days, fill_value=0).cumsum(); res[lab]['equity_no_limit'] = [[d, round(float(x))] for d, x in u.items()]
        st = {}
        for nm, kw in (('no costs at all', dict(slip=0.)), ('base (0.5 pt a side)', dict(slip=sl)), ('double slippage (1 pt)', dict(slip=1.)), ('wide spread (2 pt)', dict(slip=2.)), ('one more minute late', dict(slip=sl, delay=1))):
            S, _ = trades(C, opt, **{**v, **kw}); st[nm] = dict(trades=len(S), gross=round(S.gross.sum()), net=round(S.gross.sum() if nm == 'no costs at all' else S.net.sum()), win=round(100 * float((S.net > 0).mean()), 1))
        res[lab]['stress'] = st; T['version'] = lab; T['affordable'] = took; LED.append(T)
    L = pd.concat(LED); L.to_csv(paths['out'] + '/trade_ledger.csv.gz', index=False)
    allr = [d for d in np.load(paths['market'])['days'].astype(str) if d >= '2024-10-01']; res['coverage'] = dict(target=E['period_target'], index_first='2022-01-03', option_first=days[0], option_last=days[-1], option_sessions=len(days), option_gaps=sorted(set(allr) - set(days)))
    res['index'] = index_behaviour(paths['market']); json.dump(res, open(paths['out'] + '/economics.json', 'w'), default=float)
    for k in ('A', 'B'):
        if res[k]: print(k, json.dumps({x: y for x, y in res[k].items() if 'equity' not in x}, default=float)[:3500])
    print(pd.DataFrame(res['index']).to_string()); print(res['coverage'])
