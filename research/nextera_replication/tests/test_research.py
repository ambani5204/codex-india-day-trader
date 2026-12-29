import ast, datetime as dt, json, os, sys
import numpy as np, pandas as pd, pytest
H = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, H)
from nxr import ingest, forward, economics
from nxr.engine import Engine
from nxr.market import Market
from nxr.replay import exit_scan, walk
from nxr.score import match, score, count_line
from nxr.signals import Src
CFG = json.load(open(H + '/config.json')); RULES = json.load(open(H + '/frozen.json'))


@pytest.fixture(scope='module')
def market(tmp_path_factory):
    """SYNTHETIC random-walk market, never used for findings."""
    r = np.random.default_rng(1); D = 6; sp = np.zeros((D, 375, 4), np.float32); px = 20000.0; op = np.full((D, 40, 2, 375, 5), np.nan, np.float32); K0 = []
    for d in range(D):
        c = px + np.cumsum(r.normal(0, 6, 375)); o = np.r_[px, c[:-1]]; sp[d] = np.c_[o, np.maximum(o, c) + 2, np.minimum(o, c) - 2, c]; px = c[-1]; k0 = int(round(c.mean() / 50) * 50 - 1000); K0.append(k0)
        for j in range(40):
            for t, s in ((0, 1), (1, -1)):
                f = lambda x: 60 + np.log1p(np.exp(s * (x - k0 - 50 * j) / 60)) * 60; a, b = f(o), f(c); op[d, j, t] = np.c_[a, np.maximum(a, b) + 1, np.minimum(a, b) - 1, b, r.integers(100, 9000, 375)]
    days = np.array([f'2030-01-{7 + d:02d}' for d in range(D)]); p = str(tmp_path_factory.mktemp('m') / 'm.npz')
    fu = np.concatenate([sp + 20, r.integers(100, 9000, (D, 375, 1))], 2).astype(np.float32)
    np.savez(p, days=days, spot=sp, vix=np.full((D, 375), 13, np.float32), fut=fu, ri=np.arange(D), opt=op, K0=np.array(K0), expiry=np.array(['2030-01-14'] * D), src=np.array(['synthetic'] * D)); return p


ALL = [RULES['version_A']] + RULES['alternatives'] + [
    dict(id='x', src='each', trig='donchian', p=[20], tf=3, timing='close'), dict(id='y', src='spot', trig='supertrend', p=[10, 3], tf=5, timing='close', filters=['ema9_21@15', 'st@5', 'open']),
    dict(id='z', src='spot', trig='swing', p=[2], tf=3, timing='close'), dict(id='l', src='spot', trig='level', p=['pdh', 'pdl'], tf=5, timing='close'), dict(id='o', src='spot', trig='orb', p=[15], tf=1, timing='intrabar'),
    dict(id='r', src='atm', trig='rsi', p=[14, 60, 40], tf=5, timing='close'), dict(id='v', src='atm', trig='relvol', p=[2], tf=5, timing='close'), dict(id='m', src='fut', trig='vwap', p=[], tf=3, timing='close')]


@pytest.mark.parametrize('rule', ALL, ids=lambda c: c['id'])
def test_future_prices_cannot_change_past_signals(market, rule):
    M = Market(market); base = Engine(M, range(6), CFG).entries(rule); cut = 200; r = np.random.default_rng(3); N = Market(market)
    for a in ('spot', 'fut'): x = getattr(N, a); x[3, cut + 1:] *= r.uniform(.9, 1.1, x[3, cut + 1:].shape).astype(np.float32); x[4:] *= 1.07
    N.opt[3, :, :, cut + 1:] *= r.uniform(.3, 3, N.opt[3, :, :, cut + 1:].shape).astype(np.float32); N.opt[4:] *= 2
    new = Engine(N, range(6), CFG).entries(rule); past = lambda E: E[(E[:, 0] < 3) | ((E[:, 0] == 3) & (E[:, 1] <= cut + (1 if rule['timing'] == 'close' else 0)))]
    assert len(past(base)) and np.array_equal(past(base), past(new))


