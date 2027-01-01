const {test}=require('node:test');const assert=require('node:assert/strict');const path=require('node:path');const fs=require('node:fs');const {pathToFileURL}=require('node:url');globalThis.crypto=require('node:crypto').webcrypto;
const load=()=>import(pathToFileURL(path.resolve(__dirname,'../cloudflare/worker/src/marks.js')).href);
const at=(s=0)=>new Date(Date.now()-s*1000).toISOString();
const mark=(x={})=>({trade_id:'t1',quote_at:at(2),last_price:101,bid:100.5,unrealized_net:-35.2,...x});const body=(m=[mark()],x={})=>({schema_version:1,paper_only:true,observed_at:at(1),marks:m,...x});
test('only complete, fresh, paper-only prices are accepted',async()=>{
 const {validateMarks}=await load();assert.equal(validateMarks(body())[0].bid,100.5);
 for(const b of [body([]),body([mark(),mark()]),body([mark({bid:0})]),body([mark({bid:'1'})]),body([mark({last_price:NaN})]),body([mark({extra:1})]),body([mark({quote_at:at(-30)})]),body(undefined,{paper_only:false}),body(undefined,{observed_at:at(200)})])assert.throws(()=>validateMarks(b));
});
test('writes need the engine token',async()=>{
 const {ingestMarks}=await load();const calls=[];const env={CF_ENGINE_INGEST_TOKEN:'s',PAPER_DB:{prepare:sql=>({bind:(...a)=>({sql,a})}),batch:async q=>{calls.push(q);return q.map(()=>({success:true}));}}};
 const req=t=>new Request('https://x/api/engine/marks',{method:'POST',headers:{Authorization:'Bearer '+t},body:JSON.stringify(body())});
 await assert.rejects(ingestMarks(req('bad'),env),/UNAUTHORIZED/);assert.equal(calls.length,0);assert.equal((await ingestMarks(req('s'),env)).count,1);assert.equal(calls[0][0].a[0],'t1');
});
test('prices join open trades, old ones are marked, and a missing table changes nothing',async()=>{
 const {addMarks}=await load();const r={date:'2027-01-04',open_positions:[{trade_id:'t1',entry:100},{trade_id:'t2',entry:5}]};const env=rows=>({PAPER_DB:{prepare:()=>({bind:()=>({all:async()=>{if(!rows)throw new Error('no table');return {results:rows};}})})}});
 const o=(await addMarks(r,env([{trade_id:'t1',last_price:101,bid:100.5,unrealized_net:-35.2,quote_at:at(200)}]))).open_positions;assert.equal(o[0].ltp,101);assert.equal(o[0].bid,100.5);assert.equal(o[0].price_stale,true);assert.equal(o[1].ltp,undefined);assert.deepEqual(await addMarks(r,env(null)),r);
});
test('S11 shows its index exit, not the safety guard premium',()=>{
 const h=fs.readFileSync(path.resolve(__dirname,'../mobile/www/index.html'),'utf8');const g=require('../mobile/www/trade-report.js').indexExit;assert.equal(g({strategy:'S11_nifty_1000_reversal'}).stop,'Index 0.2%');assert.equal(g({strategy:'S1_orb'}),null);assert.equal(g({strategy:'S1_orb',entry:200,tp:270}),null);assert.equal(g({strategy:'S1_orb',entry:'',tp:''}),null);for(const [n,t] of [['S1_orb','1:3'],['S2_supertrend_sma','1:2'],['S3_utbot_macd','None'],['S4_buffer_breakout','1:3'],['S5_sma_rsi','None'],['S7_reversal_v1','1:5'],['S8_ema9_ema15_v2','None'],['S9_three_candle_v2','1:5'],['S10_st1_approx','None'],['S12_st1_v2','1:3']])assert.equal(g({strategy:n,entry:200,tp:5200}).t,t);assert.equal(g({strategy:'S6_equity_rsima_scanner',entry:200,tp:5200}),null);assert.ok(h.includes('Price if sold now (bid)'));
});
test('the price reaches the screen: it survives the report step, never goes back in time and never touches a closed trade',()=>{
 const T=require('../mobile/www/trade-report.js');const rec=(id,x={})=>({trade_id:id,session_id:'1',strategy:'S9_three_candle_v2',market:'NIFTY',symbol:'NFO:NIFTY_25250_2027-01-05_CE',status:'OPEN',identity_status:'IDENTIFIED',entry_price:133,quantity:65,entry_at:'2027-01-04T04:25:10Z',current_stop_loss:103,target:193,stop_updates:[],event_timeline:[],...x});
 const closed={status:'CLOSED',exit_price:140,exit_at:'2027-01-04T05:10:00Z',exit_reason:'TP',net_pnl:385,gross_pnl:455,charges:70,realized_pnl_eligible:true};
 const day=(R,open)=>({report_schema_version:2,report_revision:1,trade_records:R,report_scope:{kind:'DAY',date:'2027-01-04',session_ids:['1']},session_date:'2027-01-04',day:{},open_positions:open,reconciliation:{status:'RECORDED',reasons:[]}});
 const price=(ltp,sec)=>({...rec('a'),ltp,bid:ltp-.2,unrealized_pnl:(ltp-.2-133)*65-70,quote_at:`2027-01-04T05:00:${sec}Z`,price_stale:false});const m={};
 const see=(R,open)=>{const d=day(R,open);return T.withMarks(T.project(d),d,m).unresolved_positions;};
 assert.equal(T.project(day([rec('a')],[price(150,'10')])).unresolved_positions[0].ltp,undefined);      // why it was lost
 assert.equal(see([rec('a')],[price(150,'10')])[0].ltp,150);assert.equal(see([rec('a')],[price(151,'25')])[0].ltp,151);
 assert.equal(see([rec('a')],[price(149,'20')])[0].ltp,151);                                             // late answer
 assert.equal(see([rec('a')],[rec('a')])[0].quote_at,'2027-01-04T05:00:25Z');                            // answer without a price
 assert.equal(see([rec('a'),rec('b')],[price(152,'40'),rec('b')])[1].ltp,undefined);                     // one contract has none
 const gone=see([rec('a',closed)],[price(160,'50')]);assert.equal(gone.length,0);assert.deepEqual(m,{});  // closed stays closed
});
test('the page uses that step',()=>{const h=fs.readFileSync(path.resolve(__dirname,'../mobile/www/index.html'),'utf8');assert.ok(h.includes('TradeReport.withMarks('));});
