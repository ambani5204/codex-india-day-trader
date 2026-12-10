const {test}=require('node:test');
const assert=require('node:assert/strict');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
globalThis.crypto=require('node:crypto').webcrypto;
const moduleURL=pathToFileURL(path.resolve(__dirname,'../cloudflare/worker/src/paper.js')).href;
test('backend validates aware paper execution events and preserves unknown P&L',async()=>{
  const {validateEvent}=await import(moduleURL);
  const row=validateEvent({schema_version:1,event_id:'evt-1',trade_id:'trade-1',engine_instance_id:'engine-1',session_id:1,event_sequence:1,action:'OPEN',ts:'2026-12-10T10:00:00+05:30',paper_only:true,strategy:'S1',market:'NIFTY',symbol:'NFO:TEST',side:1,qty:65,entry_premium:100});
  assert.equal(row.net_pnl,null);
  assert.equal(row.date,'2026-12-10');
});

const event=(action='OPEN',extra={})=>({event_id:'evt-1',trade_id:'trade-1',engine_instance_id:'engine-1',session_id:'1',event_sequence:1,action,at:'2026-12-10T10:00:00+05:30',paper_only:true,strategy:'S1',market:'NIFTY',symbol:'NFO:TEST',side:1,qty:65,...(action==='OPEN'?{entry_premium:100}:action==='CLOSE'?{event_sequence:2,exit_premium:99,net_pnl:-90,gross_pnl:-65,fees:25}:{event_sequence:2,new_sl:90}),...extra});
const req=(events,token='secret')=>new Request('https://test/api/engine/events',{method:'POST',headers:{Authorization:'Bearer '+token},body:JSON.stringify({schema_version:1,events})});
class MockD1{
 constructor(results=null){this.results=results;this.calls=[];this.failure=null;}
 prepare(sql){return {sql,bind(...args){return {sql,args};}};}
 async batch(statements){this.calls.push(statements);if(this.failure)throw new Error(this.failure);return this.results||statements.map(()=>({success:true,meta:{changes:1}}));}
}
test('finite, aware, paper-only validation and conflicting aliases fail closed',async()=>{
 const {validateEvent}=await import(moduleURL);
 for(const patch of [{paper_only:false},{qty:0},{qty:true},{qty:1.5},{entry_premium:Infinity},{entry_premium:NaN},{at:'2026-12-10T10:00:00'},{at:'2026-02-30T10:00:00Z'},{side:0},{session_id:null},{trade_id:''},{event_sequence:0},{entry_premium:100,buy_price:101},{api_key:'do-not-store'}])assert.throws(()=>validateEvent(event('OPEN',patch)),undefined,JSON.stringify(patch));
 assert.throws(()=>validateEvent(event('CLOSE',{net_pnl:999})),/COST_CONFLICT/);
 const zero=validateEvent(event('CLOSE',{exit_premium:100,gross_pnl:0,fees:0,net_pnl:0}));assert.equal(zero.net_pnl,0);
 const missing=validateEvent(event('CLOSE',{net_pnl:null,gross_pnl:null,fees:null}));assert.equal(missing.net_pnl,null);
 assert.notEqual(validateEvent(event('OPEN',{at:'2026-12-10T10:00:00.123456Z'})).at,validateEvent(event('OPEN',{at:'2026-12-10T10:00:00.123457Z'})).at);
});
test('ingestion authenticates dedicated secret and acknowledges only successful D1 batch',async()=>{
 const {ingest}=await import(moduleURL);const db=new MockD1();
 await assert.rejects(ingest(req([event()]),{PAPER_DB:db,AUTH_TOKEN:'secret'}),/INGEST_NOT_CONFIGURED/);
 await assert.rejects(ingest(req([event()],'wrong'),{PAPER_DB:db,CF_ENGINE_INGEST_TOKEN:'secret'}),/UNAUTHORIZED/);
 assert.equal(db.calls.length,0);
 const result=await ingest(req([event()]),{PAPER_DB:db,CF_ENGINE_INGEST_TOKEN:'secret'});
 assert.deepEqual(result.acknowledged_event_ids,['evt-1']);assert.equal(result.persisted,true);
 assert.equal(db.calls[0][0].args[0],'evt-1');
 db.failure='D1_ERROR: SEQUENCE_CONFLICT';await assert.rejects(ingest(req([event()]),{PAPER_DB:db,CF_ENGINE_INGEST_TOKEN:'secret'}),e=>e.status===409);
 db.failure='private internal connection failure';await assert.rejects(ingest(req([event()]),{PAPER_DB:db,CF_ENGINE_INGEST_TOKEN:'secret'}),e=>e.status===503&&!e.message.includes('private'));
});
test('whole envelope is validated before writes; batch is atomic D1 call',async()=>{
 const {ingest}=await import(moduleURL);const db=new MockD1(),env={PAPER_DB:db,CF_ENGINE_INGEST_TOKEN:'secret'};
 await assert.rejects(ingest(req([event(),event('CLOSE',{event_id:'evt-2',qty:-1})]),env));assert.equal(db.calls.length,0);
 await assert.rejects(ingest(req([event(),event()]),env),/DUPLICATE_BATCH_EVENT/);
 const result=await ingest(req([event(),event('CLOSE',{event_id:'evt-2'})]),env);
 assert.equal(db.calls.length,1);assert.equal(db.calls[0].length,2);assert.deepEqual(result.acknowledged_event_ids,['evt-1','evt-2']);
});
const mockReads=()=>[
 [{order_id:'inferred-1',session_id:9,trade_date:'2026-12-10',opened_at:'2026-12-10T10:00:00+05:30',closed_at:'2026-12-10T10:02:00+05:30',strategy:'S1',market:'NIFTY',symbol:'NFO:TEST',quantity:65,entry_premium:100,exit_premium:99,gross_pnl:-65,fees:25,net_pnl:-90,status:'CLOSED',identity_status:'INFERRED_SESSION_SEQUENCE',exit_type:'TRAIL',has_trailing:1}],
 [{event_id:'import-o',order_id:'inferred-1',event_type:'OPEN',event_time:'2026-12-10T10:00:00+05:30'},{event_id:'import-c',order_id:'inferred-1',event_type:'CLOSE',event_time:'2026-12-10T10:02:00+05:30'}],[],[],
 [{session_date:'2026-12-08',report:JSON.stringify({date:'2026-12-08',trades:2,net_pnl:-20,trades_detail:[]})}],
 [{session_date:'2026-12-09',report:JSON.stringify({day:{trades:3,net_pnl:-40},visible_closed_rows:0})},{session_date:'2026-12-10',report:JSON.stringify({day:{trades:100,net_pnl:99999}})}],
 [{count:16}],[]].map(results=>({success:true,results}));