def test_live_decision_equals_replay(market):
    M = Market(market); A = {**RULES['version_A'], 'p': [['p5', '>', 1], ['twap', '>', 0]]}; E = Engine(M, [4], CFG).entries(A); E = E[E[:, 0] == 4]; ks = sorted(set(E[:, 1]))[:6]
    assert ks
    for k in ks: assert {(d['k'], d['strike'], d['option_type']) for d in forward.decide(M, 4, int(k) - 1, A, CFG)} == {(int(e[1]), int(M.K0[4] + 50 * e[2]), 'CE' if e[3] == 0 else 'PE') for e in E if e[1] == k}


def test_blind_modules_never_import_evidence():
    for f in ('signals', 'market', 'replay', 'engine', 'features', 'catalog'):
        t = ast.parse(open(f'{H}/nxr/{f}.py').read()); n = {getattr(x, 'module', None) or '' for x in ast.walk(t) if isinstance(x, ast.ImportFrom)} | {a.name for x in ast.walk(t) if isinstance(x, ast.Import) for a in x.names}
        assert not n & {'score', 'evidence', 'ingest', 'nxr.score'} and 'events' not in open(f'{H}/nxr/{f}.py').read().replace('observed events', '')


def test_no_order_code():
    for f in os.listdir(H + '/nxr'):
        if f.endswith('.py'): s = open(f'{H}/nxr/{f}').read().lower(); assert 'place_order' not in s and '/order' not in s


def test_bar_alignment():
    X = np.zeros((1, 1, 375, 5)); X[..., :4] = np.arange(375)[None, None, :, None]; s = Src(X); b = s.bars(5)
    assert b[0][0, 1] == 5 and b[3][0, 1] == 9 and s.bars(60)[5] == 7 and s.bars(60)[3][0, 6] == 374
    st = s.state(b[3], 5)[0, 0]; assert st[8] == 4 and st[9] == 9 and st[13] == 9            # a bar is usable only after it closes


def test_partial_fills_and_dedupe():
    d = ingest.read_trades(H + '/fixtures/SYNTHETIC_tradebook.csv'); assert len(d) == 5
    o = ingest.merge_fills(d); a = o.iloc[0]; assert a.fills == 2 and a.quantity == 130 and a.price == 11
    c, op = ingest.positions(o); assert list(c.gross) == [260, -130] and bool(c.scale_out[0])
    assert len(op) == 1 and op.direction[0] == 'short'                                          # sell with no long is an opening short
    r = ingest.reconcile(c, pd.read_csv(H + '/fixtures/SYNTHETIC_ledger.csv')); assert r['unexplained'] == 0
    assert not set(ingest.anonymize(d, 's').order_id) & set(d.order_id)


def test_timezone_alignment(tmp_path):
    t = open(H + '/fixtures/SYNTHETIC_tradebook.csv').read().splitlines(); p = tmp_path / 't.csv'; p.write_text(t[0] + '\n' + t[1].replace('T09:31:02', 'T04:01:02+00:00')); assert ingest.read_trades(p).time[0] == pd.Timestamp('2030-01-07 09:31:02')


def test_matching_is_one_to_one_max_then_nearest():
    ok = np.ones((2, 2), bool); assert len(match([10, 11], [11, 12], ok, 1)) == 2                # greedy-nearest would leave one out
    assert match([10], [9, 10], np.ones((1, 2), bool), 1) == [(0, 1)]; assert len(match([5, 5, 5], [5], np.ones((3, 1), bool), 1)) == 1
    assert count_line(np.array([10, 11]), np.array([11, 12]), 1) == 2
    P = pd.DataFrame(dict(session='d', k=[5], strike=[100], option_type=['CE'])); O = pd.DataFrame(dict(session='d', k=[5], strike=[150], option_type=['CE'])); assert score(P, O, ['d'])['matched'] == 0 and score(P, O, ['d'], strict=False)['matched'] == 1


def bars(*r): c = np.full((375, 5), np.nan, np.float32); c[:len(r), :4] = r; return c


