"""Discovery -> contract and exit choice; validation -> ranking; then freeze. Never touches sealed sessions."""
import hashlib, json, os
import numpy as np, pandas as pd
from .search import Bench, by_session, wsplit
from .score import score, load_events
from .catalog import text


def evaluate(b, c, ev, names, W=None):
    P = b.g.frame(b.g.run(c) if W is None else W); o = b.obs; r = {}
    r['strict'] = score(P, o, names); r['strict0'] = score(P, o, names, 0); r['dir'] = score(P, o, names, 1, False); r['dir0'] = score(P, o, names, 0, False); r['dir5'] = score(P, o, names, 5, False)
    cl = ev[ev.action == 'CLOSE'].drop_duplicates('position_id').set_index('position_id').k; h = n = 0
    for p, q in r['dir']['pairs']:
        i = o.position_id[q]
        if i in cl.index: n += 1; h += abs(P.exit_k[p] - cl[i]) <= 1
    full = sum(1 for p, q in r['strict']['pairs'] if o.position_id[q] in cl.index and abs(P.exit_k[p] - cl[o.position_id[q]]) <= 1)
    r['exit_ok'], r['exit_n'], r['round_trips'] = int(h), n, full; return P, r


def flat(r): return {f'{k}_{x}': (round(r[k][x], 4) if isinstance(r[k][x], float) else r[k][x]) for k in ('strict', 'strict0', 'dir', 'dir0', 'dir5') for x in ('matched', 'predicted', 'observed', 'precision', 'recall', 'f1')} | {x: r[x] for x in ('exit_ok', 'exit_n', 'round_trips')}


def main(cfg, paths):
    ev = load_events(paths['events']); T = pd.read_csv(paths['out'] + '/trials.csv'); D, V = cfg['sessions']['discovery'], cfg['sessions']['validation']
    d = Bench(cfg, D, paths['market'], paths['events']); v = Bench(cfg, V, paths['market'], paths['events']); seen = set(); fam = {}; L = []; log = []
    for t in T[T.predicted > 0].sort_values(['f1', 'wf_min'], ascending=False).itertuples():
        c = json.loads(t.spec); W = d.g.run(c); sig = hash(W[:, :4].tobytes()); f = (c['src'], c['trig'])
        if sig in seen or fam.get(f, 0) >= 3: continue
        seen.add(sig); fam[f] = fam.get(f, 0) + 1
        best = None                                # contract then exit, both on discovery only
        for con in (cfg['contracts'] if c['src'] != 'each' else [None]):
            q = {**c, **({'contract': con} if con else {})}; _, r = evaluate(d, q, ev, D); log.append(dict(id=c['id'], step='contract', value=str(con), strict_f1=r['strict']['f1']))
            if best is None or r['strict']['f1'] > best[0] + 1e-9: best = (r['strict']['f1'], q)
        q = best[1]; bx = None
        for x in [y for y in cfg['exits'] if y[0] != '_']:
            z = {**q, 'exit': x}; _, r = evaluate(d, z, ev, D); a = r['exit_ok'] / max(r['exit_n'], 1); log.append(dict(id=c['id'], step='exit', value=x, exit_agreement=a, strict_f1=r['strict']['f1']))
            if bx is None or (r['strict']['f1'] >= best[0] - .02 and a > bx[0] + 1e-9): bx = (a, z)
        q = bx[1]; _, rd = evaluate(d, q, ev, D); _, rv = evaluate(v, q, ev, V)
        n = len(q.get('filters', [])) + sum(x in q for x in ('window', 'cooldown', 'max_day', 'max_open')) + (len(q['p']) if q['trig'] == 'cond' else 1)
        L.append(dict(id=c['id'], rule=text(c), wf_min=t.wf_min, conditions=n, spec=json.dumps(q), **{'disc_' + k: x for k, x in flat(rd).items()}, **{'val_' + k: x for k, x in flat(rv).items()}))
        if len(L) == cfg['search']['shortlist_to_validation']: break
    L = pd.DataFrame(L); L['val_exit_rate'] = L.val_exit_ok / L.val_exit_n.clip(lower=1)
    L = L.sort_values(['val_strict_f1', 'val_dir_f1', 'val_exit_rate', 'wf_min', 'conditions'], ascending=[False, False, False, False, True]).reset_index(drop=True)
    L.to_csv(paths['out'] + '/shortlist.csv', index=False); pd.DataFrame(log).to_csv(paths['out'] + '/contract_exit_trials.csv', index=False)
    top = []; fams = set()
    for r in L.itertuples():
        c = json.loads(r.spec)
        if (c['src'], c['trig']) in fams: continue
        fams.add((c['src'], c['trig'])); top.append(c)
        if len(top) == 3: break
    z = dict(version_A=top[0], alternatives=top[1:], exits=cfg['exits']); z['sha256'] = hashlib.sha256(json.dumps(z, sort_keys=True).encode()).hexdigest()
    json.dump(z, open(paths['out'] + '/frozen.json', 'w'), indent=1); print(L[['id', 'rule', 'disc_dir_f1', 'disc_strict_f1', 'val_strict_matched', 'val_strict_predicted', 'val_strict_f1', 'val_dir_matched', 'val_dir_f1', 'val_exit_ok', 'val_exit_n', 'wf_min']].to_string()); print(json.dumps(z, indent=1))
