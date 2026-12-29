"""Builds one self-contained HTML report from the saved results (no recomputation, no typed-in results)."""
import json, os
import numpy as np, pandas as pd
from .features import DESC

HERE = os.path.dirname(os.path.abspath(__file__))


def main(cfg, paths):
    O = paths['out'] + '/'; j = lambda f: json.load(open(O + f + '.json')); c = lambda f: json.loads(pd.read_csv(O + f + '.csv').to_json(orient='records')); fin, eco, ev, se = j('final'), j('economics'), j('evidence'), j('search')
    P = pd.read_csv(O + 'predictions.csv'); P = P[P.rule_id == fin['A']['id']]; e = pd.read_csv(paths['events']); o = e[e.action == 'OPEN']; k = lambda t: int(t[11:13]) * 60 + int(t[14:16]) - 555
    hit = pd.read_csv(O + 'matched.csv'); hs = {(a, b) for a, b in zip(hit.session, hit.time)}; hp = {(a, b) for a, b in zip(hit.session, hit.predicted_time)}; hm = lambda x: f'{(x + 555) // 60:02d}:{(x + 555) % 60:02d}'
    S = sum(cfg['sessions'].values(), []); strip = [dict(d=s, split=next(q for q in cfg['sessions'] if s in cfg['sessions'][q]), o=[[k(x.time_ist), f'{x.strike}{x.option_type}', int((s, x.time_ist[11:16]) in hs)] for x in o[o.session == s].itertuples()], p=[[int(x.k), f'{x.strike}{x.option_type}', int((s, hm(int(x.k))) in hp)] for x in P[P.session == s].itertuples()]) for s in S]
    T = pd.read_csv(O + 'trials.csv'); nul = np.array(se['null_best_f1']); T['family'] = T.rule.str.split(' · ').str[1].str.split('(').str[0].where(~T.rule.str.startswith('all of'), 'momentum+volume rule'); T['source'] = T.rule.str.split(' · ').str[0].where(~T.rule.str.startswith('all of'), 'ATM option premium')
    fam = T[T.stage == 'coarse'].sort_values('f1', ascending=False).drop_duplicates('family')[['family', 'source', 'rule', 'matched', 'predicted', 'f1']]
    D = dict(strip=strip, scores=c('scores'), missed=c('missed'), matched=c('matched'), extra=c('extra'), controls=c('controls'), ablation=c('ablation'), fam=json.loads(fam.to_json(orient='records')), trials=dict(coarse=se['coarse'], refine=se['refine'], best=float(T[T.stage == 'coarse'].f1.max()), null50=float(np.percentile(nul, 50)), null95=float(np.percentile(nul, 95)), nullmax=float(nul.max())), wf=se['walk_forward'], tree=j('tree'), final=fin, eco=eco, b=j('b_selection'), ev=ev, shift=j('shift'), desc=DESC)
    t = open(HERE + '/report_template.html').read(); s = json.dumps(D, separators=(',', ':'), default=float).replace('</', '<\\/').replace('NaN', 'null')
    open(O + 'report.html', 'w').write(t.replace('/*DATA*/null', s)); print('report', os.path.getsize(O + 'report.html') // 1024, 'KB')