test('D1 read model retains aggregate-only days, replaces same-day snapshots, inference never eligible',async()=>{
 const {readDays,feed}=await import(moduleURL);const db=new MockD1(mockReads());const days=await readDays({PAPER_DB:db});
 assert.deepEqual(days.map(d=>d.date),['2026-12-08','2026-12-09','2026-12-10']);assert.equal(days[1].trades,3);assert.equal(days[1].net_pnl,-40);assert.equal(days[1].trades_detail,undefined);
 const d=days[2];assert.equal(d.trade_records.length,1);assert.equal(d.day.recorded_net_pnl,-90);assert.equal(d.day.net_pnl,null);assert.equal(d.trade_records[0].realized_pnl_eligible,false);assert.equal(d.trade_records[0].stop_updates.length,0);assert.equal(d.trade_records[0].event_timeline.length,2);
 assert.equal((await feed('first_goal_report.json',new URL('https://test'),{PAPER_DB:db})).sessions.length,3);
 const TradeReport=require('../mobile/www/trade-report.js');assert.equal(TradeReport.project(d).partial,true);
});
test('imported audit quarantine does not mark unrelated valid native day recovery',async()=>{
 const {readDays}=await import(moduleURL);const results=mockReads();
 results[2].results=[{trade_id:'native',trade_date:'2026-12-11',engine_instance_id:'engine',session_id:'2',strategy:'S1',market:'NIFTY',symbol:'NFO:TEST',qty:65,entry_price:100,entry_at:'2026-12-11T10:00:00Z',exit_at:'2026-12-11T10:02:00Z',exit_price:99,gross_pnl:-65,fees:25,net_pnl:-90,status:'CLOSED'}];
 const d=(await readDays({PAPER_DB:new MockD1(results)})).at(-1);assert.equal(d.reconciliation.status,'RECORDED');assert.equal(d.day.net_pnl,-90);assert.equal(d.trade_records[0].realized_pnl_eligible,true);
});
test('Worker routes D1-only reads, unavailable D1 never consults KV, old feed writes disabled',async()=>{
 const worker=(await import(pathToFileURL(path.resolve(__dirname,'../cloudflare/worker/src/index.js')).href)).default;
 const env={MONITOR_DATA:{get(){throw new Error('KV MUST NOT BE READ');}},PAPER_DB:new MockD1(mockReads())};
 let r=await worker.fetch(new Request('https://test/feed/data.json'),env);assert.equal(r.status,200);assert.equal((await r.json()).report_schema_version,2);
 r=await worker.fetch(new Request('https://test/feed/daily_history.json'),env);assert.equal((await r.json()).days.length,3);
 r=await worker.fetch(new Request('https://test/feed/archived_history.json'),env);assert.equal((await r.json()).days.length,3);
 r=await worker.fetch(new Request('https://test/feed/data.json'),{MONITOR_DATA:env.MONITOR_DATA});assert.equal(r.status,503);
 r=await worker.fetch(new Request('https://test/feed/data.json',{method:'PUT',body:'{}'}),env);assert.equal(r.status,405);
 r=await worker.fetch(req([event()]),{PAPER_DB:env.PAPER_DB,CF_ENGINE_INGEST_TOKEN:'secret'});assert.equal((await r.json()).persisted,true);
 r=await worker.fetch(new Request('https://test/exit/S1/NFO:TEST',{method:'PUT'}),env);assert.equal(r.status,503);
});
