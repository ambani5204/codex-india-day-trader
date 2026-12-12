"""Frozen, research-only diagnostics from recovered observed paper executions.

Never changes strategy settings, simulates alternate fills or promotes a model.
"""
import argparse,collections,csv,datetime as dt,json
from pathlib import Path
from deploy.history_recovery import digest,finite,stamp,day,IST

def metrics(rows):
    rows=sorted(rows,key=lambda r:stamp(r['exit_at']))
    values=[r['net_pnl'] for r in rows];loss=-sum(x for x in values if x<0);gain=sum(x for x in values if x>0)
    equity=peak=dd=0
    for value in values:equity+=value;peak=max(peak,equity);dd=max(dd,peak-equity)
    return {'trades':len(rows),'independent_dates':len({day(r['entry_at']) for r in rows}),
        'recorded_net_pnl':round(sum(values),2) if values else None,
        'double_charge_stress_net':round(sum(r['net_pnl']-r['charges'] for r in rows),2) if rows else None,
        'win_rate_pct':round(100*sum(x>0 for x in values)/len(values),2) if values else None,
        'profit_factor':round(gain/loss,3) if loss else None,'drawdown':round(dd,2) if values else None,
        'trailing_exits':sum(r.get('exit_reason')=='TRAIL' for r in rows)}

def review(recovery,current,contract):
    records=[dict(t['record']) for t in recovery['trades']]
    for r in current.get('trade_records',[]):
        if r.get('status')!='CLOSED':continue
        row=dict(r);row['provenance']={**row.get('provenance',{}),'capital_basis':'NATIVE_PAPER_50000'}
        records.append(row)
    records=[r for r in records if all(finite(r.get(k)) for k in ('net_pnl','charges','gross_pnl')) and r['charges']>=0
             and abs(r['gross_pnl']-r['charges']-r['net_pnl'])<=.02]
    ids=[r['trade_id'] for r in records]
    if len(ids)!=len(set(ids)):raise ValueError('DUPLICATE_TRAINING_IDENTITY')
    dates=sorted({day(r['entry_at']) for r in records});a=max(1,int(len(dates)*.6));b=max(a+1,int(len(dates)*.8))
    partitions={'train':dates[:a],'validation':dates[a:b],'diagnostic_holdout':dates[b:]}
    groups=collections.defaultdict(list)
    for r in records:groups[(r['strategy'],r.get('market','UNKNOWN'),str(r['provenance'].get('capital_basis','UNKNOWN')))].append(r)
    results=[]
    for (strategy,market,capital),rows in sorted(groups.items()):
        train=[r for r in rows if day(r['entry_at']) in partitions['train']]
        candidates=[]
        for name in contract['candidates']:
            chosen=[]
            for r in train:
                time=dt.datetime.fromisoformat(r['entry_at'].replace('Z','+00:00')).astimezone(IST).time()
                if name=='AVOID_FIRST_15_MINUTES' and time<dt.time(9,30):continue
                if name=='AVOID_LAST_30_MINUTES' and time>=dt.time(15):continue
                chosen.append(r)
            candidates.append({'name':name,'training_only':metrics(chosen)})
        enough_dates=len(dates)>=contract['min_independent_dates']
        enough_train=len(train)>=contract['min_train_trades_per_strategy_market']
        holdout=[r for r in rows if day(r['entry_at']) in partitions['diagnostic_holdout']]
        enough_holdout=len(holdout)>=contract['min_holdout_trades_per_strategy_market']
        results.append({'strategy':strategy,'market':market,'capital_basis':capital,'all_observed':metrics(rows),
            'training':metrics(train),'validation':metrics([r for r in rows if day(r['entry_at']) in partitions['validation']]),
            'diagnostic_holdout_baseline':metrics(holdout),'training_candidates':candidates,'selected_candidate':None,
            'status':'INSUFFICIENT_INDEPENDENT_DATES' if not enough_dates else 'INSUFFICIENT_SAMPLES' if not enough_train or not enough_holdout else 'RESEARCH_ONLY_REQUIRES_UNTOUCHED_FORWARD_DATA',
            'deployment_eligible':False})
    return {'research_class':'OBSERVED_PAPER_EXECUTION_DIAGNOSTICS_NOT_COUNTERFACTUAL_BACKTEST',
        'dataset_sha256':digest(records),'contract_sha256':digest(contract),'partitions':partitions,
        'independent_dates':len(dates),'matched_records':len(records),'quarantined_groups_excluded':len(recovery['quarantine']),
        'results':results,'qualified_strategies':0,'strategy_settings_changed':False,'risk_settings_changed':False,
        'warnings':['Recovered inferred identities remain unqualified','Previously viewed dates are not an untouched holdout',
                    'Capital regimes and markets are separate; totals are not a single tradable portfolio',
                    'Recorded charges are estimates, not reconciled broker contract notes',
                    'Filtering observed executions cannot measure missed opportunities or alternate fills']}

def main():
    p=argparse.ArgumentParser();p.add_argument('--recovery',type=Path,required=True);p.add_argument('--current',type=Path,required=True);p.add_argument('--contract',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    result=review(json.loads(a.recovery.read_text(encoding='utf-8')),json.loads(a.current.read_text(encoding='utf-8')),json.loads(a.contract.read_text(encoding='utf-8')))
    a.out.mkdir(parents=True,exist_ok=True);(a.out/'strategy-review.json').write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')
    lines=['# Historical paper strategy review','',f"Verified dataset: {result['matched_records']} matched records across {result['independent_dates']} independent dates.",'',
           '**No strategy qualifies for promotion. No runtime strategy/risk settings changed.**','',
           '| Strategy | Market | Capital regime | Trades | Recorded net | Double-charge stress | Status |','|---|---|---|---:|---:|---:|---|']
    for row in result['results']:
        m=row['all_observed'];lines.append(f"| {row['strategy']} | {row['market']} | {row['capital_basis']} | {m['trades']} | {m['recorded_net_pnl']} | {m['double_charge_stress_net']} | {row['status']} |")
    lines+=['','Chronological partitions: '+json.dumps(result['partitions']),'',*['- '+x for x in result['warnings']]]
    (a.out/'strategy-review.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print('STRATEGY_REVIEW_RECORDS',result['matched_records'],'DATES',result['independent_dates'],'QUALIFIED',result['qualified_strategies'])
if __name__=='__main__':main()
