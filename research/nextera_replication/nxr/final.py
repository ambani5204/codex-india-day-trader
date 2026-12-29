"""Opens the sealed sessions once for the frozen rules, writes predictions first, then scores and explains errors."""
import hashlib, json, os
import numpy as np, pandas as pd
from .market import Market
from .engine import Engine
from .search import Bench
from .select import evaluate, flat
from .score import load_events, score, match
from .replay import walk
from .catalog import text
from .features import DESC

BASE = [dict(id='BL-clock', src='spot', trig='clock', p=[[15, 45, 185]], tf=1, timing='close'), dict(id='BL-orb15', src='spot', trig='orb', p=[15], tf=5, timing='close')]
hm = lambda k: f'{(int(k) + 555) // 60:02d}:{(int(k) + 555) % 60:02d}'


def predict(cfg, paths, rules):
    """Blind part: market data only."""
    S = sum((cfg['sessions'][x] for x in ('discovery', 'validation', 'sealed')), []); M = Market(paths['market'], S[0], S[-1], warm=80); ix = {d: i for i, d in enumerate(M.days)}
    g = Engine(M, [ix[s] for s in S], cfg); P = {c['id']: g.frame(g.run(c)).assign(rule_id=c['id']) for c in rules}; return S, g, P


def boot(P, o, S, cfg, strict, n=4000):
    c = []
    for s in S: r = score(P, o, [s], 1, strict); c.append((r['matched'], r['predicted'], r['observed']))
    c = np.array(c); i = np.random.default_rng(cfg['seed']).integers(0, len(S), (n, len(S))); z = c[i].sum(1); f = 2 * z[:, 0] / np.maximum(z[:, 1] + z[:, 2], 1); return [round(float(x), 3) for x in np.percentile(f, [2.5, 97.5])]


