"""Market-only access for the replay side. Never imports the evidence or the scorer."""
import numpy as np
from .signals import Src


class Market:
    def __init__(m, path, first=None, last=None, warm=0):
        z = np.load(path); d = z['days'].astype(str)
        a = 0 if first is None else int(np.searchsorted(d, first)); b = len(d) if last is None else int(np.searchsorted(d, last, 'right'))
        w = max(0, a - warm); m.days = d[w:b]; m.off = a - w; m.n = b - a          # replay sessions = [off, off+n)
        m.spot, m.vix, m.fut = z['spot'][w:b], z['vix'][w:b], z['fut'][w:b]
        m.ri = z['ri'][w:b]; m.opt = z['opt']; m.K0 = z['K0'].astype(int); m.exp = z['expiry'].astype(str); m.src = z['src'].astype(str)

    def spot_src(m):
        X = np.zeros((1, len(m.days), 375, 5)); X[0, :, :, :4] = m.spot; return Src(X)

    def fut_src(m):            # sessions without futures fall back to nothing (no signal)
        X = m.fut.astype(float)[None].copy(); m.fut_ok = ~np.isnan(X[0, :, 0, 3]); f = np.isnan(X)
        X[..., :4] = np.where(f[..., :4], np.nan, X[..., :4]); q = np.where(np.isnan(X[..., 3]).all(2))[1]
        for i in q: X[0, i, :, :4] = m.spot[i]
        X[..., 4] = np.nan_to_num(X[..., 4]); return Src(X)

    def opt_src(m, sess):      # [contracts, (previous, current) session]; previous is the same contract or flat at today's open
        A = []
        for i in sess:
            r = m.ri[i]; c = m.opt[r]; p = np.full_like(c, np.nan)
            if i > 0 and m.ri[i - 1] >= 0 and m.exp[m.ri[i - 1]] == m.exp[r]:
                q = m.opt[m.ri[i - 1]]; s = (m.K0[r] - m.K0[m.ri[i - 1]]) // 50; j = np.arange(40); g = (j + s >= 0) & (j + s < 40); p[j[g]] = q[j[g] + s]
            f = np.isnan(p[..., 3]).all(2); first = np.nanmax(np.where(np.isnan(c[:, :, :5, 0]), np.nan, c[:, :, :5, 0]), 2) if True else 0
            for x in range(4): p[..., x] = np.where(f[..., None], first[..., None], p[..., x])
            p[..., 4] = np.nan_to_num(p[..., 4]); A.append(np.stack([p, c], 2).reshape(80, 2, 375, 5))
        X = np.concatenate(A); X[..., 4] = np.nan_to_num(X[..., 4]); x = X[..., :4].reshape(len(X), 750, 4)
        for q in range(4):     # carry last trade forward; back-fill only untraded leading minutes with the first print of the same session block
            a = x[..., q]; idx = np.where(~np.isnan(a), np.arange(750), -1); np.maximum.accumulate(idx, 1, out=idx); y = np.take_along_axis(a, np.maximum(idx, 0), 1); x[..., q] = np.where(idx >= 0, y, 0.0)
        X[..., :4] = x.reshape(len(X), 2, 375, 4); return Src(X)

    def atm(m, i, k):          # nearest-50 strike index from the spot close of minute k
        r = m.ri[i]; return int(round(float(m.spot[i, k, 3]) / 50) * 50 - m.K0[r]) // 50
