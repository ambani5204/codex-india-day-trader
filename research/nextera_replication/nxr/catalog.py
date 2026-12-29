"""Hypothesis catalogue: every rule tried, as plain data. No dates, trade ids or outcomes appear here."""
TF = [1, 2, 3, 5, 10, 15, 30, 60]
TRIG = [('ema_cross', x) for x in ([8, 21], [9, 15], [9, 21], [20, 50])] + [('price_ema', [n]) for n in (9, 21, 50)] + \
       [('pullback', [9, 21]), ('pullback', [20, 50]), ('ema_slope', [21, .5])] + \
       [('supertrend', x) for x in ([7, 3], [10, 1.5], [10, 3], [14, 2])] + [('donchian', [n]) for n in (5, 10, 20, 40)] + \
       [('orb', [n]) for n in (5, 15, 30)] + [('orb', [15, 'fail']), ('orb', [15, 'retest'])] + \
       [('level', x) for x in (['pdh', 'pdl'], ['tc', 'bc'], ['piv', 'piv'], ['r1', 's1'], ['f382u', 'f382d'], ['f618u', 'f618d'], ['pdh', 'pdl', 'fail'])] + \
       [('inside', []), ('three', []), ('swing', [2])] + \
       [('rsi', x) for x in ([7, 50, 50], [14, 50, 50], [21, 50, 50], [14, 60, 40], [14, 30, 70], [7, 70, 30])] + \
       [('macd', ['sig']), ('macd', ['zero']), ('adx', [20]), ('adx', [25]), ('vwap', []), ('boll', [2, 'break']), ('boll', [2, 'revert'])] + \
       [('expand', [1.5]), ('expand', [2.0]), ('relvol', [2]), ('relvol', [3])] + [('burst', x) for x in ([3, 1.5], [5, 2], [10, 2.5])]
INTRA = [('donchian', [n]) for n in (5, 10, 20, 40)] + [('orb', [n]) for n in (5, 15, 30)] + [('level', ['pdh', 'pdl']), ('level', ['tc', 'bc']), ('level', ['r1', 's1']), ('dayhl', [])]
CLOCK = [[15], [45], [185], [15, 45], [15, 45, 185]]


def coarse():
    R = []
    for src in ('spot', 'fut', 'atm', 'straddle', 'each'):
        for name, p in TRIG:
            for tf in TF:
                if name == 'orb' and tf > p[0]: continue
                if name == 'relvol' and src == 'spot': continue            # the index has no volume
                if name == 'level' and src in ('atm', 'each', 'straddle'): continue  # one prior day only for options: tested on the underlying
                if src in ('straddle', 'each') and tf not in (1, 3, 5, 15): continue
                R.append(dict(src=src, trig=name, p=p, tf=tf, timing='close'))
        for name, p in INTRA:
            if name == 'level' and src in ('atm', 'each', 'straddle'): continue
            R.append(dict(src=src, trig=name, p=p, tf=1, timing='intrabar'))
    R += [dict(src='spot', trig='clock', p=[c], tf=1, timing='close') for c in CLOCK]
    return [dict(id=f'C{i:04d}', **r) for i, r in enumerate(R)]


def text(c):
    if c['trig'] == 'cond': return 'all of: ' + ' & '.join(f'{f}{o}{t:g}' for f, o, t in c['p']) + ' · first minute true' 
    s = dict(spot='NIFTY spot', fut='NIFTY front future', atm='ATM option premium', straddle='ATM CE+PE premium', each='each option contract')[c['src']]
    return f"{s} · {c['trig']}({','.join(map(str, c['p']))}) · {c['tf']}m {c['timing']}"


def cond_rules():
    """Readable rules suggested by the entry-vs-control table and the shallow tree (coarse thresholds only)."""
    R = []
    for a in (3, 4.5, 6):
        for v in (0, 1.25, 1.5, 2):
            for t in (0, 1):
                for b in (0, 1):
                    p = [['p5', '>', a]] + ([['rvol', '>', v]] if v else []) + ([['twap', '>', 0]] if t else []) + ([['brk20', '>', 0]] if b else []); R.append(p)
    for m in (1, 1.5, 2):
        for v in (0, 1.5, 2):
            for t in (0, 1): R.append([['mv5', '>', m]] + ([['rvol', '>', v]] if v else []) + ([['twap', '>', 0]] if t else []))
    return [dict(id=f'T{i:04d}', src='atm', trig='cond', p=p, tf=1, timing='close') for i, p in enumerate(R)]
