"""Read-only Upstox V3 tick recorder for ST1 research (NO ORDERS).

Records, for one market session phase:
  * per-second snapshots of NIFTY index, India VIX and NIFTY options
    (nearest two expiries, ATM +/- N strikes): LTP, last trade time/qty,
    best bid/ask + quantities, OI, IV, delta, cumulative volume;
  * an option-chain snapshot every minute (OI / IV / LTP per strike).

Data source: official Upstox V3 market-data WebSocket via upstox-python-sdk
(MarketDataStreamerV3, mode "full") and the read-only REST option-chain API.
Outputs gzip files and optionally uploads them to the PRIVATE journals repo
under ticks/YYYY-MM-DD/. Never prints or stores the access token.
"""
from __future__ import annotations

import argparse
import base64
import csv
import datetime as dt
import gzip
import json
import os
import threading
import time
import urllib.error
from pathlib import Path

from india_trader.core import IST
from india_trader.upstox import INDICES, UpstoxReader, normalize_expiry, sync_instruments, load_today_master

VIX_KEY = 'NSE_INDEX|India VIX'
STRIKE_STEP = 50
FIELDS = ['ts', 'key', 'ltp', 'ltt', 'ltq', 'bid', 'bid_q', 'ask', 'ask_q', 'oi', 'iv', 'delta', 'vtt']


def select_option_keys(records, spot, today, strikes_each_side=10, expiries=2):
    """NIFTY CE/PE keys for the nearest `expiries` (including today's) within ATM +/- N strikes."""
    if spot <= 0:
        raise ValueError('spot must be positive')
    rows = []
    for r in records:
        if r.get('segment') != 'NSE_FO' or r.get('instrument_type') not in ('CE', 'PE'):
            continue
        if str(r.get('underlying_symbol', '')).upper() not in ('NIFTY', 'NIFTY 50') and r.get('underlying_key') != INDICES['NIFTY']:
            continue
        try:
            exp = normalize_expiry(r['expiry']); strike = float(r['strike_price'])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if exp < today or not r.get('instrument_key'):
            continue
        rows.append((exp, strike, r))
    if not rows:
        raise ValueError('no NIFTY options found in instrument master')
    chosen_exp = sorted({e for e, _, _ in rows})[:expiries]
    atm = round(spot / STRIKE_STEP) * STRIKE_STEP
    lo, hi = atm - strikes_each_side * STRIKE_STEP, atm + strikes_each_side * STRIKE_STEP
    keys = sorted({r['instrument_key'] for e, s, r in rows if e in chosen_exp and lo <= s <= hi})
    meta = {r['instrument_key']: dict(expiry=e.isoformat(), strike=s, type=r['instrument_type'],
                                      symbol=r.get('trading_symbol', ''), lot=r.get('lot_size'))
            for e, s, r in rows if r['instrument_key'] in keys}
    return keys, meta, [e.isoformat() for e in chosen_exp]


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def parse_feed(feed):
    """Flatten one decoded V3 feed (MessageToDict form) into a state dict."""
    full = feed.get('fullFeed') or {}
    m = full.get('marketFF') or full.get('indexFF') or {}
    ltpc = m.get('ltpc') or feed.get('ltpc') or {}
    out = dict(ltp=_num(ltpc.get('ltp')), ltt=ltpc.get('ltt'), ltq=ltpc.get('ltq'))
    quotes = ((m.get('marketLevel') or {}).get('bidAskQuote') or [])
    if quotes:
        q = quotes[0]
        out.update(bid=_num(q.get('bidP')), bid_q=q.get('bidQ'), ask=_num(q.get('askP')), ask_q=q.get('askQ'))
    if 'oi' in m: out['oi'] = _num(m.get('oi'))
    if 'iv' in m: out['iv'] = _num(m.get('iv'))
    if 'vtt' in m: out['vtt'] = m.get('vtt')
    g = m.get('optionGreeks') or {}
    if 'delta' in g: out['delta'] = _num(g.get('delta'))
    return {k: v for k, v in out.items() if v is not None}


class SecondSnapshots:
    """Keeps latest state per instrument; writes one row per updated instrument per second."""

    def __init__(self, writer):
        self.writer = writer; self.state = {}; self.dirty = set(); self.lock = threading.Lock(); self.rows = 0

    def on_message(self, msg):
        feeds = (msg or {}).get('feeds') or {}
        with self.lock:
            for key, feed in feeds.items():
                upd = parse_feed(feed)
                if upd:
                    self.state.setdefault(key, {}).update(upd); self.dirty.add(key)

    def flush(self, ts_ms):
        with self.lock:
            keys, self.dirty = sorted(self.dirty), set()
            for k in keys:
                s = self.state[k]
                self.writer.writerow([ts_ms, k] + [s.get(f, '') for f in FIELDS[2:]]); self.rows += 1
        return len(keys)


def compact_chain(chain, ts):
    rows = []
    for r in chain or []:
        row = {'ts': ts, 'strike': r.get('strike_price'), 'spot': r.get('underlying_spot_price'), 'pcr': r.get('pcr')}
        for side, tag in (('call_options', 'ce'), ('put_options', 'pe')):
            md = ((r.get(side) or {}).get('market_data') or {}); gk = ((r.get(side) or {}).get('option_greeks') or {})
            row.update({f'{tag}_ltp': md.get('ltp'), f'{tag}_oi': md.get('oi'), f'{tag}_prev_oi': md.get('prev_oi'),
                        f'{tag}_vol': md.get('volume'), f'{tag}_iv': gk.get('iv'), f'{tag}_delta': gk.get('delta')})
        rows.append(row)
    return rows


