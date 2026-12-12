"""Offline, evidence-first journal recovery. Never writes the native engine ledger.

SL updates are child events. A TRAIL close remains a close. Ambiguity is retained
in quarantine, not repaired by inventing executions or selecting profitable rows.
"""
from __future__ import annotations
import argparse, collections, datetime as dt, hashlib, json, math, sqlite3
from pathlib import Path

IST=dt.timezone(dt.timedelta(hours=5,minutes=30))
def stable(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False)
def digest(v):return hashlib.sha256(stable(v).encode()).hexdigest()
def finite(v):return type(v) in (int,float) and math.isfinite(v)
def stamp(v):
    if not isinstance(v,str):raise ValueError('MISSING_TIMESTAMP')
    x=dt.datetime.fromisoformat(v.replace('Z','+00:00'))
    if x.tzinfo is None:raise ValueError('NAIVE_TIMESTAMP')
    return x.astimezone(dt.timezone.utc).isoformat(timespec='microseconds').replace('+00:00','Z')
def day(v):return dt.datetime.fromisoformat(v.replace('Z','+00:00')).astimezone(IST).date().isoformat()
def pick(r,*keys):return next((r[k] for k in keys if r.get(k) is not None),None)
def money(r,*keys):
    v=pick(r,*keys)
    if isinstance(v,dict):v=v.get('total')
    return v if finite(v) else None

def parse_sources(files):
    events=[];issues=[];sources=[]
    for label,path in files:
        raw=Path(path).read_bytes();sha=hashlib.sha256(raw).hexdigest()
        sources.append({'path':label,'sha256':sha,'bytes':len(raw)})
        context={};signal={};session='file:'+sha[:20]
        for line_no,line in enumerate(raw.decode('utf-8-sig').splitlines(),1):
            if not line.strip():continue
            try:r=json.loads(line)
            except ValueError:
                issues.append({'source':label,'line':line_no,'reason':'MALFORMED_JSON'});continue
            if not isinstance(r,dict):continue
            if r.get('event')=='SESSION_START':
                context=r;session=str(r.get('session') or pick(r,'timestamp','time') or 'file:'+sha[:20]);signal={}
            if r.get('event')=='INDEX_SIGNAL':signal=r
            action=pick(r,'action','type')
            if r.get('event')=='PAPER_BUY_FILLED':action='OPEN'
            if r.get('event')=='PAPER_TRADE_CLOSED':action='CLOSE'
            if action not in ('OPEN','SL_UPDATE','CLOSE'):continue
            try:at=stamp(pick(r,'ts','timestamp','time'))
            except ValueError as exc:
                issues.append({'source':label,'line':line_no,'reason':str(exc)});continue
            strategy=pick(r,'strategy') or signal.get('strategy') or context.get('strategy')
            market=pick(r,'underlying','market') or context.get('market')
            if market=='BOTH':market=None
            original=r.get('trade_id')
            event={'action':action,'at':at,'original_id':str(original) if original else None,
                'strategy':strategy,'market':market,'symbol':r.get('symbol'),
                'quantity':pick(r,'qty','quantity'),'entry':money(r,'entry_premium','entry_price','buy_price','price'),
                'exit':money(r,'exit_premium','exit_price','sell_price'),
                'gross':money(r,'gross_pnl'),'charges':money(r,'fees','options_charges','fees_inr'),
                'net':money(r,'net_pnl','net_pnl_inr'),'exit_reason':pick(r,'exit_reason','exit_type','reason'),
                'old_sl':money(r,'old_sl'),'new_sl':money(r,'new_sl'),
                'sl':money(r,'sl','stop'),'tp':money(r,'tp','target'),
                'session':session,'capital_basis':context.get('capital','UNKNOWN'),
                'source_mode':r.get('mode') or context.get('mode','UNKNOWN'),
                'source':label,'source_hash':sha,'line':line_no,'raw':r}
            events.append(event)
    return events,sources,issues

