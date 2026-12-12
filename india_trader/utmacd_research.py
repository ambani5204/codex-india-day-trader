"""UT+MACD historical index scenario: PROXY RESEARCH, not options P&L."""
import argparse
import datetime as dt
import json
from collections import Counter,defaultdict
from pathlib import Path
from .macd_research import load,metrics
from .options_pricing import price
from .strategies import utbot_macd
from .strategies.common import OPEN,SignalEvent
from .strategies.paper_exec import OptionQuote,PaperExecutionEngine,RiskParams


class ScenarioQuotes:
    def __init__(self,iv):
        self.iv=iv
        self.contracts={}

    def set(self,spot,now):
        self.spot,self.now=spot,now

    def atm(self,market,side,signal_price,now):
        strike=round(self.spot/50)*50
        symbol=f'{market}:{strike}:{side}:{now.isoformat()}'
        self.contracts[symbol]=(strike,side==1,now)
        return self.quote(symbol,now)

    def quote(self,symbol,now):
        strike,call,entered=self.contracts[symbol]
        term=7/365-(now-entered).total_seconds()/(365*86400)
        mid=price(self.spot,strike,max(term,1e-6),.065,self.iv,call)
        return OptionQuote(symbol,max(.05,mid-1),max(.05,mid)+1,'NFO')


def schedule(signals):
    by_time=defaultdict(list)
    for event in signals:
        now=dt.datetime.fromisoformat(event.bar_time)+dt.timedelta(minutes=5)
        if event.action==OPEN and now.time()>=dt.time(14,45): continue
        if now.time()>=dt.time(15,5): continue
        by_time[now].append(event)
    return by_time


def replay(days,iv):
    rows=[]
    opens=blocks=0
    for day,bars in sorted(days.items()):
        quotes=ScenarioQuotes(iv)
        engine=PaperExecutionEngine(quotes,'1505',capital_inr=0)
        engine.set_rules(utbot_macd.NAME,'NIFTY',max_consecutive_losses=3,
                         cooldown_bars_after_sl=3,bar_seconds=300)
        risk=RiskParams(30,50,4,65,'NFO')
        risk_map={utbot_macd.NAME+'|NIFTY':risk}
        events=schedule(utbot_macd.signals(bars))
        for b in bars:
            now=b.time
            quotes.set(b.open,now)
            engine.on_tick(now,risk_map)
            if now.time()>=dt.time(15,5): break
            for event in events.get(now,[]):
                engine.on_signal(event,'NIFTY',risk,now)
        assert not any(book.position for book in engine.books.values())
        for row in engine.audit:
            if row['action']=='CLOSE': rows.append(dict(day=str(day),**row))
            if row['action']=='OPEN': opens+=1
            if row['action']=='OPEN_BLOCKED': blocks+=1
    assert opens==len(rows)
    return rows,blocks


def summarize(rows):
    base=metrics([dict(net=r['net_pnl'],stressed=r['net_pnl']-r['fees']-2*r['qty']) for r in rows])
    base.update(exit_types=dict(Counter(r['exit_type'] for r in rows)),
                fees=round(sum(r['fees'] for r in rows),2),
                gross=round(sum(r['gross_pnl'] for r in rows),2))
    return base


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--cache',required=True)
    ap.add_argument('--out',required=True)
    args=ap.parse_args()
    days,hashes,excluded=load(args.cache,'NIFTY')
    dates=sorted(days)
    if len(dates)<100: raise ValueError('Insufficient sessions')
    a,b=int(len(dates)*.6),int(len(dates)*.8)
    scopes=[set(map(str,s)) for s in (dates[:a],dates[a:b],dates[b:])]
    scenarios=[]
    for iv in (.15,.10,.25):
        trades,blocked=replay(days,iv)
        row=dict(assumed_iv=iv,overall=summarize(trades),blocked_entries=blocked,
                 periods={name:summarize([r for r in trades if r['day'] in scope]) for name,scope in zip(('train','validation','diagnostic_final'),scopes)},
                 trades=trades)
        scenarios.append(row)
        print(json.dumps({k:v for k,v in row.items() if k!='trades'}),flush=True)
    report=dict(scope='PROXY RESEARCH, NOT OPTIONS P&L',strategy=utbot_macd.NAME,market='NIFTY',
        sessions=len(days),date_range=[str(dates[0]),str(dates[-1])],source_hashes=hashes,excluded_sessions=excluded,
        contract='docs/utmacd-research-contract.md',scenarios=scenarios,
        status='UNQUALIFIED: assumed premiums/IV/lot/expiry; 5min sampled stops; reused dates',
        cost_stress='Subtract extra recorded fees and extra2premium points*qty on same exits; no alternate-fill replay')
    target=Path(args.out)
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(report,indent=2),encoding='utf-8')

if __name__=='__main__': main()
