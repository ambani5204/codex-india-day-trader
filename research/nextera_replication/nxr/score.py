"""Scorer: the only module that reads the observed events. It runs after predictions exist."""
import numpy as np, pandas as pd
from numba import njit
from scipy.optimize import linear_sum_assignment


def load_events(path):
    e = pd.read_csv(path); e['sec'] = e.time_ist.str[11:13].astype(int) * 3600 + e.time_ist.str[14:16].astype(int) * 60 + pd.to_numeric(e.time_ist.str[17:19], errors='coerce').fillna(0).astype(int)
    e['k'] = e.sec // 60 - 555; return e


def match(pt, ot, ok, tol):
    """One-to-one: maximum number of pairs, then least total absolute time error. ok[p,o] = identity allowed."""
    if len(pt) == 0 or len(ot) == 0: return []
    d = np.abs(np.subtract.outer(np.asarray(pt, float), np.asarray(ot, float))); a = ok & (d <= tol)
    if not a.any(): return []
    r, c = linear_sum_assignment(np.where(a, d - 1e6, 0.0)); return [(int(x), int(y)) for x, y in zip(r, c) if a[x, y]]


def score(pred, obs, sessions, tol=1, strict=True):
    """pred: session,k,strike,option_type; obs likewise. Returns counts and the pair list (index labels)."""
    P = []; 
    for s in sessions:
        p, o = pred[pred.session == s], obs[obs.session == s]
        ok = np.equal.outer(p.option_type.to_numpy(), o.option_type.to_numpy())
        if strict: ok = ok & np.equal.outer(p.strike.to_numpy(), o.strike.to_numpy())
        P += [(p.index[a], o.index[b]) for a, b in match(p.k, o.k, ok, tol)]
    n, m = int(pred.session.isin(sessions).sum()), int(obs.session.isin(sessions).sum())
    return prf(len(P), n, m) | {'pairs': P}


def prf(t, n, m):
    p, r = t / n if n else 0.0, t / m if m else 0.0
    return dict(matched=t, predicted=n, observed=m, precision=p, recall=r, f1=2 * t / (n + m) if n + m else 0.0)


@njit(cache=True)
def count_line(p, o, tol):
    """Maximum matching count for sorted times on a line with one identity class (greedy is optimal)."""
    i = j = n = 0
    while i < len(p) and j < len(o):
        if abs(p[i] - o[j]) <= tol: n += 1; i += 1; j += 1
        elif p[i] < o[j]: i += 1
        else: j += 1
    return n