def main(cfg, paths):
    z = json.load(open(paths['out'] + '/frozen.json')); h = z.pop('sha256'); assert hashlib.sha256(json.dumps(z, sort_keys=True).encode()).hexdigest() == h, 'frozen rules were edited'
    A = z['version_A']; rules = [A] + z['alternatives'] + BASE; S, g, P = predict(cfg, paths, rules)
    pd.concat(P.values()).to_csv(paths['out'] + '/predictions.csv', index=False)                    # written before any event is read
    ev = load_events(paths['events']); o = ev[ev.action == 'OPEN']; split = {k: cfg['sessions'][k] for k in ('discovery', 'validation', 'sealed')}
    class B: pass
    b = B(); b.g = g; b.obs = o; rows = []; R = {}
    for c in rules:
        for nm, ss in {**split, 'unseen (validation+sealed)': split['validation'] + split['sealed'], 'all': S}.items():
            Q = P[c['id']]; Q = Q[Q.session.isin(ss)]; b.g.frame_ = Q; _, r = evaluate(type('X', (), dict(g=type('G', (), dict(frame=lambda s, W: Q))(), obs=o))(), c, ev, ss, W=0); R[c['id'], nm] = r
            rows.append(dict(id=c['id'], rule=text(c), split=nm, sessions=len(ss), **flat(r), strict_ci=boot(Q, o, ss, cfg, True), dir_ci=boot(Q, o, ss, cfg, False)))
    # frequency-matched random
    rng = np.random.default_rng(cfg['seed']); D = split['discovery']; od = o[o.session.isin(D)]; per = od.groupby('session').size().reindex(D, fill_value=0).to_numpy(); ks = od.k.to_numpy(); rnd = {k: [] for k in split}; rs = {k: [] for k in split}
    t = g.side('twap'); M = g.M
    from .replay import pick
    for _ in range(500):
        E = []
        for q, s in enumerate(S):
            for k in rng.choice(ks, rng.choice(per)):
                cp = 0 if t[q, k - 1] > 0 else 1; j = pick(M, g.s[q], int(k) - 1, cp, ('itm', 1)); E.append(dict(session=s, k=int(k), strike=M.K0[M.ri[g.s[q]]] + 50 * j, option_type=('CE', 'PE')[cp]))
        E = pd.DataFrame(E)
        for nm, ss in split.items(): rnd[nm].append(score(E, o, ss, 1, False)['f1']); rs[nm].append(score(E, o, ss, 1, True)['f1'])
    random = {nm: dict(dir_mean=round(float(np.mean(rnd[nm])), 3), dir_p95=round(float(np.percentile(rnd[nm], 95)), 3), strict_mean=round(float(np.mean(rs[nm])), 3), strict_p95=round(float(np.percentile(rs[nm], 95)), 3)) for nm in split}
    Z = pd.DataFrame(rows); Z.to_csv(paths['out'] + '/scores.csv', index=False)
    print(Z[['id', 'split', 'strict_matched', 'strict_predicted', 'strict_observed', 'strict_f1', 'strict_ci', 'dir_matched', 'dir_precision', 'dir_recall', 'dir_f1', 'dir_ci', 'dir5_f1', 'exit_ok', 'exit_n', 'round_trips']].to_string()); print(random)
    # ---- diagnostics for version A ----
    PA = P[A['id']]; r = score(PA, o, S, 1, False); st = dict(score(PA, o, S, 1, True)['pairs']); mp = dict(r['pairs']); mo = {b: a for a, b in mp.items()}; F = g.F; six = {s: i for i, s in enumerate(S)}
    conds = [tuple(x) for x in A['p']]; ef = [f for f in A.get('filters', [])]; rngs = {}
    disc = o[o.session.isin(D)]
    for f in F: v = [F[f][six[e.session], e.k - 1, int(e.option_type == 'PE')] for e in disc.itertuples()]; rngs[f] = np.nanpercentile(v, [10, 90])
    def cond_state(i, k, t):
        s = {f'{f}{op}{th:g}': bool(F[f][i, k, t] > th if op == '>' else F[f][i, k, t] <= th) for f, op, th in conds}
        for f in ef: s[f] = bool(g.side(f)[i, k] == (1 if t == 0 else -1))
        return s
    feats = ['p5', 'rvol', 'twap', 'brk20', 'mv5', 'rsi1', 'frvol', 'prem']; miss = []; extra = []; hit = []
    val = lambda i, k, t: {f: round(float(F[f][i, k, t]), 2) for f in feats}
    cl = ev[ev.action == 'CLOSE'].drop_duplicates('position_id').set_index('position_id').k
    for e in o.itertuples():
        i, t, k = six[e.session], int(e.option_type == 'PE'), e.k - 1; sp = 'discovery' if e.session in D else 'validation' if e.session in split['validation'] else 'sealed'
        base = dict(session=e.session, time=hm(e.k), contract=f'{e.strike}{e.option_type}', price=e.price, split=sp, **val(i, k, t))
        if e.Index in mo:
            p = PA.loc[mo[e.Index]]; hit.append({**base, 'predicted_time': hm(p.k), 'predicted_contract': f'{p.strike}{p.option_type}', 'same_contract': bool(p.strike == e.strike), 'time_error_min': int(p.k - e.k), 'exit_time': hm(cl[e.position_id]) if e.position_id in cl.index else '-', 'predicted_exit': hm(p.exit_k)}); continue
        w = {n: any(cond_state(i, q, t)[n] for q in (k - 1, k, k + 1)) for n in cond_state(i, k, t)}; bad = [n for n, x in w.items() if not x]
        same = PA[(PA.session == e.session)]; live = same[(same.k <= e.k) & (same.exit_k >= e.k)]; near = same[same.option_type == e.option_type]; dt = int((near.k - e.k).iloc[(near.k - e.k).abs().argmin()]) if len(near) else None
        why = 'conditions not met' if bad else ('our replay was already in a trade' if len(live) else 'conditions had already been true for some minutes (rule fires only once)'); 
        miss.append({**base, 'reason': why, 'failed_conditions': ', '.join(bad), 'nearest_same_side_prediction_min': dt})
    for p in PA.itertuples():
        if p.Index in mp: continue
        i, t, k = six[p.session], int(p.option_type == 'PE'), p.k - 1; os_ = o[o.session == p.session]; pos = [(e.k, cl.get(e.position_id, 360)) for e in os_.itertuples()]; inpos = any(a <= p.k <= b_ for a, b_ in pos)
        rec = [p.k - e.k for e in os_.itertuples() if 0 < p.k - e.k <= 15]; soon = [e.k - p.k for e in os_.itertuples() if e.option_type == p.option_type and 1 < e.k - p.k <= 10]
        odd = [f for f in ('rvol', 'mv5', 'rsi1', 'frvol', 'atrx', 'ema15', 'rng', 'prem') if F[f][i, k, t] == F[f][i, k, t] and not rngs[f][0] <= F[f][i, k, t] <= rngs[f][1]]
        why = 'panel shows no trades at all this day' if not len(os_) else 'NextEra was already in a trade' if inpos else 'NextEra had traded in the last 15 min' if rec else 'NextEra entered the same side 2-10 min later' if soon else 'feature outside the range of real entries' if odd else 'nothing in our data separates it'
        extra.append(dict(session=p.session, time=hm(p.k), contract=f'{p.strike}{p.option_type}', price=p.price, split='discovery' if p.session in D else 'validation' if p.session in split['validation'] else 'sealed', **val(i, k, t), possible_missing_condition=why, unusual_features=', '.join(odd)))
    for nm, x in (('matched', hit), ('missed', miss), ('extra', extra)): pd.DataFrame(x).to_csv(paths['out'] + f'/{nm}.csv', index=False)
    print(pd.DataFrame(miss).reason.value_counts(), pd.Series(', '.join(m['failed_conditions'] for m in miss).split(', ')).value_counts(), pd.DataFrame(extra).possible_missing_condition.value_counts()); print(pd.DataFrame(hit).drop(columns=['mv5', 'rsi1', 'frvol']).to_string())
    # ---- ablation / additions (diagnostic only: version A never changes) ----
    dev = [s for s in S if s not in split['sealed']]; ab = []
    def run(c, name, kind):
        Q = g.frame(g.run(c)); x = {n: score(Q, o, split[n], 1, False) for n in ('discovery', 'validation')}; ab.append(dict(kind=kind, change=name, **{f'{n}_{m}': (round(x[n][m], 4) if m == 'f1' else x[n][m]) for n in x for m in ('matched', 'predicted', 'f1')}))
    run(A, 'version A', 'base')
    for q in range(len(A['p'])): run({**A, 'p': [c for j, c in enumerate(A['p']) if j != q]}, 'without ' + ''.join(map(str, A['p'][q])), 'remove')
    for f in ef: run({**A, 'filters': [x for x in ef if x != f]}, 'without ' + f, 'remove')
    for c in ([['frvol', '>', 1.5]], [['rng', '>', .9]], [['mv5', '>', 1]], [['atrx', '>', 1]], [['ema15', '<=', 0]], [['prem', '>', 100]], [['mv1', '>', .3]], [['strad5', '>', 0]], [['rsi1', '>', 65]]): run({**A, 'p': A['p'] + c}, 'also need ' + ''.join(map(str, c[0])), 'add')
    for k, v in (('cooldown', 15), ('cooldown', 30), ('max_day', 3), ('max_day', 5), ('window', [10, 105]), ('max_open', 3)): run({**A, k: v}, f'{k}={v}', 'add')
    AB = pd.DataFrame(ab); AB.to_csv(paths['out'] + '/ablation.csv', index=False); print(AB.to_string())
    # breakdowns
    br = []; exp = o.drop_duplicates('session').set_index('session').expiry
    M_ = {s: g.M.exp[g.M.ri[g.s[i]]] for i, s in enumerate(S)}
    groups = {'Nov 2026': [s for s in S if s < '2026-12'], 'Dec 2026': [s for s in S if s >= '2026-12'], 'expiry day': [s for s in S if M_[s] == s], 'other days': [s for s in S if M_[s] != s], 'panel shows no trades': [s for s in S if s not in set(o.session)]}
    for n, ss in groups.items(): r1, r2 = score(PA, o, ss, 1, True), score(PA, o, ss, 1, False); br.append(dict(group=n, sessions=len(ss), predicted=r1['predicted'], observed=r1['observed'], strict_matched=r1['matched'], dir_matched=r2['matched'], dir_f1=round(r2['f1'], 3)))
    sec = o[o.precision == 'second']; sl = {}
    for tol in (5, 30, 60):
        n = 0
        for s in sec.session.unique(): p, q = PA[PA.session == s], sec[sec.session == s]; n += len(match(p.k * 60 + 33300, q.sec, np.equal.outer(p.option_type.to_numpy(), q.option_type.to_numpy()), tol))
        sl[tol] = n
    te = [int(PA.k[a] - o.k[b_]) for a, b_ in r['pairs']]
    json.dump(dict(random=random, breakdown=br, second_level=dict(observed=len(sec), predicted=int(PA.session.isin(sec.session.unique()).sum()), matched=sl), time_errors_min=te, A=A, A_text=text(A), alternatives=[dict(id=c['id'], text=text(c), spec=c) for c in z['alternatives']], sha256=h), open(paths['out'] + '/final.json', 'w'), indent=1); print(br, sl, te)
