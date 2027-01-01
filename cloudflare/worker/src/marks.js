// Live price of open PAPER trades. Separate from heartbeat and events, so a fault here cannot affect either.
import {PaperError,timestamp} from './paper.js';
const fail=(code,status=422)=>{throw new PaperError(code,status);};
const STALE_MS=60000;
const identity=v=>typeof v==='string'&&/^[A-Za-z0-9][A-Za-z0-9._:@-]{0,127}$/.test(v);
const same=(o,k)=>o&&typeof o==='object'&&!Array.isArray(o)&&Object.keys(o).length===k.length&&k.every(x=>Object.hasOwn(o,x));
export function validateMarks(body,now=Date.now()){
 if(!same(body,['schema_version','paper_only','observed_at','marks'])||body.schema_version!==1||body.paper_only!==true||!Array.isArray(body.marks)||!body.marks.length||body.marks.length>40)fail('INVALID_MARKS');
 const seen=timestamp(body.observed_at);if(now-seen.ms<0||now-seen.ms>90000)fail('MARKS_TIME_OUT_OF_RANGE');
 if(seen.date!==timestamp(new Date(now).toISOString()).date)fail('MARKS_DATE_MISMATCH');
 const ids=new Set();
 return body.marks.map(m=>{
  if(!same(m,['trade_id','quote_at','last_price','bid','unrealized_net'])||!identity(m.trade_id)||ids.has(m.trade_id))fail('INVALID_MARK');ids.add(m.trade_id);
  if(!['last_price','bid','unrealized_net'].every(k=>typeof m[k]==='number'&&Number.isFinite(m[k]))||m.bid<=0||m.last_price<0)fail('INVALID_MARK');
  const q=timestamp(m.quote_at);if(q.ms>seen.ms+2000)fail('FUTURE_QUOTE');
  return {...m,quote_at:q.at,observed_at:seen.at,session_date:seen.date};
 });
}
export const UPSERT_MARK=`INSERT INTO paper_engine_marks(trade_id,session_date,observed_at,quote_at,last_price,bid,unrealized_net,paper_only) VALUES(?,?,?,?,?,?,?,1)
ON CONFLICT(trade_id) DO UPDATE SET session_date=excluded.session_date,observed_at=excluded.observed_at,quote_at=excluded.quote_at,last_price=excluded.last_price,bid=excluded.bid,unrealized_net=excluded.unrealized_net
WHERE excluded.observed_at>paper_engine_marks.observed_at`;
export async function ingestMarks(request,env){
 if(!env.CF_ENGINE_INGEST_TOKEN)fail('INGEST_NOT_CONFIGURED',503);
 if(request.headers.get('Authorization')!==`Bearer ${env.CF_ENGINE_INGEST_TOKEN}`)fail('UNAUTHORIZED',401);
 if(!env.PAPER_DB)fail('D1_UNAVAILABLE',503);
 const raw=await request.text();if(new TextEncoder().encode(raw).length>16384)fail('BODY_TOO_LARGE',413);
 let body;try{body=JSON.parse(raw);}catch{fail('INVALID_JSON');}
 const rows=validateMarks(body);
 try{await env.PAPER_DB.batch(rows.map(r=>env.PAPER_DB.prepare(UPSERT_MARK).bind(r.trade_id,r.session_date,r.observed_at,r.quote_at,r.last_price,r.bid,r.unrealized_net)));}catch{fail('MARKS_WRITE_FAILED',503);}
 return {ok:true,persisted:true,paper_only:true,count:rows.length};
}
export async function addMarks(report,env,now=Date.now()){
 // Any problem leaves the report exactly as it was: prices are then simply not shown.
 if(!report?.open_positions?.length)return report;
 try{
  const r=await env.PAPER_DB.prepare('SELECT * FROM paper_engine_marks WHERE session_date=?').bind(report.date).all();
  const by=new Map((r.results||[]).map(m=>[m.trade_id,m]));
  const put=p=>{const m=by.get(p.trade_id);return m?{...p,ltp:m.last_price,bid:m.bid,unrealized_pnl:m.unrealized_net,quote_at:m.quote_at,price_stale:now-Date.parse(m.quote_at)>STALE_MS}:p;};
  const open=report.open_positions.map(put);return {...report,open_positions:open,unresolved_positions:open};
 }catch{return report;}
}
