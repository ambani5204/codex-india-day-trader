"""Finite offline MACD sensitivity study. PROXY RESEARCH, not options P&L."""
import argparse
import datetime as dt
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from .core import Bar, IST
from .historical_backtest import _bar_from_json
from .indicators import ema, sma, macd
from .options_pricing import price
from .paper_sim import option_fees


def load(cache, market):
    rows, hashes = {}, {}
    for path in sorted(Path(cache).glob(f'{market}_*_5m.json')):
        raw = path.read_bytes()
        payload = json.loads(raw)
        if payload.get('source') != 'UPSTOX_V3_HISTORICAL' or payload.get('market') != market:
            raise ValueError('Invalid source metadata')
        hashes[path.name] = hashlib.sha256(raw).hexdigest()
        for row in payload['bars']:
            b = _bar_from_json(row)
            if b.time in rows and rows[b.time] != b:
                raise ValueError('Conflicting overlapping candles')
            rows[b.time] = b
    days = defaultdict(list)
    for b in sorted(rows.values(), key=lambda b: b.time):
        if dt.time(9,15) <= b.time.time() < dt.time(15,30):
            days[b.time.date()].append(b)
    complete, excluded = {}, []
    for day, bars in days.items():
        expected = [dt.time(9 + (15 + i*5)//60, (15+i*5)%60) for i in range(75)]
        if [b.time.time() for b in bars] == expected:
            complete[day] = bars
        else:
            excluded.append(str(day))
    return complete, hashes, excluded


def aggregate(bars, minutes):
    size = minutes // 5
    result = []
    for i in range(0, len(bars)-size+1, size):
        group = bars[i:i+size]
        result.append(Bar(group[0].time, group[0].open,
                          max(b.high for b in group), min(b.low for b in group),
                          group[-1].close, sum(b.volume for b in group)))
    return result


def entry_allowed(cross, spot, average, macd_line, mode):
    if mode not in ('contrarian', 'trend', 'trend_zero'):
        raise ValueError('Unknown entry hypothesis')
    if cross == 0 or average is None:
        return False
    aligned = (spot-average)*cross
    if mode == 'contrarian':
        return aligned < 0
    return aligned > 0 and (mode == 'trend' or macd_line*cross > 0)


def evaluate(days, minutes, length, kind, mode='contrarian'):
    history = [b.close for _, bars in sorted(days.items()) for b in aggregate(bars, minutes)]
    line, signal, _ = macd(history, 12, 26, 9)
    avg = (sma if kind == 'SMA' else ema)(history, length)
    before, trades = 0, []
    for day, bars in sorted(days.items()):
        grouped = aggregate(bars, minutes)
        position = None
        for j, b in enumerate(grouped):
            i = before+j
            close_at = b.time + dt.timedelta(minutes=minutes)
            # Trade after observing the full candle, using next five-minute open.
            next_bar = next((x for x in bars if x.time == close_at), None)
            if i == 0 or any(x is None for x in (line[i-1], signal[i-1], line[i], signal[i])):
                continue
            cross = 1 if line[i-1] <= signal[i-1] and line[i] > signal[i] else -1 if line[i-1] >= signal[i-1] and line[i] < signal[i] else 0
            if position and cross == -position['side'] and next_bar and close_at.time() < dt.time(15,25):
                trades.append(close(position, next_bar.open, close_at, str(day)))
                position = None
            if position is None and next_bar and dt.time(11) <= close_at.time() < dt.time(14,30) and avg[i] is not None:
                if entry_allowed(cross, b.close, avg[i], line[i], mode):
                    position = dict(side=cross, spot=next_bar.open, at=close_at)
        if position:
            trades.append(close(position, bars[-1].open, bars[-1].time, str(day)))
        before += len(grouped)
    return trades


def close(position, spot, at, day):
    call = position['side'] == 1
    strike = round(position['spot']/50)*50
    term = 7/365
    buy_mid = price(position['spot'], strike, term, .065, .15, call)
    elapsed = (at-position['at']).total_seconds()/(365*86400)
    sell_mid = price(spot, strike, max(term-elapsed,1e-6), .065, .15, call)
    buy, sell = buy_mid+1, max(.05, sell_mid-1)
    fees = option_fees(buy, sell, 65, 'NFO', 'UPSTOX')['total']
    gross = (sell-buy)*65
    return dict(day=day, net=gross-fees,
                stressed=(sell_mid-buy_mid)*65-4*65-2*fees)


def metrics(trades):
    nets = [t['net'] for t in trades]
    gains = sum(max(n,0) for n in nets)
    losses = -sum(min(n,0) for n in nets)
    equity = peak = drawdown = 0
    for n in nets:
        equity += n
        peak = max(peak,equity)
        drawdown = max(drawdown,peak-equity)
    return dict(trades=len(nets), win_pct=round(100*sum(n>0 for n in nets)/len(nets),2) if nets else None,
                profit_factor=round(gains/losses,3) if losses else None,
                proxy_net=round(sum(nets),2), proxy_drawdown=round(drawdown,2),
                doubled_cost_net=round(sum(t['stressed'] for t in trades),2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--expanded', action='store_true', help='Include trend and zero-line hypotheses (72 total)')
    args = parser.parse_args()
    days, hashes, excluded = load(args.cache, 'NIFTY')
    dates = sorted(days)
    if len(dates) < 100:
        raise ValueError('Insufficient complete sessions')
    cuts = (int(len(dates)*.6),int(len(dates)*.8))
    partitions = (set(str(x) for x in dates[:cuts[0]]),set(str(x) for x in dates[cuts[0]:cuts[1]]),set(str(x) for x in dates[cuts[1]:]))
    candidates = []
    modes = ('contrarian', 'trend', 'trend_zero') if args.expanded else ('contrarian',)
    for mode in modes:
      for minutes in (5,10,15):
        for length in (20,50,100,200):
            for kind in ('SMA','EMA'):
                trades = evaluate(days, minutes, length, kind, mode)
                parts = [metrics([t for t in trades if t['day'] in p]) for p in partitions]
                row = dict(mode=mode,timeframe=minutes,ma=length,kind=kind,train=parts[0],validation=parts[1],diagnostic_final=parts[2])
                candidates.append(row)
                print(f'{mode} {minutes}m {kind}{length}: train={parts[0]["win_pct"]} val={parts[1]["win_pct"]} final={parts[2]["win_pct"]}',flush=True)
    eligible = [r for r in candidates if r['train']['trades'] >=100 and r['train']['profit_factor'] is not None and r['train']['proxy_net']>0]
    selected = max(eligible,key=lambda r:r['train']['profit_factor']) if eligible else None
    def passed(m):
        return m['trades']>=50 and m['win_pct']>=70 and (m['profit_factor'] or 0)>=1.2 and m['proxy_net']>0 and m['doubled_cost_net']>0
    target = bool(selected and passed(selected['validation']) and passed(selected['diagnostic_final']))
    result = dict(scope='PROXY RESEARCH — NOT OPTIONS P&L',date_range=[str(dates[0]),str(dates[-1])],
        complete_sessions=len(dates),excluded_sessions=excluded,source_hashes=hashes,
        contract='docs/macd-research-round2-contract.md' if args.expanded else 'docs/macd-research-contract.md',candidate_count=len(candidates),selected_on_training=selected,
        target_70pct_pass=target,qualification='UNQUALIFIED: missing actual options quotes/expiry calendar and fresh forward validation',
        assumptions='ATM 7-day hypothetical option; fixed IV15%; assumed qty65; fees once; 1pt/side slippage; no expiry-day exclusion; reused final dates',candidates=candidates)
    out = Path(args.out)
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in ('candidates','source_hashes','excluded_sessions')},indent=2))

if __name__ == '__main__':
    main()
