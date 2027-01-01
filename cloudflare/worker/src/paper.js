import {recoveryQueries,recoveryRecords} from './recovery.js';
import {heartbeatState,annotateHeartbeat} from './heartbeat.js';
import {addMarks} from './marks.js';
/* D1 is the sole financial-data authority. Never fall back to KV or infer fills. */
export class PaperError extends Error {
  constructor(code,status=422){super(code);this.status=status;}
}
const fail=(code,status)=>{throw new PaperError(code,status);};
const finite=v=>typeof v==='number'&&Number.isFinite(v);
const money=v=>finite(v)?v:null;
const round=v=>Number.isFinite(v)?Math.round(v*100)/100:null;
const sum=values=>values.length?round(values.reduce((a,b)=>a+b,0)):null;
export const stable=v=>JSON.stringify(v,(_,x)=>x&&typeof x==='object'&&!Array.isArray(x)?Object.fromEntries(Object.keys(x).sort().map(k=>[k,x[k]])):x);
export async function digest(value){return [...new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(stable(value))))].map(v=>v.toString(16).padStart(2,'0')).join('');}
const text=(v,name,max=180)=>{if(typeof v!=='string'||!v.length||v!==v.trim()||v.length>max||/[\x00-\x1f\x7f]/.test(v))fail('INVALID_'+name);return v;};
const id=(v,name)=>{text(v,name,128);if(!/^[A-Za-z0-9][A-Za-z0-9._:@-]*$/.test(v))fail('INVALID_'+name);return v;};
export function timestamp(value){
  const m=typeof value==='string'&&value.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?(Z|[+-]\d{2}:\d{2})$/);
  if(!m)fail('AWARE_TIMESTAMP_REQUIRED');
  const [,y,mo,d,h,mi,se,fraction='',zone]=m;
  if(+y<2000||+mo<1||+mo>12||+d<1||+d>new Date(Date.UTC(+y,+mo,0)).getUTCDate()||+h>23||+mi>59||+se>59||zone!=='Z'&&(+zone.slice(1,3)>23||+zone.slice(4)>59))fail('INVALID_TIMESTAMP');
  const ms=Date.parse(value);if(!Number.isFinite(ms))fail('INVALID_TIMESTAMP');
  return {at:new Date(ms).toISOString().replace(/\.\d{3}Z$/,'.'+fraction.padEnd(9,'0')+'Z'),ms,date:new Date(ms+19800000).toISOString().slice(0,10)};
}
// No fence preserves legacy deployments. Partial/invalid reset configuration fails closed.
export function resetEpoch(env){
  if(env.PAPER_DATA_EPOCH==null&&env.PAPER_HISTORY_START==null)return {data_epoch:null,history_start:null};
  try{
    id(env.PAPER_DATA_EPOCH,'DATA_EPOCH');
    if(typeof env.PAPER_HISTORY_START!=='string'||!env.PAPER_HISTORY_START.endsWith('Z'))fail('UTC_REQUIRED');
    const time=timestamp(env.PAPER_HISTORY_START);
    return {data_epoch:env.PAPER_DATA_EPOCH,history_start:env.PAPER_HISTORY_START,start:time.at,day:time.date};
  }catch{fail('RESET_EPOCH_NOT_CONFIGURED',503);}
}
function afterReset(value,fence){
  if(!fence.start)return true;
  try{return timestamp(value).at>=fence.start;}catch{return false;}
}
const fields=new Set('event_id trade_id engine_instance_id session_id event_sequence action at ts paper_only strategy market underlying symbol side qty quantity entry_premium entry_price buy_price exit_premium exit_price sell_price sl tp old_sl new_sl gross_pnl fees options_charges net_pnl net_pnl_inr exit_type reason entry_time buy_time signal_id'.split(' '));
function alias(row,names){
  const values=names.filter(k=>row[k]!=null).map(k=>row[k]);
  if(values.some(v=>v!==values[0]))fail('ALIAS_CONFLICT');return values[0]??null;
}
function numeric(value,name,{positive=false,nonnegative=false}={}){
  if(value==null)return null;if(!finite(value)||positive&&value<=0||nonnegative&&value<0)fail('INVALID_'+name);return value;
}
export function validateEvent(input){
  if(!input||typeof input!=='object'||Array.isArray(input))fail('EVENT_OBJECT_REQUIRED');
  // schema_version is accepted on individual events for single-event callers.
  for(const key of Object.keys(input))if(!fields.has(key)&&key!=='schema_version')fail('UNKNOWN_EVENT_FIELD');
  if(input.schema_version!=null&&input.schema_version!==1)fail('SCHEMA_VERSION_REQUIRED');
  if(input.paper_only!==true)fail('PAPER_ONLY_REQUIRED');
  const at=alias(input,['at','ts']);const time=timestamp(at);
  const action=input.action;if(!['OPEN','SL_UPDATE','CLOSE'].includes(action))fail('INVALID_ACTION');
  if(!Number.isSafeInteger(input.event_sequence)||input.event_sequence<1)fail('INVALID_SEQUENCE');
  const qty=alias(input,['qty','quantity']);if(!Number.isSafeInteger(qty)||qty<=0)fail('INVALID_QUANTITY');
  if(![1,-1].includes(input.side))fail('INVALID_SIDE');
  const sid=typeof input.session_id==='number'&&Number.isSafeInteger(input.session_id)&&input.session_id>0?String(input.session_id):input.session_id;
  const fee=typeof input.fees==='object'&&input.fees!==null&&!Array.isArray(input.fees)?input.fees.total:input.fees;
  if(typeof input.fees==='object'&&input.fees!==null&&(Array.isArray(input.fees)||Object.keys(input.fees).some(k=>k!=='total')))fail('INVALID_FEES');
  if(fee!=null&&input.options_charges!=null&&fee!==input.options_charges)fail('ALIAS_CONFLICT');
  const row={event_id:id(input.event_id,'EVENT_ID'),trade_id:id(input.trade_id,'TRADE_ID'),engine_instance_id:id(input.engine_instance_id,'ENGINE_ID'),
    session_id:id(sid,'SESSION_ID'),event_sequence:input.event_sequence,action,at:time.at,at_ms:time.ms,date:time.date,
    paper_only:true,strategy:text(input.strategy,'STRATEGY'),market:text(alias(input,['market','underlying']),'MARKET'),symbol:text(input.symbol,'SYMBOL'),side:input.side,qty,
    entry_price:numeric(alias(input,['entry_premium','entry_price','buy_price']),'ENTRY_PRICE',{positive:true}),
    exit_price:numeric(alias(input,['exit_premium','exit_price','sell_price']),'EXIT_PRICE',{positive:true}),
    sl:numeric(input.sl,'STOP',{positive:true}),tp:numeric(input.tp,'TARGET',{positive:true}),old_sl:numeric(input.old_sl,'OLD_STOP',{positive:true}),new_sl:numeric(input.new_sl,'NEW_STOP',{positive:true}),
    gross_pnl:numeric(input.gross_pnl,'GROSS'),fees:numeric(fee??input.options_charges,'FEES',{nonnegative:true}),net_pnl:numeric(alias(input,['net_pnl','net_pnl_inr']),'NET'),
    exit_reason:alias(input,['exit_type','reason']),entry_time:alias(input,['entry_time','buy_time']),signal_id:input.signal_id??null};
  if(row.entry_time!=null)row.entry_time=timestamp(row.entry_time).at;
  if(row.exit_reason!=null)text(row.exit_reason,'EXIT_REASON');
  if(row.signal_id!=null)id(row.signal_id,'SIGNAL_ID');
  if(action==='OPEN'&&(row.entry_price===null||input.event_sequence!==1))fail('ENTRY_REQUIRED');
  if(action==='SL_UPDATE'&&row.new_sl===null)fail('NEW_STOP_REQUIRED');
  if(action==='CLOSE'&&row.exit_price===null)fail('EXIT_REQUIRED');
  if(action!=='CLOSE'&&[row.exit_price,row.gross_pnl,row.fees,row.net_pnl,row.exit_reason].some(v=>v!==null))fail('UNEXPECTED_CLOSE_VALUES');
  if(action!=='SL_UPDATE'&&(row.new_sl!==null||row.old_sl!==null))fail('UNEXPECTED_STOP_UPDATE');
  if(action!=='OPEN'&&(row.sl!==null||row.tp!==null))fail('UNEXPECTED_ENTRY_VALUES');
  if([row.gross_pnl,row.fees,row.net_pnl].every(v=>v!==null)&&Math.abs(row.gross_pnl-row.fees-row.net_pnl)>0.011)fail('COST_CONFLICT');
  return row;
}
export const INSERT_EVENT=`INSERT INTO paper_engine_events(event_id,trade_id,event_sequence,action,at,at_ms,trade_date,engine_instance_id,session_id,strategy,market,symbol,side,qty,entry_price,entry_time,exit_price,sl,tp,old_sl,new_sl,gross_pnl,fees,net_pnl,exit_reason,paper_only,fingerprint,payload) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)`;
export function eventBindings(row,fingerprint){return [row.event_id,row.trade_id,row.event_sequence,row.action,row.at,row.at_ms,row.date,row.engine_instance_id,row.session_id,row.strategy,row.market,row.symbol,row.side,row.qty,row.entry_price,row.entry_time,row.exit_price,row.sl,row.tp,row.old_sl,row.new_sl,row.gross_pnl,row.fees,row.net_pnl,row.exit_reason,1,fingerprint,stable(row)];}
export async function ingest(request,env){
  if(!env.CF_ENGINE_INGEST_TOKEN)fail('INGEST_NOT_CONFIGURED',503);
  if(request.headers.get('Authorization')!==`Bearer ${env.CF_ENGINE_INGEST_TOKEN}`)fail('UNAUTHORIZED',401);
  if(!env.PAPER_DB)fail('D1_UNAVAILABLE',503);
  const raw=await request.text();if(new TextEncoder().encode(raw).length>262144)fail('BODY_TOO_LARGE',413);
  let body;try{body=JSON.parse(raw);}catch{fail('INVALID_JSON');}
  if(!body||body.schema_version!==1||Object.keys(body).some(k=>!['schema_version','events','data_epoch'].includes(k))||!Array.isArray(body.events)||body.events.length<1||body.events.length>100)fail('INVALID_ENVELOPE');
  const fence=resetEpoch(env);
  if(body.data_epoch!=null&&fence.data_epoch!=null&&body.data_epoch!==fence.data_epoch)fail('DATA_EPOCH_MISMATCH');
  const rows=body.events.map(validateEvent);
  if(rows.some(r=>!afterReset(r.at,fence)||r.entry_time!=null&&!afterReset(r.entry_time,fence)))fail('EVENT_BEFORE_HISTORY_START');const unique=new Set(rows.map(r=>r.event_id));if(unique.size!==rows.length)fail('DUPLICATE_BATCH_EVENT');
  const statements=[];for(const row of rows)statements.push(env.PAPER_DB.prepare(INSERT_EVENT).bind(...eventBindings(row,await digest(row))));
  try{const results=await env.PAPER_DB.batch(statements);if(results.some(r=>r.success===false))fail('D1_WRITE_FAILED',503);}
  catch(error){if(error instanceof PaperError)throw error;const known=String(error?.message||'').match(/EVENT_REPLAY_CONFLICT|IMPORTED_IDENTITY_COLLISION|OPEN_REQUIRED|ENTRY_REQUIRED|SEQUENCE_CONFLICT|IDENTITY_CONFLICT|STOP_CONFLICT|EXIT_REQUIRED|COST_CONFLICT|GROSS_CONFLICT|UNIQUE constraint/);fail(known?'EXECUTION_CONFLICT':'D1_WRITE_FAILED',known?409:503);}
  return {ok:true,persisted:true,acknowledged_event_ids:rows.map(r=>r.event_id),source:'CLOUDFLARE_D1',paper_only:true};
}
const clean=v=>{if(typeof v==='number')return money(v);if(Array.isArray(v))return v.map(clean);if(v&&typeof v==='object')return Object.fromEntries(Object.entries(v).map(([k,x])=>[k,clean(x)]));return v;};
function safeParse(raw){try{return JSON.parse(raw);}catch{fail('D1_RECORD_INVALID',503);}}
function baseRecord(row,imported,events){
  const tradeId=imported?row.order_id:row.trade_id;
  const timeline=events.filter(e=>(imported?e.order_id:e.trade_id)===tradeId).map(e=>({action:imported?(e.event_type==='TRAIL_UPDATE'?'SL_UPDATE':e.event_type):e.action,at:imported?e.event_time:e.at,source_record_id:e.event_id,...(!imported&&e.action==='SL_UPDATE'?{old_sl:money(e.old_sl),new_sl:money(e.new_sl)}:{})}));
  const status=row.status==='CLOSED'?'CLOSED':row.status==='OPEN'?'OPEN':'RECOVERY_REQUIRED';
  const gross=money(row.gross_pnl),fees=money(row.fees),net=money(row.net_pnl);
  const costs=gross!==null&&fees!==null&&fees>=0&&net!==null&&Math.abs(gross-fees-net)<=0.011;
  const reasons=imported?['IMPORTED_INFERRED_IDENTITY']:[];
  if(status==='CLOSED'&&!costs)reasons.push('COST_COMPONENTS_UNCONFIRMED');
  if(status==='RECOVERY_REQUIRED')reasons.push('QUARANTINED_EXECUTION');
  if(imported&&row.has_trailing&&!timeline.some(e=>e.action==='SL_UPDATE'))reasons.push('TRAIL_EXIT_WITHOUT_STOP_EVENT_HISTORY');
  return {trade_id:tradeId,session_id:row.session_id,engine_instance_id:imported?null:row.engine_instance_id,strategy:row.strategy,market:row.market,symbol:row.symbol,
    status,identity_status:imported?row.identity_status:'IDENTIFIED',identity_source:imported?'D1_IMPORTED_INFERENCE':'AUTHENTICATED_ENGINE_EVENT',
    entry_price:money(imported?row.entry_premium:row.entry_price),exit_price:money(imported?row.exit_premium:row.exit_price),quantity:imported?row.quantity:row.qty,
    entry_at:imported?row.opened_at:row.entry_at,exit_at:imported?row.closed_at:row.exit_at,exit_reason:imported?row.exit_type:row.exit_reason,
    current_stop_loss:imported?null:money(row.current_sl),target:imported?null:money(row.target),gross_pnl:gross,charges:fees,net_pnl:net,
    recorded_close:status==='CLOSED',realized_pnl_eligible:!imported&&status==='CLOSED'&&costs,
    source_record_ids:timeline.map(e=>e.source_record_id),event_timeline:timeline,stop_updates:timeline.filter(e=>e.action==='SL_UPDATE'),reconciliation_reasons:reasons,
    provenance:{source:'CLOUDFLARE_D1',table:imported?'canonical_trades':'paper_engine_trades',inferred:imported,paper_only:true}};
}
const queries=[
 'SELECT * FROM canonical_trades ORDER BY trade_date,opened_at,order_id',
 'SELECT * FROM trade_events ORDER BY event_time,event_id',
 'SELECT * FROM paper_engine_trades ORDER BY trade_date,entry_at,trade_id',
 'SELECT * FROM paper_engine_events ORDER BY trade_id,event_sequence',
 'SELECT * FROM daily_snapshots ORDER BY session_date,created_at,id',
 'SELECT * FROM intraday_snapshots ORDER BY session_date,generated_at',
 'SELECT COUNT(*) AS count FROM trade_quarantine',
 'SELECT import_id,status,canonical_rows,event_rows,quarantined_rows FROM trade_import_runs ORDER BY created_at,import_id',
 ...recoveryQueries
];
function canonicalDay(date,records,revision,coverage){
  const closed=records.filter(r=>r.recorded_close),known=closed.map(r=>r.net_pnl).filter(v=>v!==null),eligible=closed.filter(r=>r.realized_pnl_eligible);
  const reasons=[...new Set(records.flatMap(r=>r.reconciliation_reasons))];
  if(coverage.quarantine_count&&records.some(r=>r.provenance.inferred))reasons.push('IMPORTED_QUARANTINE_PRESENT');
  const complete=closed.length===eligible.length&&known.length===closed.length;
  const net=complete?(closed.length?sum(known):0):null,recorded=known.length?sum(known):closed.length?null:0;
  const day={net_pnl:net,recorded_net_pnl:recorded,trades:closed.length,gross_pnl:complete?(closed.length?sum(closed.map(r=>r.gross_pnl)):0):null,
    options_charges:complete?(closed.length?sum(closed.map(r=>r.charges)):0):null,win_rate:complete&&known.length?`${Math.round(100*known.filter(v=>v>0).length/known.length)}%`:'—'};
  const sessions=[...new Set(records.map(r=>r.session_id).filter(v=>v!=null))];
  const byStrategy=new Map();for(const r of closed){const key=r.strategy||'Unknown';if(!byStrategy.has(key))byStrategy.set(key,[]);byStrategy.get(key).push(r);}
  const history=closed.map(r=>[r.exit_at,r.strategy,r.symbol,r.entry_price,r.exit_price,r.exit_reason,r.net_pnl,r.entry_at,r.quantity,r.status,r.trade_id,r.session_id,r.engine_instance_id,r.stop_updates,r.event_timeline]);
  const unresolved=records.filter(r=>r.status!=='CLOSED').map(r=>({...r,entry:r.entry_price,qty:r.quantity,time:r.entry_at,sl:r.current_stop_loss,tp:r.target}));
  return {date,session_date:date,generated_at:new Date().toISOString(),source:'CLOUDFLARE_D1',paper_only:true,report_schema_version:2,report_revision:revision,
    report_scope:{kind:'DAY',date,session_ids:sessions},trade_records:records,day,report_day:day,net_pnl:net,recorded_net_pnl:recorded,trades:closed.length,
    status:reasons.length?'RECOVERY_REQUIRED':unresolved.length?'RUNNING':'COMPLETE',report_status:reasons.length?'RECOVERY_REQUIRED':unresolved.length?'RUNNING':'COMPLETE',
    reconciliation:{status:reasons.length?'REQUIRED':'RECORDED',reasons:[...new Set(reasons)],known_pnl_records:known.length,unknown_pnl_records:closed.length-known.length},
    summary_basis:'D1_RECORDED_PAPER_EXECUTIONS_NOT_INDEPENDENTLY_RECONCILED',history,trades_detail:history,open_positions:unresolved,unresolved_positions:unresolved,
    wins:complete?known.filter(v=>v>0).length:null,losses:complete?known.filter(v=>v<0).length:null,win_rate:day.win_rate,
    gross_profit:complete?sum(known.filter(v=>v>0))??0:null,gross_loss:complete?-(sum(known.filter(v=>v<0))??0):null,
    strategies:[...byStrategy].map(([name,rs])=>({name,trades:rs.length,pnl:rs.every(r=>r.realized_pnl_eligible)?sum(rs.map(r=>r.net_pnl)):null,win:'—'})),
    signals:[],engine_activity_verified:false,last_event_at:records.flatMap(r=>r.event_timeline).map(e=>e.at).filter(v=>Number.isFinite(Date.parse(v))).sort((a,b)=>Date.parse(a)-Date.parse(b)).at(-1)||null,
    provenance:{source:'CLOUDFLARE_D1',paper_only:true,engine_activity_verified:false,live_event_records:records.filter(r=>!r.provenance.inferred).length,imported_inferred_records:records.filter(r=>r.provenance.inferred).length,...coverage}};
}
function historicalDay(row,kind,count){
  const report=safeParse(row.report),day=report.day||report;
  const allowed=['trades','net_pnl','wins','losses','win_rate','gross_profit','gross_loss','strategies','trades_detail','unresolved_positions','opened_trades'];
  const output={};for(const key of allowed)if(Object.hasOwn(day,key))output[key]=clean(day[key]);
  if(Object.hasOwn(report,'trades_detail'))output.trades_detail=clean(report.trades_detail);
  return {...output,date:row.session_date,session_date:row.session_date,generated_at:new Date().toISOString(),engine_activity_verified:false,last_event_at:null,source:'CLOUDFLARE_D1',paper_only:true,status:'RECOVERY_REQUIRED',report_status:'RECOVERY_REQUIRED',
    reconciliation:{status:'REQUIRED',reasons:['HISTORICAL_SNAPSHOT_COVERAGE_PENDING','LEGACY_EXECUTION_IDENTITY_UNCONFIRMED']},
    provenance:{source:'CLOUDFLARE_D1',table:kind,paper_only:true,identity_inferred:false,execution_identity_verified:false,history_coverage:'PENDING',snapshot_count:count}};
}
export async function readDays(env){
  if(!env.PAPER_DB)fail('D1_UNAVAILABLE',503);
  const fence=resetEpoch(env);
  let results;try{results=await env.PAPER_DB.batch(queries.map(sql=>env.PAPER_DB.prepare(sql)));}catch{fail('D1_READ_FAILED',503);}
  if(results.length!==queries.length||results.some(r=>r.success===false||!Array.isArray(r.results)))fail('D1_READ_FAILED',503);
  let [imports,importEvents,live,liveEvents,daily,intraday,quarantine,runs]=results.map(r=>r.results);
  if(fence.start){
    const visible=(row,entry,exit)=>row.trade_date>=fence.day&&afterReset(row[entry],fence)&&(row[exit]==null||afterReset(row[exit],fence));
    imports=imports.filter(r=>visible(r,'opened_at','closed_at'));
    live=live.filter(r=>visible(r,'entry_at','exit_at'));
    importEvents=importEvents.filter(r=>afterReset(r.event_time,fence));
    liveEvents=liveEvents.filter(r=>afterReset(r.at,fence)&&(!r.entry_time||afterReset(r.entry_time,fence)));
    // Aggregate snapshots cannot prove that their embedded executions belong to this epoch.
    daily=[];intraday=[];quarantine=[];runs=[];
  }
  const coverage={history_coverage:'PENDING',quarantine_count:quarantine[0]?.count??0,import_runs:runs,daily_snapshot_count:daily.length,intraday_snapshot_count:intraday.length};
  const days=new Map(),snapshotCounts=new Map();
  for(const row of [...daily,...intraday])snapshotCounts.set(row.session_date,(snapshotCounts.get(row.session_date)||0)+1);
  // Latest persisted observation by timestamp, never by trade count. Daily archives
  // take precedence over intraday observations for the same historical day.
  for(const row of intraday)days.set(row.session_date,historicalDay(row,'intraday_snapshots',snapshotCounts.get(row.session_date)));
  for(const row of daily)days.set(row.session_date,historicalDay(row,'daily_snapshots',snapshotCounts.get(row.session_date)));
  const recovered=recoveryRecords(...results.slice(8).map(r=>r.results),{timestamp,fail});
  const recoveredDates=new Set(recovered.map(r=>r.date));
  const grouped=new Map(),ids=new Set();
  for(const row of imports){if(ids.has(row.order_id))fail('D1_IDENTITY_CONFLICT',503);ids.add(row.order_id);if(!grouped.has(row.trade_date))grouped.set(row.trade_date,[]);grouped.get(row.trade_date).push(baseRecord(row,true,importEvents));}
  for(const row of live){if(ids.has(row.trade_id))fail('D1_IDENTITY_CONFLICT',503);ids.add(row.trade_id);if(!grouped.has(row.trade_date))grouped.set(row.trade_date,[]);grouped.get(row.trade_date).push(baseRecord(row,false,liveEvents));}
  for(const {date,record} of recovered){if(ids.has(record.trade_id)||results[2].results.some(r=>r.trade_id===record.trade_id||record.source_trade_id!=null&&r.trade_id===record.source_trade_id||r.strategy===record.strategy&&r.market===record.market&&r.symbol===record.symbol&&r.qty===record.quantity&&r.entry_price===record.entry_price&&timestamp(r.entry_at).at===timestamp(record.entry_at).at)||results[0].results.some(r=>r.order_id===record.trade_id))fail('D1_IDENTITY_CONFLICT',503);ids.add(record.trade_id);if(!grouped.has(date))grouped.set(date,[]);grouped.get(date).push(record);}
  const revision=importEvents.length+liveEvents.length+recovered.reduce((n,r)=>n+r.record.event_timeline.length,0);
  for(const [date,records] of grouped)days.set(date,canonicalDay(date,records,revision,{...coverage,superseded_snapshot_count:snapshotCounts.get(date)||0}));
  return [...days.values()].filter(d=>!fence.day||d.date>=fence.day||recoveredDates.has(d.date)).map(d=>({...d,data_epoch:fence.data_epoch,history_start:fence.history_start})).sort((a,b)=>a.date.localeCompare(b.date));
}
export async function feed(name,url,env){
  const days=await readDays(env),generated_at=new Date().toISOString();
  const {data_epoch,history_start}=resetEpoch(env);
  if(name==='daily_history.json'||name==='archived_history.json')return {data_epoch,history_start,schema_version:2,generated_at,engine_activity_verified:false,source:'CLOUDFLARE_D1',paper_only:true,history_coverage:'PENDING',days};
  if(name==='first_goal_report.json')return {data_epoch,history_start,generated_at,engine_activity_verified:false,source:'CLOUDFLARE_D1',paper_only:true,history_coverage:'PENDING',sessions:days};
  if(name!=='data.json')fail('D1_FEED_UNSUPPORTED',410);
  const date=url.searchParams.get('date');if(date&&!/^\d{4}-\d{2}-\d{2}$/.test(date))fail('INVALID_DATE');
  if(date&&history_start&&date<timestamp(history_start).date&&!days.some(d=>d.date===date))fail('NO_RECORDED_SESSION',404);
  const today=timestamp(generated_at).date;
  const state=(!date||date===today)?await heartbeatState(env):null;
  const hasTodayHeartbeat=state?.heartbeat_at!=null;
  const chosen=date?days.find(d=>d.date===date):hasTodayHeartbeat?days.find(d=>d.date===today):days.at(-1);if(!chosen){
    if(!history_start&&!hasTodayHeartbeat)fail('NO_RECORDED_SESSION',404);
    const today=timestamp(generated_at).date;
    const empty=canonicalDay(date||today,[],0,{history_coverage:'EMPTY_SINCE_RESET',quarantine_count:0,import_runs:[],daily_snapshot_count:0,intraday_snapshot_count:0});
    const report={...empty,data_epoch,history_start,status:'NO_SESSION',report_status:'NO_SESSION',summary_basis:'NO_RECORDED_SESSION_SINCE_RESET'};
    return state?annotateHeartbeat(report,state):report;
  }
  return state&&chosen.date===today?annotateHeartbeat(await addMarks(chosen,env),state):chosen;
}