def upload_private(local: Path, dest_path: str):
    from deploy.private_journal_sync import DEST, call
    token = os.environ.get('JOURNAL_REPO_TOKEN')
    if not token:
        print('JOURNAL_REPO_TOKEN missing: upload skipped'); return False
    repo = call('/repos/' + DEST, token)
    if repo.get('private') is not True:
        raise RuntimeError('destination not private: upload refused')
    path = '/repos/' + DEST + '/contents/' + dest_path
    sha = None
    try:
        sha = call(path, token).get('sha')
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
    payload = {'message': f'ticks: {dest_path}', 'content': base64.b64encode(local.read_bytes()).decode('ascii')}
    if sha:
        payload['sha'] = sha
    call(path, token, 'PUT', payload)
    print('uploaded', dest_path, local.stat().st_size, 'bytes'); return True


def run(phase, until, strikes, outdir, upload):
    import upstox_client
    today = dt.datetime.now(IST).date()
    from india_trader.trading_calendar import is_trading_day
    if not is_trading_day(today):
        print('Not a trading day:', today); return 0
    reader = UpstoxReader()
    try:
        records = load_today_master()
    except Exception:
        sync_instruments(); records = load_today_master()
    ltp = reader.get('/v3/market-quote/ltp', {'instrument_key': INDICES['NIFTY']}) or {}
    spot = next((float(v.get('last_price')) for v in ltp.values() if isinstance(v, dict) and v.get('last_price')), 0.0)
    keys, meta, exps = select_option_keys(records, spot, today, strikes)
    all_keys = [INDICES['NIFTY'], VIX_KEY] + keys
    print(f'{phase}: spot {spot} expiries {exps} instruments {len(all_keys)} until {until}', flush=True)
    out = Path(outdir); out.mkdir(parents=True, exist_ok=True)
    stem = f'{today.isoformat()}_{phase}'
    (out / f'{stem}_instruments.json').write_text(json.dumps(dict(spot=spot, expiries=exps, meta=meta)))
    tick_path = out / f'{stem}_ticks.csv.gz'; chain_path = out / f'{stem}_chain.jsonl.gz'
    end = dt.datetime.combine(today, dt.time.fromisoformat(until), IST)
    with gzip.open(tick_path, 'wt', newline='') as tf, gzip.open(chain_path, 'wt') as cf:
        w = csv.writer(tf); w.writerow(FIELDS); snap = SecondSnapshots(w)
        cfg = upstox_client.Configuration(); cfg.access_token = reader.token
        streamer = upstox_client.MarketDataStreamerV3(upstox_client.ApiClient(cfg), all_keys, 'full')
        streamer.on('message', snap.on_message)
        streamer.on('error', lambda e: print('stream error', type(e).__name__, flush=True))
        streamer.auto_reconnect(True, 5, 200)
        streamer.connect()
        last_chain = 0.0
        while dt.datetime.now(IST) < end:
            now = time.time(); time.sleep(max(0.0, 1 - (now % 1)))
            snap.flush(int(time.time()) * 1000)
            if time.time() - last_chain >= 60:
                last_chain = time.time()
                try:
                    ts = dt.datetime.now(IST).isoformat(timespec='seconds')
                    for row in compact_chain(reader.option_chain(INDICES['NIFTY'], exps[0]), ts):
                        cf.write(json.dumps(row) + '\n')
                except Exception as exc:
                    print('chain snapshot failed', type(exc).__name__, flush=True)
            if int(time.time()) % 600 == 0:
                print(dt.datetime.now(IST).strftime('%H:%M'), 'rows', snap.rows, flush=True)
        try:
            streamer.disconnect()
        except Exception:
            pass
    print(f'{phase}: wrote {snap.rows} tick rows', flush=True)
    if upload:
        for p in (tick_path, chain_path, out / f'{stem}_instruments.json'):
            for part in split_file(p):
                upload_private(part, f'ticks/{today.isoformat()}/{part.name}')
    return snap.rows


def split_file(path: Path, limit=20 * 1024 * 1024):
    """Keep each uploaded object well under GitHub's per-file limits (rejoin parts with cat)."""
    data = path.read_bytes()
    if len(data) <= limit:
        return [path]
    parts = []
    for n, start in enumerate(range(0, len(data), limit)):
        part = path.with_name(f'{path.name}.part{n:02d}')
        part.write_bytes(data[start:start + limit]); parts.append(part)
    return parts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--phase', required=True, choices=['morning', 'afternoon', 'day'])
    ap.add_argument('--until', required=True, help='IST HH:MM to stop recording')
    ap.add_argument('--strikes', type=int, default=10)
    ap.add_argument('--outdir', default='trader/ticks')
    ap.add_argument('--upload', action='store_true')
    a = ap.parse_args()
    run(a.phase, a.until, a.strikes, a.outdir, a.upload)


if __name__ == '__main__':
    main()