def economic_key(r):return tuple(stamp(r[k]) if k in ('entry_at','exit_at') and r.get(k) else r.get(k) for k in ('market','strategy','symbol','quantity','entry_price','entry_at','exit_at','exit_price'))
def event_key(e):return digest({k:round(v,8) if finite(v) else v for k,v in e.items() if k not in ('source','source_hash','line','raw','session','capital_basis','source_mode')})

def recover(files,current_records=()):
    events,sources,issues=parse_sources(files)
    groups=collections.defaultdict(list);implicit={};duplicates=0
    for e in events:
        if e['original_id']:
            groups['id:'+day(e['at'])+':'+e['original_id']].append(e);continue
        key=(e['source_hash'],e['session'],e['strategy'],e['market'],e['symbol'])
        active=implicit.setdefault(key,[])
        if e['action']=='OPEN':
            gid='seq:'+digest([*key,e['at'],e['entry'],e['quantity']])[:24]
            active.append(gid);groups[gid].append(e)
        elif len(active)==1:
            groups[active[0]].append(e)
            if e['action']=='CLOSE':active.pop()
        else:
            issues.append({'source':e['source'],'line':e['line'],'reason':'AMBIGUOUS_OR_MISSING_OPEN','action':e['action']})
    candidates=[];quarantine=[]
    for gid,rows in groups.items():
        unique={}
        for e in rows:
            k=event_key(e)
            if k in unique:duplicates+=1
            else:unique[k]=e
        ordered=sorted(unique.values(),key=lambda e:(e['at'],{'OPEN':0,'SL_UPDATE':1,'CLOSE':2}[e['action']]))
        opens=[e for e in ordered if e['action']=='OPEN'];closes=[e for e in ordered if e['action']=='CLOSE']
        reasons=[]
        if len(opens)!=1 or len(closes)!=1:reasons.append('MISSING_OR_CONFLICTING_ENDPOINTS')
        if reasons:
            quarantine.append({'group':gid,'reasons':reasons,'events':ordered});continue
        a,b=opens[0],closes[0]
        qty=a['quantity'];entry=a['entry'];exit=b['exit']
        if not (type(qty) is int and qty>0 and finite(entry) and entry>0 and finite(exit) and exit>0):reasons.append('INVALID_CONTRACT_AMOUNTS')
        if a['at']>b['at'] or day(a['at'])!=day(b['at']):reasons.append('INVALID_CHRONOLOGY')
        if any(token in str(a['source_mode']).upper() for token in ('SYNTHETIC','DEMO','PROXY','INDEX_ONLY')):reasons.append('NON_EXECUTION_RESEARCH_SOURCE')
        for key in ('strategy','symbol'):
            if not isinstance(a[key],str) or not a[key] or b[key]!=a[key]:reasons.append('IDENTITY_CONFLICT_'+key)
        if a['market'] not in ('NIFTY','SENSEX') or b['market']!=a['market']:reasons.append('MARKET_CONFLICT')
        if b['quantity'] is not None and b['quantity']!=qty:reasons.append('QUANTITY_CONFLICT')
        if b['entry'] is not None and b['entry']!=entry:reasons.append('ENTRY_PRICE_CONFLICT')
        if any(not a['at']<=e['at']<=b['at'] for e in ordered):reasons.append('OUT_OF_LIFECYCLE_EVENT')
        gross,fees,net=b['gross'],b['charges'],b['net']
        if not all(finite(x) for x in (gross,fees,net)) or fees is not None and fees<0:reasons.append('MISSING_ACCOUNTING')
        elif not reasons and (abs((exit-entry)*qty-gross)>.02 or abs(gross-fees-net)>.02):reasons.append('ACCOUNTING_CONFLICT')
        stop=a['sl']
        for e in ordered:
            if e['action']=='SL_UPDATE':
                if not finite(e['new_sl']) or e['new_sl']<=0 or stop is not None and (e['new_sl']<stop or e['old_sl'] is not None and abs(e['old_sl']-stop)>.02):reasons.append('STOP_SEQUENCE_CONFLICT')
                stop=e['new_sl']
        record={'trade_id':'recovered:'+digest([gid,a['at'],a['symbol']])[:32],
            'source_trade_id':a['original_id'],'session_id':'archive:'+day(a['at'])+':'+digest(a['session'])[:16],
            'engine_instance_id':None,'strategy':a['strategy'],'market':a['market'],'symbol':a['symbol'],
            'status':'CLOSED','identity_status':'SOURCE_ID_PRESENT' if a['original_id'] else 'INFERRED_SESSION_SEQUENCE',
            'entry_price':entry,'exit_price':exit,'quantity':qty,'entry_at':a['at'],'exit_at':b['at'],
            'exit_reason':b['exit_reason'],'current_stop_loss':stop,'target':a['tp'],
            'gross_pnl':gross,'charges':fees,'net_pnl':net,'recorded_close':True,'realized_pnl_eligible':False,
            'reconciliation_reasons':['HISTORICAL_PAPER_RECOVERY_NOT_INDEPENDENTLY_RECONCILED'],
            'provenance':{'source':'CLOUDFLARE_D1','table':'paper_recovery_trades','paper_only':True,'inferred':True,
                'capital_basis':a['capital_basis'],'mode':a['source_mode'],'source_files':sorted(set(e['source'] for e in ordered))}}
        if str(a['capital_basis']).startswith('UNCAPPED'):record['reconciliation_reasons'].append('UNCAPPED_PAPER_RESEARCH')
        if b['exit_reason']=='TRAIL' and not any(e['action']=='SL_UPDATE' for e in ordered):record['reconciliation_reasons'].append('TRAIL_EXIT_WITHOUT_STOP_EVENT_HISTORY')
        if reasons:quarantine.append({'group':gid,'reasons':sorted(set(reasons)),'record':record,'events':ordered})
        else:candidates.append({'record':record,'events':ordered})
    # Exact copies are one observation; overlapping different executions are not
    # silently merged or arbitrarily selected as the winning "true" run.
    by_fingerprint={}
    for candidate in candidates:
        key=economic_key(candidate['record'])
        if key in by_fingerprint:
            old=by_fingerprint[key]
            if any(old['record'][k]!=candidate['record'][k] for k in ('gross_pnl','charges','net_pnl','exit_reason')):
                old.setdefault('conflicts',[]).append(candidate)
            else:duplicates+=1
        else:by_fingerprint[key]=candidate
    candidates=list(by_fingerprint.values());blocked=set()
    for i,left in enumerate(candidates):
        if left.get('conflicts'):blocked.add(i)
        a=left['record']
        for j in range(i):
            b=candidates[j]['record']
            if (a['market'],a['strategy'])==(b['market'],b['strategy']) and a['entry_at']<b['exit_at'] and b['entry_at']<a['exit_at']:
                blocked.update((i,j))
    native_keys={economic_key(r) for r in current_records};native_ids={r['trade_id'] for r in current_records}
    admitted=[];existing=0
    for i,candidate in enumerate(candidates):
        r=candidate['record']
        if r['source_trade_id'] in native_ids or economic_key(r) in native_keys:existing+=1;continue
        if i in blocked:
            quarantine.append({**candidate,'reasons':['OVERLAPPING_OR_CONFLICTING_RUN_PROVENANCE']});continue
        admitted.append(candidate)
    return {'schema_version':1,'sources':sorted(sources,key=lambda r:r['path']),'trades':admitted,
        'quarantine':quarantine,'issues':issues,'duplicate_observations_merged':duplicates,'already_native':existing}

