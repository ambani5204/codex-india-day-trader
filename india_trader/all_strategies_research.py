"""Independent suite scenarios: PROXY RESEARCH, not actual options P&L."""
import argparse
import datetime as dt
import hashlib
import inspect
import json
from dataclasses import asdict
from pathlib import Path
from .macd_research import load
from .utmacd_research import ScenarioQuotes,schedule,summarize
from .strategies import three_candle
from .strategies.paper_exec import PaperExecutionEngine
from .strategies.suite_runner import DETECTORS,INTRADAY
from .strategies.suite_live_sidecar import RISK,LOSS_RULES


def prepare(days,name):
    detector=DETECTORS[name]
    result={}
    old=dict(three_candle._prior_bars)
    prior=[]
    try:
        for day,bars in sorted(days.items()):
            if name==three_candle.NAME:
                three_candle.set_prior_bars('NIFTY',prior)
            result[day]=schedule(detector(bars))
            prior=bars
    finally:
        three_candle._prior_bars.clear()
        three_candle._prior_bars.update(old)
    return result


def replay(days,name,signals,iv,risk_override=None):
    rows=[]
    blocks=opens=0
    risk=RISK[name] if risk_override is None else risk_override
    rules=LOSS_RULES[name]
    for day,bars in sorted(days.items()):
        quotes=ScenarioQuotes(iv)
        engine=PaperExecutionEngine(quotes,'1505',capital_inr=0)
        engine.set_rules(name,'NIFTY',max_consecutive_losses=rules['max_consec'],
                         cooldown_bars_after_sl=rules['cooldown_bars'],bar_seconds=300)
        risk_map={name+'|NIFTY':risk}
        for b in bars:
            quotes.set(b.open,b.time)
            engine.on_tick(b.time,risk_map)
            if b.time.time()>=dt.time(15,5): break
            for event in signals[day].get(b.time,[]):
                engine.on_signal(event,'NIFTY',risk,b.time)
        assert not any(book.position for book in engine.books.values())
        for row in engine.audit:
            if row['action']=='CLOSE': rows.append(dict(day=str(day),**row))
            if row['action']=='OPEN': opens+=1
            if row['action']=='OPEN_BLOCKED': blocks+=1
    assert opens==len(rows)
    return rows,blocks


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--cache',required=True)
    ap.add_argument('--out',required=True)
    args=ap.parse_args()
    days,hashes,excluded=load(args.cache,'NIFTY')
    dates=sorted(days)
    if len(dates)<100: raise ValueError('Insufficient complete sessions')
    a,b=int(len(dates)*.6),int(len(dates)*.8)
    scopes=[set(map(str,s)) for s in (dates[:a],dates[a:b],dates[b:])]
    coverage={name:('INTRADAY_SCENARIO' if name in INTRADAY else 'BLOCKED_DAILY_EQUITY_HISTORY_REQUIRED') for name in DETECTORS}
    results=[]
    for name in INTRADAY:
        signals=prepare(days,name)
        source=Path(inspect.getsourcefile(DETECTORS[name]))
        scenarios=[]
        for iv in (.15,.10,.25):
            rows,blocks=replay(days,name,signals,iv)
            row=dict(assumed_iv=iv,overall=summarize(rows),blocked_entries=blocks,
                periods={label:summarize([r for r in rows if r['day'] in scope]) for label,scope in zip(('train','validation','diagnostic_final'),scopes)},trades=rows)
            scenarios.append(row)
            print(json.dumps(dict(strategy=name,iv=iv,**row['overall'])),flush=True)
        results.append(dict(strategy=name,detector_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
            risk=asdict(RISK[name]),loss_rules=LOSS_RULES[name],scenarios=scenarios,
            status='UNQUALIFIED_PROXY' if scenarios[0]['overall']['trades'] else 'NO_TRADES_IN_THIS_CONFIGURATION'))
    report=dict(scope='PROXY RESEARCH, NOT OPTIONS P&L',market='NIFTY',sessions=len(days),
        date_range=[str(dates[0]),str(dates[-1])],coverage=coverage,source_hashes=hashes,excluded_sessions=excluded,
        contract='docs/all-strategies-research-contract.md',results=results,
        limitations='Hypothetical7DTE ATM,fixedIV,qty65,estimatedfees; no verified historical option quotes/expiries/lot changes; 5min sampled stops; reused dates; no promotion. Detector adapter internal swallowed errors not independently instrumented.')
    target=Path(args.out)
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(report,indent=2),encoding='utf-8')

if __name__=='__main__': main()
