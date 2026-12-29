"""Parser for broker exports in the templates/ format: dedupe, partial fills, position linking, reconciliation."""
import hashlib
import numpy as np, pandas as pd

COLS = ['trade_id', 'order_id', 'time_ist', 'exchange', 'underlying', 'expiry', 'strike', 'option_type', 'side', 'quantity', 'price', 'order_type', 'strategy_tag']
KEY = ['exchange', 'underlying', 'expiry', 'strike', 'option_type']


def read_trades(path):
    d = pd.read_csv(path, dtype={'trade_id': str, 'order_id': str}); miss = set(COLS) - set(d.columns)
    if miss: raise ValueError(f'missing columns: {sorted(miss)}')
    if not d.side.isin(['BUY', 'SELL']).all(): raise ValueError('side must be BUY or SELL')
    if (d.quantity <= 0).any() or (d.price <= 0).any(): raise ValueError('quantity and price must be positive')
    t = pd.to_datetime(d.time_ist)
    if t.dt.tz is not None: t = t.dt.tz_convert('Asia/Kolkata').dt.tz_localize(None)        # exports with an offset are moved to IST
    d['time'] = t; d['precision'] = np.where(d.time_ist.str.count(':') >= 2, 'second', 'minute')
    return d.drop_duplicates('trade_id').sort_values(['time', 'trade_id']).reset_index(drop=True)


def anonymize(d, salt):
    f = lambda x: hashlib.sha256(f'{salt}{x}'.encode()).hexdigest()[:10]; return d.assign(trade_id=d.trade_id.map(f), order_id=d.order_id.map(f))


def merge_fills(d):
    """Partial fills of one order -> one row: total quantity, volume-weighted price, first and last fill time."""
    g = d.assign(val=d.price * d.quantity).groupby('order_id', sort=False)
    r = g.agg(time=('time', 'min'), last_fill=('time', 'max'), fills=('trade_id', 'count'), quantity=('quantity', 'sum'), val=('val', 'sum'), **{k: (k, 'first') for k in KEY + ['side', 'order_type', 'strategy_tag', 'precision']}).reset_index()
    r['price'] = r.val / r.quantity; return r.drop(columns='val').sort_values('time', kind='stable').reset_index(drop=True)


def positions(o):
    """FIFO lots per contract. A SELL with no open long is reported as an opening short, never as a close."""
    book, out = {}, []
    for x in o.itertuples():
        k = tuple(getattr(x, c) for c in KEY); q = x.quantity; b = book.setdefault(k, [])
        while q and b and b[0]['side'] != x.side:
            p = b[0]; n = min(q, p['left']); s = 1 if p['side'] == 'BUY' else -1
            out.append(dict(zip(KEY, k)) | dict(open_order=p['order'], close_order=x.order_id, direction='long' if s == 1 else 'short', quantity=n, open_time=p['time'], close_time=x.time, open_price=p['price'], close_price=x.price, gross=round(s * (x.price - p['price']) * n, 2), scale_out=n < p['size'])); p['left'] -= n; q -= n
            if not p['left']: b.pop(0)
        if q: b.append(dict(side=x.side, left=q, size=q, order=x.order_id, time=x.time, price=x.price))
    op = [dict(zip(KEY, k)) | dict(open_order=p['order'], direction='long' if p['side'] == 'BUY' else 'short', quantity=p['left'], open_time=p['time'], open_price=p['price']) for k, b in book.items() for p in b]
    return pd.DataFrame(out), pd.DataFrame(op)


def reconcile(closed, ledger):
    """ledger columns: date,kind,amount  kind in opening,deposit,withdrawal,charges,subscription,closing (signed rupees)."""
    a = ledger.groupby('kind').amount.sum(); g = float(closed.gross.sum()) if len(closed) else 0.0; f = lambda k: float(a.get(k, 0)); exp = f('opening') + f('deposit') + f('withdrawal') + f('charges') + f('subscription') + g
    return dict(expected_closing=round(exp, 2), stated_closing=f('closing'), unexplained=round(f('closing') - exp, 2), trading_gross=round(g, 2))