def test_exits():
    ex = np.array([0, 10, 0, 10, 0, 0, 0.]); assert exit_scan(bars((100, 115, 85, 100)), 0, 100., ex)[1:] == (90, 1)   # both touched -> stop first
    assert exit_scan(bars((100, 101, 99, 100), (80, 85, 78, 80)), 0, 100., ex)[1:] == (80, 1)     # gap through the stop fills at the open
    assert exit_scan(bars((100, 105, 99, 100), (112, 113, 111, 112)), 0, 100., ex)[1:] == (112, 2)
    k, p, w = exit_scan(bars(*[(100, 101, 99, 100)] * 30), 0, 100., np.array([0, 0, 0, 0, 0, 0, 15.])); assert (k, p, w) == (15, 100, 3)


def test_no_quote_means_no_trade():
    o = np.full((1, 40, 2, 375, 5), np.nan, np.float32); assert len(walk(np.array([[0, 20, 5, 0, 21]]), o, np.array([0]), np.zeros(7), 1, 0, 9, True, 0, 345)) == 0


def test_unaffordable_positions_are_recorded_not_taken():
    T = pd.DataFrame(dict(session=['a', 'a', 'b'], buy=[900., 100., 100.], qty=[65, 65, 65], net=[5000., -500., 200.])); eq, ok, pk = economics.account(T, ['a', 'b']); assert list(ok) == [False, True, True] and eq['b'] == 39700


def test_point_in_time_lots_and_fees():
    assert [economics.lot_size(x) for x in ('2024-12-19', '2025-01-02', '2025-12-23', '2025-12-30', '2026-01-06')] == [25, 75, 75, 75, 65]
    a, b = economics.fees(100, 100, 65, '2026-03-30'), economics.fees(100, 100, 65, '2026-04-01'); assert b > a


def test_forward_log(tmp_path):
    p = str(tmp_path / 'l.jsonl'); q = dict(session='2030-01-07', k=30, strike=100, option_type='CE'); t = dt.datetime(2030, 1, 7, 9, 45, 5, tzinfo=forward.IST); forward.append(p, q, t); forward.append(p, dict(q, k=31), t); assert forward.verify(p)
    with pytest.raises(ValueError): forward.append(p, q, t + dt.timedelta(minutes=5))
    s = open(p).read().replace('"strike": 100', '"strike": 150', 1); open(p, 'w').write(s); assert not forward.verify(p)


def test_live_adapter_with_fake_reader(market):
    M = Market(market)
    class R:
        def get(s, path, q=None):
            t = lambda m: f'2030-01-13T{(m + 555) // 60:02d}:{(m + 555) % 60:02d}:00+05:30'; b = 24000. if 'Nifty' in path else 150.
            return dict(candles=[[t(m), b, b + 1, b - 1, b, 100, 0] for m in range(60)][::-1])
    L = forward.Live(R(), market, '2030-01-13') if len(M.days) >= 60 else None
    if L is None:                                   # small synthetic history: pad it so the 60-session window exists
        z = dict(np.load(market)); n = 60; f = lambda a: np.concatenate([a] * 10); z.update(days=np.array([f'2029-{1 + i // 28:02d}-{1 + i % 28:02d}' for i in range(n)]), spot=f(z['spot']), vix=f(z['vix']), fut=f(z['fut']), ri=np.r_[np.full(54, -1), np.arange(6)]); q = market.replace('m.npz', 'n.npz'); np.savez(q, **z); L = forward.Live(R(), q, '2030-01-13')
    assert L.refresh(40, {'expiry': '2030-01-14', (24000, 'CE'): 'NSE_FO|1', (24000, 'PE'): 'NSE_FO|2'}); assert L.M.spot[60, 40, 3] == 24000 and np.isnan(L.M.opt[-1, 20, 0, 41, 0]) and L.M.opt[-1, 20, 0, 40, 3] == 150
    assert isinstance(forward.decide(L.M, L.i, 40, RULES['version_A'], CFG), list)
