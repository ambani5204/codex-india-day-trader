"""Causal five-minute confirmation study; hypothetical premium PROXY RESEARCH."""
import argparse
import datetime as dt
import json
from pathlib import Path
from .indicators import macd,sma
from .macd_research import aggregate,close,entry_allowed,evaluate,load,metrics


def crossover(line,signal,i):
    if i<1 or any(x is None for x in (line[i-1],signal[i-1],line[i],signal[i])):
        return 0
    return 1 if line[i-1]<=signal[i-1] and line[i]>signal[i] else -1 if line[i-1]>=signal[i-1] and line[i]<signal[i] else 0


def confirmed(bar,previous,hist,oldhist,side,rule):
    if rule not in ('price','momentum','strength'):
        raise ValueError('Unregistered confirmation')
    breakout=bar.close>previous.high if side==1 else bar.close<previous.low
    if not breakout: return False
    if rule=='price': return True
    if hist is None or oldhist is None or (hist-oldhist)*side<=0: return False
    if rule=='momentum': return True
    span=bar.high-bar.low
    return span>0 and ((bar.close-bar.low)/span>=2/3 if side==1 else (bar.high-bar.close)/span>=2/3)


def replay(days,rule,exit_minutes):
    ordered=sorted(days.items())
    all5=[b for _,bars in ordered for b in bars]
    all10=[b for _,bars in ordered for b in aggregate(bars,10)]
    l5,s5,h5=macd([b.close for b in all5],12,26,9)
    l10,s10,_=macd([b.close for b in all10],12,26,9)
    avg=sma([b.close for b in all10],200)
    setup={b.time+dt.timedelta(minutes=10):(crossover(l10,s10,i),b.close,avg[i],l10[i]) for i,b in enumerate(all10)}
    indexes={b.time:i for i,b in enumerate(all5)}
    trades=[]
    for day,bars in ordered:
        position=pending=None
        for j,b in enumerate(bars):
            now=b.time
            if now.time()>=dt.time(15,25):
                if position: trades.append(close(position,b.open,now,str(day)))
                position=pending=None
                break
            cross,spot,ma,line=setup.get(now,(0,None,None,None))
            prev=bars[j-1] if j else None
            idx=indexes[prev.time] if prev else 0
            cross5=crossover(l5,s5,idx) if prev else 0
            exit_cross=cross if exit_minutes==10 else cross5
            if position and exit_cross==-position['side']:
                trades.append(close(position,b.open,now,str(day)))
                position=None
            if pending and (now>pending['until'] or cross==-pending['side']): pending=None
            if position is None and pending and now>pending['at'] and dt.time(11)<=now.time()<dt.time(14,30) and j>=2:
                if confirmed(prev,bars[j-2],h5[idx],h5[idx-1],pending['side'],rule):
                    position=dict(side=pending['side'],spot=b.open,at=now)
                    pending=None
            if position is None and cross and dt.time(11)<=now.time()<dt.time(14,30) and entry_allowed(cross,spot,ma,line,'contrarian'):
                pending=dict(side=cross,at=now,until=now+dt.timedelta(minutes=10))
    return trades


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--cache',required=True)
    ap.add_argument('--out',required=True)
    args=ap.parse_args()
    days,hashes,excluded=load(args.cache,'NIFTY')
    dates=sorted(days)
    if len(dates)<100: raise ValueError('Insufficient complete sessions')
    a,b=int(len(dates)*.6),int(len(dates)*.8)
    scopes=[set(str(d) for d in chunk) for chunk in (dates[:a],dates[a:b],dates[b:])]
    candidates=[]
    variants=[('baseline',10)]+[(r,e) for r in ('price','momentum','strength') for e in (10,5)]
    for rule,exit_minutes in variants:
        trades=evaluate(days,10,200,'SMA') if rule=='baseline' else replay(days,rule,exit_minutes)
        parts={name:metrics([t for t in trades if t['day'] in scope]) for name,scope in zip(('train','validation','diagnostic_final'),scopes)}
        row=dict(rule=rule,exit_minutes=exit_minutes,**parts)
        candidates.append(row)
        print(json.dumps(row),flush=True)
    eligible=[r for r in candidates if r['train']['trades']>=100 and r['train']['proxy_net']>0 and r['train']['profit_factor'] is not None]
    selected=max(eligible,key=lambda r:r['train']['profit_factor']) if eligible else None
    def passes(m):
        return m['trades']>=50 and m['win_pct']>=70 and (m['profit_factor'] or 0)>=1.2 and m['doubled_cost_net']>0
    report=dict(scope='PROXY RESEARCH, NOT OPTIONS P&L',sessions=len(days),date_range=[str(dates[0]),str(dates[-1])],
        source_hashes=hashes,excluded_sessions=excluded,candidates=candidates,selected_on_training=selected,
        target_pass=bool(selected and passes(selected['validation']) and passes(selected['diagnostic_final'])),
        limitations='Reused dates; hypothetical7DTE ATM15%IV qty65; no verified expiry exclusion or historical option bid/ask; no stop/target; no qualification')
    target=Path(args.out)
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(report,indent=2),encoding='utf-8')

if __name__=='__main__': main()
