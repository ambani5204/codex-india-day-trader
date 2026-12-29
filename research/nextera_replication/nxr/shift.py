"""Are version A's matches really at the right minute? Slide its predictions in time and count exact-minute hits."""
import json
import pandas as pd
from .score import load_events, score


def main(cfg, paths):
    P = pd.read_csv(paths['out'] + '/predictions.csv'); A = json.load(open(paths['out'] + '/frozen.json'))['version_A']['id']; P = P[P.rule_id == A]; S = sum(cfg['sessions'].values(), []); o = load_events(paths['events']); o = o[o.action == 'OPEN']
    json.dump([[d, score(P.assign(k=P.k + d), o, S, 0, False)['matched']] for d in range(-10, 11)], open(paths['out'] + '/shift.json', 'w'))
