"""Phase 1: what the observed events can and cannot tell us. Reads events; writes coverage, reconciliation and timing tables."""
import json
import numpy as np, pandas as pd
from .economics import fees
from .market import Market
from .score import load_events


def main(cfg, paths):
    e = load_events(paths['events']); S = sum((cfg['sessions'][x] for x in ('discovery', 'validation', 'sealed')), []); M = Market(paths['market'], S[0], S[-1], warm=1); ix = {d: i for i, d in enumerate(M.days)}
    o = e[e.action == 'OPEN']; c = e[(e.action == 'CLOSE') & e.position_id.notna()].drop_duplicates('position_id').set_index('position_id'); cov = []; led = []
    for s in S:
        x = o[o.session == s]; n_open = int((~x.position_id.isin(c.index)).sum()); sec = int((x.precision == 'second').sum())
        st = 'trades seen' if len(x) else 'panel page showed no trades; service state not verified'
        if s in ('2026-12-14', '2026-12-15'): st = 'trades seen; vendor panel outage this day, record may be incomplete'
        cov.append(dict(session=s, split=next(k for k in cfg['sessions'] if s in cfg['sessions'][k]), status=st, entries=len(x), exits=int(e[(e.session == s) & (e.action == 'CLOSE')].shape[0]), entries_without_exit=n_open, second_level=sec, option_data=str(M.src[M.ri[ix[s]]]), expiry_day=bool(M.exp[M.ri[ix[s]]] == s)))
    for x in o.itertuples():
        i = ix[x.session]; j = (x.strike - M.K0[M.ri[i]]) // 50; q = c.price[x.position_id] if x.position_id in c.index else None; k1 = int(c.k[x.position_id]) if q is not None else 360
        px = float(M.opt[M.ri[i], j, int(x.option_type == 'PE'), 360, 0]) if q is None else float(q); g = (px - x.price) * x.quantity
        led.append(dict(session=x.session, k0=x.k, k1=k1, outlay=x.price * x.quantity, gross=g, fee=fees(x.price, max(px, .05), x.quantity, x.session), closed=q is not None, price=x.price, qty=x.quantity))
    L = pd.DataFrame(led); peak = max(L[(L.session == a.session) & (L.k0 <= a.k0) & (L.k1 >= a.k0)].outlay.sum() for a in L.itertuples()); d = L.groupby('session')[['gross', 'fee']].sum()
    rec = dict(entries=len(L), closed=int(L.closed.sum()), no_exit=int((~L.closed).sum()), closed_gross=round(L[L.closed].gross.sum()), open_marked_1515=round(L[~L.closed].gross.sum()), gross=round(L.gross.sum()), est_costs=round(L.fee.sum()), net=round((L.gross - L.fee).sum()), over_40000=int((L.outlay > 40000).sum()), median_outlay=round(L.outlay.median()), peak_outlay=round(peak),
               owner_note='On 14 Dec the owner reported a broker loss of about Rs 19,000; no broker P&L file was available to reconcile the rest.', by_day=[[s, round(float(a - b))] for s, a, b in zip(d.index, d.gross, d.fee)])
    e14 = float(d.gross.get('2026-12-14', 0)); rec['gross_with_broker_14dec'] = round(L.gross.sum() - e14 - 19000); rec['net_with_broker_14dec'] = rec['gross_with_broker_14dec'] - rec['est_costs']
    import os
    fp = os.path.join(os.path.dirname(paths['events']), 'owner_facts.json'); own = json.load(open(fp)) if os.path.exists(fp) else {}; K = L[L.closed]; x14 = K.session == '2026-12-14'
    rec.update(owner_says_open_buys_not_taken=own.get('buys_without_sell_taken') is False, closed_net=round((K.gross - K.fee).sum()), closed_net_broker_14dec=round((K.gross - K.fee)[~x14].sum() - 19000), closed_14dec=round((K.gross - K.fee)[x14].sum()), open_14dec_marked=round(L[~L.closed & (L.session == '2026-12-14')].gross.sum()),
               closed_over_40000=int((K.outlay > 40000).sum()), closed_peak=round(max(K[(K.session == a.session) & (K.k0 <= a.k0) & (K.k1 >= a.k0)].outlay.sum() for a in K.itertuples())))
    u = o.drop_duplicates(['session', 'k']); disc = u[u.session.isin(cfg['sessions']['discovery'])]; rng = np.random.default_rng(cfg['seed']); tim = {}
    for m in (3, 5, 15):
        r = disc.k % m; cnt = r.value_counts().reindex(range(m), fill_value=0); chi = ((cnt - len(r) / m) ** 2 / (len(r) / m)).sum(); sim = [((np.bincount(rng.integers(0, m, len(r)), minlength=m) - len(r) / m) ** 2 / (len(r) / m)).sum() for _ in range(5000)]; tim[f'{m}m'] = dict(minutes_after_bar=[int(x) for x in cnt], p=round(float((np.array(sim) >= chi).mean()), 3))
    sec = o[o.precision == 'second'].sec % 60; gaps = np.concatenate([np.diff(np.sort(g.k.unique())) for _, g in o.groupby('session')]); hold = [int(c.k[p] - k) for p, k in zip(o.position_id, o.k) if p in c.index]
    lots = o.groupby('session').lots.first(); half = {f'{(555 + 30 * h) // 60:02d}:{(555 + 30 * h) % 60:02d}': int(((o.k // 30) == h).sum()) for h in range(13)}
    json.dump(dict(coverage=cov, reconciliation=rec, timing=tim, seconds_after_minute=sorted(int(x) for x in sec), within_5s_of_minute=int((sec < 5).sum()), median_gap=float(np.median(gaps)), hold=dict(median=float(np.median(hold)), under_5=int(sum(h < 5 for h in hold)), over_60=int(sum(h > 60 for h in hold)), n=len(hold)), lots=[[a, int(b)] for a, b in lots.items()], half_hours=half, premium=[round(float(x), 1) for x in np.percentile(o.price, [0, 25, 50, 75, 100])], baskets=int((o.groupby(['session', 'k']).size() > 1).sum()), sides=o.option_type.value_counts().to_dict()), open(paths['out'] + '/evidence.json', 'w'), indent=1, default=float)
    print(json.dumps(rec)[:900]); print(tim, gaps[:5], np.median(hold), half, sorted(sec))
