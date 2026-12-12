"""Strategy-specific research candidates; no runtime registration."""
import argparse
import datetime as dt
import json
from pathlib import Path
from .all_strategies_research import prepare,replay,DETECTORS,INTRADAY
from .indicators import macd,sma
from .macd_research import load
from .macd_confirmation_research import crossover
from .strategy_training import select,passes,transform
from .utmacd_research import schedule,summarize
from .strategies import three_candle
from .strategies.common import OPEN,CLOSE,SignalEvent

VARIANTS={
 'S1_orb':[{'buffer_points':10},{'range_end_ist':'0930','buffer_points':10}],
 'S2_supertrend_sma':[{'sma_n':30,'st_mult':4},{'sma_n':30,'st_period':14,'st_mult':4}],
 'S3_utbot_macd':[{'ut_key':2},{'ut_key':2,'ut_atr':14,'confirm_window':1}],
 'S4_buffer_breakout':[{'buffer_pct':.15},{'ref_block_minutes':30,'buffer_pct':.2}],
 'S5_sma_rsi':[{'rsi_long':60,'rsi_short':40},{'sma_n':30,'rsi_long':60,'rsi_short':40}],
 'S7_reversal_v1':[{'wick_body_ratio':3,'tag_pct':.00025},{'wick_body_ratio':3,'tag_pct':.00025,'prior_levels':True}],
 'S8_ema9_ema15_v2':[{'angle_min':25,'body_min':.9},{'angle_min':30,'body_min':.9}],
 'S9_three_candle_v2':[{'setup_body_fraction':.6},{'setup_body_fraction':.7}],
 'S10_macd_crossover':[{'corrected_macd':True},{'corrected_macd':True,'confirm_price':True}],
}


def corrected_macd(bars):
    """Completed five-minute bars,50SMA,priorhistory,unconditional crossover exits."""
    ordered=sorted(bars,key=lambda b:b.time)
    day=ordered[-1].time.date()
    values=[b.close for b in ordered]
    line,signal,_=macd(values,12,26,9)
    avg=sma(values,50)
    pos=0
    events=[]
    for i,b in enumerate(ordered):
        if b.time.date()!=day: continue
        side=crossover(line,signal,i)
        if pos and (b.time.time()>=dt.time(15,5) or side==-pos):
            events.append(SignalEvent(b.time.isoformat(),CLOSE,pos,b.close,'EOD' if b.time.time()>=dt.time(15,5) else 'REVERSE','S10_macd_crossover'))
            pos=0
        if not pos and side and dt.time(11)<=b.time.time()<dt.time(14,30) and avg[i] is not None:
            if (b.close-avg[i])*side<0:
                events.append(SignalEvent(b.time.isoformat(),OPEN,side,b.close,'ENTRY','S10_macd_crossover'))
                pos=side
    return events


def prepare_variant(days,name,params):
    if not params: return prepare(days,name)
    result={}
    old=dict(three_candle._prior_bars)
    history=[]
    prior=[]
    try:
        for day,bars in sorted(days.items()):
            options=dict(params)
            prior_levels=options.pop('prior_levels',False)
            body=options.pop('setup_body_fraction',None)
            corrected=options.pop('corrected_macd',False)
            options.pop('confirm_price',None)
            if name==three_candle.NAME: three_candle.set_prior_bars('NIFTY',prior)
            events=corrected_macd(history[-250:]+bars) if corrected else DETECTORS[name](prior+bars if prior_levels else bars,**options)
            if body is not None:
                by_time={b.time.isoformat():b for b in bars}
                events=[e for e in events if e.action!=OPEN or
                        (by_time[e.bar_time].high>by_time[e.bar_time].low and
                         abs(by_time[e.bar_time].close-by_time[e.bar_time].open)/(by_time[e.bar_time].high-by_time[e.bar_time].low)>=body)]
            result[day]=schedule(events)
            history.extend(bars)
            prior=bars
    finally:
        three_candle._prior_bars.clear()
        three_candle._prior_bars.update(old)
    return transform(days,result,'confirm_price') if params.get('confirm_price') else result


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--cache',required=True)
    ap.add_argument('--out',required=True)
    args=ap.parse_args()
    days,hashes,excluded=load(args.cache,'NIFTY')
    dates=sorted(days)
    if len(dates)<100: raise ValueError('Insufficient sessions')
    a,b=int(len(dates)*.6),int(len(dates)*.8)
    chunks=[{d:days[d] for d in ds} for ds in (dates[:a],dates[a:b],dates[b:])]
    results=[]
    for name in INTRADAY:
        variants=[{}]+VARIANTS[name]
        prepared=[]
        candidates=[]
        for i,params in enumerate(variants):
            signals=prepare_variant(days,name,params)
            prepared.append(signals)
            rows,_=replay(chunks[0],name,signals,.15)
            candidates.append(dict(rule='baseline' if i==0 else f'variant{i}',params=params,training=summarize(rows)))
        chosen=select(candidates)
        row=dict(strategy=name,candidates=candidates,selected=chosen,status='REJECT_TRAINING')
        if chosen:
            signals=prepared[candidates.index(chosen)]
            val,_=replay(chunks[1],name,signals,.15)
            final,_=replay(chunks[2],name,signals,.15)
            row.update(validation=summarize(val),diagnostic_final=summarize(final))
            row['status']='RESEARCH_ONLY_NEEDS_FRESH_QUOTES' if passes(row['validation']) and passes(row['diagnostic_final']) else 'SUSPENDED_RESEARCH'
        results.append(row)
        print(json.dumps(row),flush=True)
    report=dict(scope='PROXY RESEARCH, NOT OPTIONS P&L',contract='docs/strategy-specific-contract.md',
        sessions=len(days),date_range=[str(dates[0]),str(dates[-1])],source_hashes=hashes,excluded_sessions=excluded,
        partition_sessions=list(map(len,chunks)),candidate_count=sum(len(r['candidates']) for r in results),results=results,
        blocked={'S6':'Daily equity dataset required','SENSEX':'No cache'},runtime_changed=False,
        limitations='Hypothetical7DTEATM15%IVqty65,estimatedcosts; no actualquotes/expirycalendar; sampled5minstops; reuseddates; all changes isolated research')
    target=Path(args.out)
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(report,indent=2),encoding='utf-8')

if __name__=='__main__': main()
