"""Stage 1-2 search on DISCOVERY sessions. Writes every trial, including failures and empty rules."""
import json, sys, time
import numpy as np, pandas as pd
from .market import Market
from .engine import Engine
from .catalog import coarse, cond_rules, text
from .score import load_events, count_line, prf


def by_session(df, sess, tc='k'):
    return [[np.sort(df[tc][(df.session == s) & (df.option_type == t)].to_numpy(np.int64)) for t in ('CE', 'PE')] for s in sess]


def cross_counts(P, O, tol):
    n = len(P); R = np.zeros((n, n), np.int16)
    for i in range(n):
        for t in (0, 1):
            if len(P[i][t]):
                for j in range(n): R[i, j] += count_line(P[i][t], O[j][t], tol)
    return R


def wsplit(W, sess): return [[np.sort(W[(W[:, 0] == s) & (W[:, 3] == t), 1].astype(np.int64)) for t in (0, 1)] for s in sess]


def folds(cnt, n, m, cfg):
    f = []
    for a in cfg['walk_forward']['train_sizes']:
        s = slice(a, a + cfg['walk_forward']['test_size']); f.append(prf(int(cnt[s].sum()), int(n[s].sum()), int(m[s].sum()))['f1'])
    return f


class Bench:
    def __init__(b, cfg, sessions, market, events):
        b.cfg = cfg; b.M = Market(market, sessions[0], sessions[-1], warm=80); ix = {d: i for i, d in enumerate(b.M.days)}
        b.sess = [ix[s] for s in sessions]; b.names = sessions; b.g = Engine(b.M, b.sess, cfg)
        e = load_events(events); b.obs = e[(e.action == 'OPEN') & e.session.isin(sessions)]; b.O = by_session(b.obs, sessions); b.m = np.array([len(x[0]) + len(x[1]) for x in b.O])

    def trial(b, c, stage):
        W = b.g.run(c); P = wsplit(W, b.sess); X = cross_counts(P, b.O, 1); n = np.array([len(x[0]) + len(x[1]) for x in P]); cnt = np.diag(X)
        r = prf(int(cnt.sum()), int(n.sum()), int(b.m.sum())); f = folds(cnt, n, b.m, b.cfg)
        return dict(stage=stage, id=c['id'], rule=text(c), spec=json.dumps(c), **{k: r[k] for k in ('matched', 'predicted', 'observed')}, precision=round(r['precision'], 4),
                    recall=round(r['recall'], 4), f1=round(r['f1'], 4), wf_mean=round(float(np.mean(f)), 4), wf_min=round(min(f), 4), wf='|'.join(f'{x:.2f}' for x in f), error=''), X, n


def main(cfg, paths):
    b = Bench(cfg, cfg['sessions']['discovery'], paths['market'], paths['events']); C = coarse() + cond_rules(); assert len(C) <= cfg['search']['coarse_budget']
    T, XX, NN = [], [], []; t0 = time.time()
    for c in C:
        try: r, X, n = b.trial(c, 'coarse')
        except Exception as e: r, X, n = dict(stage='coarse', id=c['id'], rule=text(c), spec=json.dumps(c), matched=0, predicted=0, observed=int(b.m.sum()), precision=0, recall=0, f1=0, wf_mean=0, wf_min=0, wf='', error=repr(e)[:200]), np.zeros((len(b.sess),) * 2), np.zeros(len(b.sess))
        T.append(r); XX.append(X); NN.append(n)
    T = pd.DataFrame(T); print('coarse', len(T), 'errors', (T.error != '').sum(), round(time.time() - t0), 's'); XX = np.array(XX); NN = np.array(NN)
    # best-of-many null: predictions of session i scored against events of a permuted session
    rng = np.random.default_rng(cfg['seed']); n = len(b.sess); null = []
    for _ in range(500):
        p = rng.permutation(n)
        while (p == np.arange(n)).any(): p = rng.permutation(n)
        null.append((2 * XX[:, np.arange(n), p].sum(1) / (NN.sum(1) + b.m.sum())).max())
    # walk-forward: pick on the train part, score the pick on the next two sessions
    wf = []
    for a in cfg['walk_forward']['train_sizes']:
        D = XX[:, np.arange(n), np.arange(n)]; f = 2 * D[:, :a].sum(1) / (NN[:, :a].sum(1) + b.m[:a].sum()); i = int(np.argmax(f)); s = slice(a, a + 2)
        wf.append(dict(train_sessions=a, picked=T.id[i], rule=T.rule[i], train_f1=round(float(f[i]), 3), **{k: (round(v, 3) if isinstance(v, float) else v) for k, v in prf(int(D[i, s].sum()), int(NN[i, s].sum()), int(b.m[s].sum())).items()}))
    # refinement: one change at a time, keep only if discovery F1 improves
    top = []; seen = set()
    for r in T[T.predicted > 0].sort_values(['f1', 'wf_min'], ascending=False).itertuples():
        c = json.loads(r.spec); fam = (c['src'], c['trig'], c['p'][0][0] + str(len(c['p'])) if c['trig'] == 'cond' else '')
        if fam in seen: continue
        seen.add(fam); top.append((c, r.f1))
        if len(top) == cfg['search']['refine_from_top']: break
    steps = [[('filters', x) for x in ([], ['twap'], ['ema9_21@1'], ['ema9_21@5'], ['ema9_21@15'], ['st@5'], ['st@15'], ['open'], ['twap', 'ema9_21@5'])],
             [('window', x) for x in ([10, 105], [10, 165], [10, 225], [15, 345])], [('max_open', x) for x in (1, 3)], [('cooldown', x) for x in (5, 15, 30)], [('max_day', x) for x in (3, 5, 8)]]
    Q = []; nref = 0
    for c, f in top:
        best, bf = c, f
        for st in steps:
            cand = []
            for k, v in st:
                nref += 1; q = {**best, k: v, 'id': f'R{nref:04d}'}; r, X, n_ = b.trial(q, 'refine'); r['parent'] = c['id']; Q.append(r); cand.append((r['f1'], q))
            z = max(cand, key=lambda x: x[0])
            if z[0] > bf + 1e-9: bf, best = z
    Q = pd.DataFrame(Q); assert nref <= cfg['search']['refine_budget']; print('refine', len(Q))
    A = pd.concat([T, Q], ignore_index=True); A.to_csv(paths['out'] + '/trials.csv', index=False)
    json.dump(dict(null_best_f1=sorted(float(x) for x in null), walk_forward=wf, coarse=len(T), refine=len(Q)), open(paths['out'] + '/search.json', 'w'), indent=1)
    print(A.sort_values('f1', ascending=False)[['id', 'rule', 'matched', 'predicted', 'f1', 'wf']].head(25).to_string()); print('null 50/95/max', np.percentile(null, [50, 95, 100]).round(3)); print(pd.DataFrame(wf).to_string())
