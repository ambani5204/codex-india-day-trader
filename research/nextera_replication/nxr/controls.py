"""Discovery-only comparison of real entries with comparable no-entry minutes, and a readable-rule finder."""
import json
import numpy as np, pandas as pd
from sklearn.tree import DecisionTreeClassifier, export_text
from .search import Bench
from .features import build, DESC


def table(b, F, near=60, gap=5):
    ix = {s: i for i, s in enumerate(b.names)}; o = b.obs.drop_duplicates(['session', 'k', 'option_type']); R = []; X = []; y = []; grp = []
    names = list(F)
    for e in o.itertuples():
        i = ix[e.session]; t = int(e.option_type == 'PE'); same = o[(o.session == e.session) & (o.option_type == e.option_type)].k.to_numpy()
        ks = np.array([k for k in range(max(10, e.k - near), min(345, e.k + near)) if abs(same - k).min() > gap])
        if len(ks) < 20: continue
        rec = dict(session=e.session, k=e.k)
        for f in names:
            v = F[f][i, e.k - 1, t]; c = F[f][i, ks - 1, t]; rec[f] = ((c < v).mean() + (c <= v).mean()) / 2 if v == v else np.nan
        R.append(rec); X.append([F[f][i, e.k - 1, t] for f in names]); y.append(1); grp.append(i)
        for k in ks[::3]: X.append([F[f][i, k - 1, t] for f in names]); y.append(0); grp.append(i)
    return pd.DataFrame(R), np.nan_to_num(np.array(X, float)), np.array(y), np.array(grp), names


def main(cfg, paths):
    b = Bench(cfg, cfg['sessions']['discovery'], paths['market'], paths['events']); F = build(b.g); R, X, y, grp, names = table(b, F); rng = np.random.default_rng(cfg['seed'])
    out = []
    for f in names:
        s = (R[f] - .5).groupby(R.session).agg(['sum', 'count']); t = s['sum'].sum() / s['count'].sum()
        z = np.array([(s['sum'] * rng.choice([-1, 1], len(s))).sum() / s['count'].sum() for _ in range(4000)]); out.append(dict(feature=f, meaning=DESC[f], entries=int(s['count'].sum()), percentile=round(100 * (t + .5), 1), p=round(float((abs(z) >= abs(t)).mean()), 4)))
    T = pd.DataFrame(out).sort_values('p'); T['p_after_all_tests'] = np.minimum(1, T.p * len(T)).round(3); T.to_csv(paths['out'] + '/controls.csv', index=False); print(T.to_string())
    # leave-one-session-out shallow tree: can readable splits separate entries from controls on an unseen day?
    pr = np.zeros(len(y))
    for q in np.unique(grp):
        m = grp != q; pr[~m] = DecisionTreeClassifier(max_depth=3, min_samples_leaf=8, class_weight='balanced', random_state=0).fit(X[m], y[m]).predict_proba(X[~m])[:, 1]
    from sklearn.metrics import roc_auc_score
    tr = DecisionTreeClassifier(max_depth=3, min_samples_leaf=8, class_weight='balanced', random_state=0).fit(X, y); txt = export_text(tr, feature_names=names)
    r = dict(auc_unseen_day=round(float(roc_auc_score(y, pr)), 3), auc_same_data=round(float(roc_auc_score(y, tr.predict_proba(X)[:, 1])), 3), tree=txt); json.dump(r, open(paths['out'] + '/tree.json', 'w'), indent=1); print(r['auc_unseen_day'], r['auc_same_data']); print(txt)
