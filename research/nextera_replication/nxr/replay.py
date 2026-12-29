"""Blind replay: turns signals into predicted entries and exits using its own simulated position state.
Inputs are market data and rules only. No function here accepts observed trades."""
import numpy as np
from numba import njit

FORCE = 355        # 15:10 square-off


@njit(cache=True)
def exit_scan(c, e, px, ex):
    """c [375,5] contract; e fill minute; ex = [tp_pct, tp_pts, sl_pct, sl_pts, trail_start_pts, trail_give_pts, time_min].
    Stop is assumed hit before target when one bar contains both. Returns minute, price, reason."""
    tp = min(px * (1 + ex[0]) if ex[0] > 0 else 1e9, px + ex[1] if ex[1] > 0 else 1e9)
    sl0 = max(px * (1 - ex[2]) if ex[2] > 0 else 0.0, px - ex[3] if ex[3] > 0 else 0.0); hi = px; last = px
    T = min(FORCE, e + int(ex[6])) if ex[6] > 0 else FORCE
    for k in range(e, 375):
        o, h, l, cl = c[k, 0], c[k, 1], c[k, 2], c[k, 3]
        if not (o == o): 
            if k >= T: return k, last, 3
            continue
        if k >= T and k > e: return k, o, 3
        sl = sl0
        if ex[4] > 0 and hi - px >= ex[4]: sl = max(sl, hi - ex[5])
        if k > e and o <= sl: return k, o, 1          # gap through the stop
        if l <= sl: return k, sl, 1
        if k > e and o >= tp: return k, o, 2
        if h >= tp: return k, tp, 2
        hi = max(hi, h); last = cl
    return 374, last, 4


@njit(cache=True)
def walk(E, opt, ri, ex, max_open, cool, max_day, same_block, w0, w1):
    """E rows: session, order minute, strike idx, cp(0/1), fill minute; sorted by session, minute."""
    out = np.zeros((len(E), 9)); n = 0; day = -1; cnt = 0; last = -999
    oe = np.zeros(64); ok = np.zeros(64); oc = np.zeros(64); m = 0
    for i in range(len(E)):
        s, k, j, cp, f = E[i]
        if s != day: day = s; cnt = 0; last = -999; m = 0
        if k < w0 or k >= w1 or f >= FORCE or cnt >= max_day or k - last < cool: continue
        live = 0; dup = False
        for q in range(m):
            if oe[q] >= k:
                live += 1
                if ok[q] == j and oc[q] == cp: dup = True
        if live >= max_open or (same_block and dup): continue
        c = opt[ri[s], j, cp]; px = c[f, 0]
        if not (px == px): continue
        x, p, r = exit_scan(c, f, px, ex)
        if m < 64: oe[m] = x; ok[m] = j; oc[m] = cp; m += 1
        else:
            q = int(np.argmin(oe)); oe[q] = x; ok[q] = j; oc[q] = cp
        out[n, :] = np.array([float(s), float(k), float(j), float(cp), float(f), float(px), float(x), float(p), float(r)]); n += 1; cnt += 1; last = k
    return out[:n]


def pick(M, i, k, cp, rule):
    """Contract choice at decision minute k (uses closes of minute k only)."""
    a = M.atm(i, k)
    if rule[0] == 'itm': j = a - rule[1] if cp == 0 else a + rule[1]
    else:                    # nearest premium to the target among strikes within +-10 steps
        c = M.opt[M.ri[i], :, cp, max(0, k - 5):k + 1, 3]; js = np.arange(max(0, a - 10), min(40, a + 11))
        with np.errstate(all='ignore'): v = np.array([c[q][~np.isnan(c[q])][-1] if (~np.isnan(c[q])).any() else np.nan for q in js])
        if np.isnan(v).all(): return -1
        j = int(js[np.nanargmin(abs(v - rule[1]))])
    return j if 0 <= j < 40 else -1


def entries_single(M, sess, up, dn, rule, lag):
    """up/dn [len(sess),375]; lag 1 = act on the next minute after a bar close, 0 = intrabar during minute k."""
    R = []
    for q, i in enumerate(sess):
        for cp, a in ((0, up[q]), (1, dn[q])):
            for k in np.flatnonzero(a):
                if k + 1 >= 374: continue
                kd = k if lag else max(k - 1, 0); j = pick(M, i, kd, cp, rule)
                if j >= 0: R.append((i, k + lag, j, cp, k + 1))
    return np.array(sorted(R), np.int64).reshape(-1, 5)


def entries_each(M, sess, up, near, lag):
    """Every contract inside `near` = (lowest, highest) ITM steps runs its own signal. up [sess*80, 375]."""
    R = []
    for q, i in enumerate(sess):
        s, k = np.nonzero(up[q * 80:(q + 1) * 80])
        for x, y in zip(s, k):
            if y + 1 >= 374: continue
            j, cp = divmod(int(x), 2); a = M.atm(i, y if lag else max(y - 1, 0)); itm = (a - j) if cp == 0 else (j - a)
            if near[0] <= itm <= near[1]: R.append((i, y + lag, j, cp, y + 1))
    return np.array(sorted(R), np.int64).reshape(-1, 5)