def sql_quote(v):
    if v is None:return 'NULL'
    if type(v) is int:return str(v)
    return "'"+str(v).replace("'","''")+"'"
def exact_insert(table,columns,values,identity):
    conditions=' AND '.join(c+' IS '+sql_quote(v) for c,v in zip(columns,values) if c in identity)
    return 'INSERT INTO '+table+'('+','.join(columns)+') SELECT '+','.join(map(sql_quote,values))+' WHERE NOT EXISTS(SELECT 1 FROM '+table+' WHERE '+conditions+');'
def package(recovery,date):
    trades=[t for t in recovery['trades'] if day(t['record']['entry_at'])==date]
    if not trades:return None
    manifest={'date':date,'sources':recovery['sources'],'trades':trades}
    sha=digest(manifest);run='CHG-20261212-0193:'+date+':'+sha[:16]
    events=[]
    for trade in trades:
        for sequence,e in enumerate(trade['events'],1):
            events.append({'event_id':'recovery-event:'+digest([trade['record']['trade_id'],event_key(e)])[:32],
                'trade_id':trade['record']['trade_id'],'event_sequence':sequence,'action':e['action'],'at':e['at'],
                'source_hash':e['source_hash'],'payload_json':stable({'raw':e['raw'],'source':e['source'],'line':e['line'],'old_sl':e['old_sl'],'new_sl':e['new_sl']})})
    header=[run,sha,'STAGED',stable([date]),len(trades),len(events)]
    columns=['run_id','manifest_sha256','status','source_dates_json','trade_count','event_count']
    sql=[exact_insert('paper_recovery_runs',columns,header,set(columns)-{'status'})]
    for t in trades:
        r=t['record'];values=[r['trade_id'],run,date,stable(r)]
        columns=['trade_id','run_id','trade_date','record_json'];sql.append(exact_insert('paper_recovery_trades',columns,values,set(columns)))
    for e in events:
        values=[e['event_id'],run,e['trade_id'],e['event_sequence'],e['action'],e['at'],e['source_hash'],e['payload_json']]
        columns=['event_id','run_id','trade_id','event_sequence','action','at','source_hash','payload_json'];sql.append(exact_insert('paper_recovery_events',columns,values,set(columns)))
    sql.append("UPDATE paper_recovery_runs SET status='ACTIVE' WHERE run_id="+sql_quote(run)+" AND status='STAGED';")
    rollback="UPDATE paper_recovery_runs SET status='REVERSED' WHERE run_id="+sql_quote(run)+" AND status='ACTIVE';\n"
    return {'run_id':run,'manifest_sha256':sha,'date':date,'trades':len(trades),'events':len(events),'sql':'\n'.join(sql)+'\n','rollback':rollback}

