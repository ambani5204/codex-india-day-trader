"""Entry/exit repair experiments for loss-making strategies, research only."""
import argparse
import json
from dataclasses import asdict,replace
from pathlib import Path
from .all_strategies_research import replay,RISK
from .strategy_specific_research import prepare_variant
from .strategy_training import select,passes
from .macd_research import load
from .utmacd_research import summarize

ENTRIES={
 'S1_orb':{'buffer_points':10},
 'S2_supertrend_sma':{},
 'S3_utbot_macd':{'ut_key':2,'ut_atr':14,'confirm_window':1},
 'S4_buffer_breakout':{'buffer_pct':.15},
 'S5_sma_rsi':{'sma_n':30,'rsi_long':60,'rsi_short':40},
 'S7_reversal_v1':{'wick_body_ratio':3,'tag_pct':.00025,'prior_levels':True},
 'S9_three_candle_v2':{},
 'S10_macd_crossover':{'corrected_macd':True},
}
EXITS={
 'sl20_tp40':dict(sl_points=20,tp_points=40,trail_start=None,trail_step=None),
 'trail15_gap10':dict(sl_points=30,tp_points=45,trail_start=15,trail_step=10),
 'trail20_gap15':dict(sl_points=30,tp_points=60,trail_start=20,trail_step=15),
}


def candidate_specs(name):
    original=RISK[name]
    entries=ENTRIES[name]
    result=[('baseline',{},original)]
    if entries: result.append(('entry_only',entries,original))
    result.extend((label,entries,replace(original,**params)) for label,params in EXITS.items())
    return result


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--cache',required=True)
    ap.add_argument('--out',required=True)
    args=ap.parse_args()
    days,hashes,excluded=load(args.cache,'NIFTY')
    dates=sorted(days)
    if len(dates)<100: raise ValueError('Insufficient complete sessions')
    a,b=int(len(dates)*.6),int(len(dates)*.8)
    chunks=[{d:days[d] for d in ds} for ds in (dates[:a],dates[a:b],dates[b:])]
    results=[]
    for name in ENTRIES:
        baseline=prepare_variant(days,name,{})
        adapted=prepare_variant(days,name,ENTRIES[name]) if ENTRIES[name] else baseline
        specs=candidate_specs(name)
        candidates=[]
        for label,params,risk in specs:
            signals=baseline if label=='baseline' else adapted
            rows,_=replay(chunks[0],name,signals,.15,risk_override=risk)
            candidates.append(dict(rule=label,entry_params=params,risk=asdict(risk),training=summarize(rows)))
        chosen=select(candidates)
        row=dict(strategy=name,candidates=candidates,selected=chosen,status='REJECT_TRAINING')
        if chosen:
            index=candidates.index(chosen)
            label,params,risk=specs[index]
            signals=baseline if label=='baseline' else adapted
            val,_=replay(chunks[1],name,signals,.15,risk_override=risk)
            final,_=replay(chunks[2],name,signals,.15,risk_override=risk)
            row.update(validation=summarize(val),diagnostic_final=summarize(final))
            row['status']='RESEARCH_ONLY_NEEDS_FRESH_QUOTES' if passes(row['validation']) and passes(row['diagnostic_final']) else 'SUSPENDED_RESEARCH'
        results.append(row)
        print(json.dumps(row),flush=True)
    report=dict(scope='PROXY RESEARCH, NOT OPTIONS P&L',contract='docs/losing-strategies-contract.md',
        sessions=len(days),date_range=[str(dates[0]),str(dates[-1])],partition_sessions=list(map(len,chunks)),
        candidate_count=sum(len(r['candidates']) for r in results),results=results,source_hashes=hashes,excluded_sessions=excluded,
        runtime_changed=False,untouched=['S8_ema9_ema15_v2'],blocked=['S6_daily_equity_history','SENSEX_cache'],
        limitations='Hypothetical7DTEATM15%IVqty65; no actualquotes/IV/expirydata; trailing/SLsampled5min; reuseddates; no promotion')
    target=Path(args.out)
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(report,indent=2),encoding='utf-8')

if __name__=='__main__': main()
