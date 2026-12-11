
import {PaperError,timestamp,resetEpoch} from './paper.js';
const fail=(code,status=422)=>{throw new PaperError(code,status);};
const keys='schema_version engine_instance_id session_id session_date observed_at status phase last_candle_at data_healthy paper_only'.split(' ');
const identity=v=>typeof v==='string'&&/^[A-Za-z0-9][A-Za-z0-9._:@-]{0,127}$/.test(v);
const fresh=(value,now,limit)=>{try{const age=now-timestamp(value).ms;return age>=0&&age<=limit;}catch{return false;}};
export function validateHeartbeat(body,env,now=Date.now()){
 if(!body||typeof body!=='object'||Array.isArray(body)||Object.keys(body).some(k=>!keys.includes(k))||keys.some(k=>!Object.hasOwn(body,k)))fail('INVALID_HEARTBEAT');
 if(body.schema_version!==1)fail('SCHEMA_VERSION_REQUIRED');
 if(body.paper_only!==true)fail('PAPER_ONLY_REQUIRED');
 const session_id=Number.isSafeInteger(body.session_id)&&body.session_id>0?String(body.session_id):body.session_id;
 if(!identity(body.engine_instance_id)||!identity(session_id))fail('INVALID_HEARTBEAT_IDENTITY');
 const observed=timestamp(body.observed_at),today=timestamp(new Date(now).toISOString()).date,fence=resetEpoch(env);
 if(!fresh(body.observed_at,now,90000))fail('HEARTBEAT_TIME_OUT_OF_RANGE');
 if(body.session_date!==observed.date||body.session_date!==today)fail('HEARTBEAT_DATE_MISMATCH');
 if(fence.start&&observed.at<fence.start)fail('HEARTBEAT_BEFORE_HISTORY_START');
 if(!['RUNNING','COMPLETE','RECOVERY_REQUIRED'].includes(body.status)||!['WARMING_UP','SCANNING','STOPPED','DATA_UNAVAILABLE'].includes(body.phase)||typeof body.data_healthy!=='boolean')fail('INVALID_HEARTBEAT_STATE');
 if(body.status!=='RUNNING'&&body.phase!=='STOPPED'||body.status==='RUNNING'&&body.phase==='STOPPED')fail('HEARTBEAT_STATE_CONFLICT');
 const candles=body.last_candle_at;
 if(!candles||typeof candles!=='object'||Array.isArray(candles)||Object.keys(candles).length!==2||!Object.hasOwn(candles,'NIFTY')||!Object.hasOwn(candles,'SENSEX'))fail('INVALID_CANDLE_TIMES');
 const normalized={};
 for(const market of ['NIFTY','SENSEX']){
  if(candles[market]===null){normalized[market]=null;continue;}
  const time=timestamp(candles[market]);
  if(time.ms>now||time.ms>observed.ms)fail('FUTURE_CANDLE');
  if(fence.start&&time.at<fence.start)fail('CANDLE_BEFORE_HISTORY_START');
  normalized[market]=time.at;
 }
 return {...body,session_id,observed_at:observed.at,last_candle_at:normalized};
}
export const UPSERT_HEARTBEAT=`INSERT INTO paper_engine_heartbeats
(engine_instance_id,session_id,session_date,observed_at,received_at,status,phase,nifty_candle_at,sensex_candle_at,data_healthy,paper_only)
VALUES(?,?,?,?,?,?,?,?,?,?,1)
ON CONFLICT(engine_instance_id,session_id) DO UPDATE SET
session_date=excluded.session_date,observed_at=excluded.observed_at,received_at=excluded.received_at,status=excluded.status,phase=excluded.phase,
nifty_candle_at=excluded.nifty_candle_at,sensex_candle_at=excluded.sensex_candle_at,data_healthy=excluded.data_healthy
WHERE excluded.observed_at>paper_engine_heartbeats.observed_at AND excluded.session_date=paper_engine_heartbeats.session_date`;
export async function ingestHeartbeat(request,env){
 if(!env.CF_ENGINE_INGEST_TOKEN)fail('INGEST_NOT_CONFIGURED',503);
 if(request.headers.get('Authorization')!==`Bearer ${env.CF_ENGINE_INGEST_TOKEN}`)fail('UNAUTHORIZED',401);
 if(!env.PAPER_DB)fail('D1_UNAVAILABLE',503);
 const raw=await request.text();if(new TextEncoder().encode(raw).length>8192)fail('BODY_TOO_LARGE',413);
 let body;try{body=JSON.parse(raw);}catch{fail('INVALID_JSON');}
 const now=Date.now(),row=validateHeartbeat(body,env,now),received_at=new Date(now).toISOString();
 let results;try{results=await env.PAPER_DB.batch([env.PAPER_DB.prepare(UPSERT_HEARTBEAT).bind(row.engine_instance_id,row.session_id,row.session_date,row.observed_at,received_at,row.status,row.phase,row.last_candle_at.NIFTY,row.last_candle_at.SENSEX,row.data_healthy?1:0)]);}catch{fail('HEARTBEAT_WRITE_FAILED',503);}
 if(results.length!==1||results[0].success===false)fail('HEARTBEAT_WRITE_FAILED',503);
 if(results[0].meta?.changes!==1)fail('HEARTBEAT_REPLAY_OR_SESSION_CONFLICT',409);
 return {ok:true,persisted:true,paper_only:true,heartbeat_at:row.observed_at,heartbeat_received_at:received_at,engine_instance_id:row.engine_instance_id,session_id:row.session_id};
}
export async function heartbeatState(env,now=Date.now()){
 const empty={engine_activity_verified:false,engine_phase:null,heartbeat_at:null,heartbeat_received_at:null,heartbeat_status:null,heartbeat_read_status:'OK',heartbeat_conflict:false,heartbeat_fresh:false};
 const today=timestamp(new Date(now).toISOString()).date,fence=resetEpoch(env);
 let results;
 try{results=await env.PAPER_DB.batch([env.PAPER_DB.prepare('SELECT * FROM paper_engine_heartbeats WHERE session_date=? ORDER BY received_at DESC,observed_at DESC,engine_instance_id,session_id').bind(today)]);}
 catch{return {...empty,heartbeat_read_status:'UNAVAILABLE'};}
 if(results.length!==1||results[0].success===false||!Array.isArray(results[0].results))return {...empty,heartbeat_read_status:'UNAVAILABLE'};
 const rows=results[0].results.filter(r=>{
  try{return r.paper_only===1&&r.session_date===today&&timestamp(r.observed_at).date===today&&(!fence.start||timestamp(r.observed_at).at>=fence.start)&&timestamp(r.received_at).ms<=now&&timestamp(r.observed_at).ms<=now;}catch{return false;}
 }).sort((a,b)=>Date.parse(b.received_at)-Date.parse(a.received_at)||b.observed_at.localeCompare(a.observed_at));
 const row=rows[0];if(!row)return empty;
 const active=rows.filter(r=>r.status==='RUNNING'&&fresh(r.observed_at,now,90000)&&fresh(r.received_at,now,90000));
 const conflict=new Set(active.map(r=>JSON.stringify([r.engine_instance_id,r.session_id]))).size>1;
 const candles=[row.nifty_candle_at,row.sensex_candle_at];
 const heartbeat_fresh=fresh(row.observed_at,now,90000)&&fresh(row.received_at,now,90000);
 const verified=!conflict&&row.status==='RUNNING'&&['WARMING_UP','SCANNING'].includes(row.phase)&&row.data_healthy===1&&fresh(row.observed_at,now,90000)&&fresh(row.received_at,now,90000)&&candles.every(v=>fresh(v,now,600000)&&now-timestamp(v).ms>=300000&&timestamp(v).ms<=timestamp(row.observed_at).ms&&(!fence.start||timestamp(v).at>=fence.start));
 return {...empty,engine_activity_verified:verified,engine_phase:row.phase,heartbeat_at:row.observed_at,heartbeat_received_at:row.received_at,heartbeat_status:row.status,heartbeat_conflict:conflict,heartbeat_fresh,heartbeat_engine_instance_id:row.engine_instance_id,heartbeat_session_id:row.session_id,last_candle_at:{NIFTY:row.nifty_candle_at,SENSEX:row.sensex_candle_at},data_healthy:row.data_healthy===1};
}
export function annotateHeartbeat(report,state){
 const status=report.status==='RECOVERY_REQUIRED'?'RECOVERY_REQUIRED':state.heartbeat_status==='RECOVERY_REQUIRED'?'RECOVERY_REQUIRED':state.heartbeat_read_status==='UNAVAILABLE'?'STATUS_UNCONFIRMED':state.engine_activity_verified?'RUNNING':state.heartbeat_at?(!state.heartbeat_conflict&&state.heartbeat_status==='COMPLETE'?'COMPLETE':'STATUS_UNCONFIRMED'):report.status;
 return {...report,...state,status,report_status:status,provenance:{...report.provenance,engine_activity_verified:state.engine_activity_verified}};
}
