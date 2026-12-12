"""Finite training-only rule selection on cached index scenarios."""
import argparse
import datetime as dt
import json
from pathlib import Path
from .indicators import macd
from .all_strategies_research import prepare,replay,INTRADAY
from .macd_research import load
from .utmacd_research import summarize
from .strategies.common import OPEN,CLOSE

RULES=('baseline','before12','before13','skip_noon','11to13','confirm_price','confirm_momentum')


def allowed(now,rule):
    t=now.time()
    return (rule=='baseline' or rule=='before12' and t<dt.time(12)
            or rule=='before13' and t<dt.time(13)
            or rule=='skip_noon' and not dt.time(12)<=t<dt.time(13)
            or rule=='11to13' and dt.time(11)<=t<dt.time(13))


def transform(days,signals,rule):
    if rule not in RULES: raise ValueError('Unknown frozen rule')
    if not rule.startswith('confirm'):
        return {d:{t:[e for e in events if e.action!=OPEN or allowed(t,rule)] for t,events in times.items()} for d,times in signals.items()}
    allbars=[b for _,bars in sorted(days.items()) for b in bars]
    _,_,hist=macd([b.close for b in allbars],12,26,9)
    index={b.time:i for i,b in enumerate(allbars)}
    result={}
    for day,bars in sorted(days.items()):
        times={}
        pending=None
        for j,b in enumerate(bars):
            now=b.time
            original=signals[day].get(now,[])
            exits=[e for e in original if e.action==CLOSE]
            events=list(exits)
            if exits or pending and now>pending[1]+dt.timedelta(minutes=10): pending=None
            if pending and j>=2 and now>pending[1] and now.time()<dt.time(14,45):
                event,_=pending
                prev,older=bars[j-1],bars[j-2]
                i=index[prev.time]
                breakout=prev.close>older.high if event.side==1 else prev.close<older.low
                momentum=hist[i] is not None and hist[i-1] is not None and (hist[i]-hist[i-1])*event.side>0
                if breakout and (rule=='confirm_price' or momentum):
                    events.append(event)
                    pending=None
            for e in original:
                if e.action==OPEN: pending=(e,now)
            times[now]=events
        result[day]=times
    return result


def select(candidates):
    eligible=[r for r in candidates if r['training']['trades']>=100 and r['training']['proxy_net']>0
              and (r['training']['profit_factor'] or 0)>=1.2 and r['training']['doubled_cost_net']>0]
    return max(eligible,key=lambda r:r['training']['profit_factor']) if eligible else None


def passes(m):
    return m['trades']>=50 and (m['profit_factor'] or 0)>=1.2 and m['proxy_net']>0 and m['doubled_cost_net']>0 and (m['win_pct'] or 0)>=70


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--cache',required=True)
    ap.add_argument('--out',required=True)
    args=ap.parse_args()
    days,hashes,excluded=load(args.cache,'NIFTY')
    dates=sorted(days)
    if len(dates)<100: raise ValueError('Insufficient complete dates')
    a,b=int(len(dates)*.6),int(len(dates)*.8)
    chunks=[{d:days[d] for d in ds} for ds in (dates[:a],dates[a:b],dates[b:])]
    results=[]
    for name in INTRADAY:
        signals=prepare(days,name)
        candidates=[]
        for rule in RULES:
            filtered=transform(days,signals,rule)
            rows,_=replay(chunks[0],name,filtered,.15)
            candidates.append(dict(rule=rule,training=summarize(rows)))
        chosen=select(candidates)
        row=dict(strategy=name,training_candidates=candidates,selected=chosen,status='REJECT_TRAINING')
        if chosen:
            filtered=transform(days,signals,chosen['rule'])
            validation,_=replay(chunks[1],name,filtered,.15)
            final,_=replay(chunks[2],name,filtered,.15)
            row.update(validation=summarize(validation),diagnostic_final=summarize(final))
            row['status']='RESEARCH_ONLY_NEEDS_FRESH_QUOTES' if passes(row['validation']) and passes(row['diagnostic_final']) else 'SUSPENDED_RESEARCH'
        results.append(row)
        print(json.dumps(row),flush=True)
    report=dict(scope='PROXY RESEARCH, NOT OPTIONS P&L',contract='docs/strategy-training-contract.md',
        sessions=len(days),date_range=[str(dates[0]),str(dates[-1])],partition_sessions=list(map(len,chunks)),
        source_hashes=hashes,excluded_sessions=excluded,rules=list(RULES),candidate_count=len(INTRADAY)*len(RULES),
        results=results,blocked={'S6_equity_rsima_scanner':'Daily equity instrument history required','SENSEX':'No source cache'},
        runtime_changed=False,qualification='All dates reused; hypothetical7DTE15%IVqty65; no actual option quotes/expiry checks; no automatic deployment')
    out=Path(args.out)
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,indent=2),encoding='utf-8')

if __name__=='__main__': main()
