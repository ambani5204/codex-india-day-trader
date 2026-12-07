import test from "node:test";
import assert from "node:assert/strict";
import {projectIntraday,syncIntraday,syncArchive} from "./src/data-sync.mjs";
import {validateSnapshot} from "./src/worker.mjs";
const now=Date.parse("2026-12-07T07:48:00Z");
const feed={source:"LIVE",session_date:"2026-12-07",generated_at:"2026-12-07T07:46:00Z",status:"RUNNING",day:{net_pnl:10,gross_pnl:12,options_charges:2,trades:1,pnl_coverage:1,win_rate:"100%"},strategies:[{name:"ORB",pnl:10,trades:1,win:"100%"}],open_positions:[],history:[["private excluded"]],extra:"never retained"};
const fetchFor=obj=>async(url,opt)=>{assert.equal(opt.redirect,"manual");assert.equal(opt.headers.Authorization,undefined);return new Response(JSON.stringify(obj),{status:200});};
test("bounded aggregate, stale and invalid rejected",()=>{
 const p=projectIntraday(feed,now);assert.equal(p.day.net_pnl,10);assert.equal(p.open_position_count,0);assert.equal(p.history,undefined);assert.equal(p.extra,undefined);
 assert.equal(projectIntraday({...feed,generated_at:"2026-12-06T07:46:00Z"},now),null);
 assert.equal(projectIntraday({...feed,day:{...feed.day,net_pnl:999}},now),null);
});
test("exact replay and conflict protection",async()=>{
 let stored;const db={prepare(sql){return {bind(...a){return {run:async()=>{if(stored)return {meta:{changes:0}};stored={source_sha256:a[3],report:a[4]};return {meta:{changes:1}};},first:async()=>stored};}};}};
 assert.equal(await syncIntraday(now,db,fetchFor(feed),now),"INSERTED");
 assert.equal(await syncIntraday(now,db,fetchFor(feed),now),"REPLAY");
 await assert.rejects(syncIntraday(now,db,fetchFor({...feed,extra:"different"}),now),/CONFLICT/);
});
test("archive append, replay, existing conflict fail closed",async()=>{
 const rows=[];const db={prepare(sql){return {all:async()=>({results:rows}),bind(...a){return {run:async()=>{if(!rows.some(r=>r.session_date===a[0]))rows.push({session_date:a[0],report:a[2]});},first:async()=>rows.find(r=>r.session_date===a[0])};}};}};
 const d={date:"2026-12-04",trades:0,net_pnl:0,wins:0,losses:0,gross_profit:0,gross_loss:0,trades_detail:[],strategies:[],unresolved_positions:[],opened_trades:0};
 assert.equal(await syncArchive(now,db,validateSnapshot,fetchFor({days:[d]}),now),1);
 assert.equal(await syncArchive(now,db,validateSnapshot,fetchFor({days:[d]}),now),0);
 await assert.rejects(syncArchive(now,db,validateSnapshot,fetchFor({days:[{...d,date:"2026-12-07"}]}),now),/ARCHIVE_DATE/);
 rows[0].report=JSON.stringify({...JSON.parse(rows[0].report),net_pnl:1});
 await assert.rejects(syncArchive(now,db,validateSnapshot,fetchFor({days:[d]}),now),/CONFLICT/);
});