def main():
    p=argparse.ArgumentParser();p.add_argument('--manifest',type=Path,required=True);p.add_argument('--current',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    files=[(r['label'],r['path']) for r in json.loads(a.manifest.read_text(encoding='utf-8'))]
    prior=json.loads(a.current.read_text(encoding='utf-8'))
    current=prior.get('trade_records',[])+[r for d in prior.get('days',[]) for r in d.get('trade_records',[])]
    result=recover(files,current);a.out.mkdir(parents=True,exist_ok=True)
    (a.out/'recovery.json').write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')
    packages=[]
    for date in sorted({day(t['record']['entry_at']) for t in result['trades']}):
        batch=package(result,date);packages.append({k:v for k,v in batch.items() if k not in ('sql','rollback')})
        (a.out/(date+'.sql')).write_text(batch['sql'],encoding='utf-8');(a.out/(date+'-rollback.sql')).write_text(batch['rollback'],encoding='utf-8')
    (a.out/'batches.json').write_text(json.dumps(packages,indent=2),encoding='utf-8')
    print('RECOVERY_BATCHES',json.dumps(packages));print('QUARANTINE',len(result['quarantine']),'ISSUES',len(result['issues']),'DUPLICATES_MERGED',result['duplicate_observations_merged'])
if __name__=='__main__':main()
