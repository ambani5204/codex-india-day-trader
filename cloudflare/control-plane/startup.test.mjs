import test from "node:test";
import assert from "node:assert/strict";
import {eligibleFeed,emptyInventory,recoverMissedStart} from "./src/startup.mjs";
const now=Date.parse("2026-12-08T03:50:00Z"),feed={status:"COMPLETE",session_date:"2026-12-07",generated_at:"2026-12-07T10:05:00Z",open_positions:[]};
function fixture({previous=feed,runs=[],guard="bc009fbb245427b4f56c3b6d2b82bcaeeab9fb9c",failPost=false}={}){
 const claims=new Set(),outcomes=[],calls=[];
 const DB={prepare(sql){return {bind(...a){return {first:async()=>claims.has(a[0])?{market_date:a[0]}:null,run:async()=>{if(sql.includes("INSERT INTO startup_claims")){if(claims.has(a[0]))return {meta:{changes:0}};claims.add(a[0]);return {meta:{changes:1}};}outcomes.push(a);return {meta:{changes:1}};}};}};}};
 const fetcher=async(url,opt)=>{
  calls.push({url,method:opt.method??"GET"});assert.equal(opt.redirect,"manual");
  if(url.includes("raw.githubusercontent.com")){assert.equal(opt.headers.Authorization,undefined);return {ok:true,json:async()=>previous};}
  if(opt.method==="POST"){assert.equal(JSON.parse(opt.body).ref,"main");if(failPost)throw Error("timeout");return {status:204};}
  return {ok:true,json:async()=>url.includes("/git/ref/")?{object:{sha:guard}}:{total_count:runs.length,workflow_runs:runs}};
 };
 return {env:{DB,GITHUB_STARTUP_TOKEN:"x".repeat(40)},fetcher,claims,outcomes,calls};
}
test("date and prior feed fail closed",async()=>{
 const a=fixture();assert.equal(await recoverMissedStart(now,a.env,a.fetcher,now-86400000),"OUTSIDE_PILOT");
 assert.equal(await recoverMissedStart(now,{DB:a.env.DB},a.fetcher,now),"CREDENTIAL_NOT_CONFIGURED");assert.equal(a.calls.length,0);
 const b=fixture({previous:{...feed,open_positions:[{}]}});assert.equal(await recoverMissedStart(now,b.env,b.fetcher,now),"PRIOR_FEED_NOT_VERIFIED_FLAT");
 assert.equal(eligibleFeed(feed,"2026-12-08"),true);
});
test("other runs and changed gate block",async()=>{
 const a=fixture({runs:[{head_branch:"main",status:"in_progress",created_at:"2026-12-08T03:40:00Z"}]});
 assert.equal(await recoverMissedStart(now,a.env,a.fetcher,now),"RUN_EXISTS_OR_UNKNOWN");
 const b=fixture({guard:"wrong"});assert.equal(await recoverMissedStart(now,b.env,b.fetcher,now),"GUARD_CHANGED");
 assert.equal(emptyInventory({total_count:1,workflow_runs:[]},"2026-12-08"),false);
});
test("atomic claim permits one dispatch and never implies execution",async()=>{
 const a=fixture();const result=await Promise.all([recoverMissedStart(now,a.env,a.fetcher,now),recoverMissedStart(now,a.env,a.fetcher,now)]);
 assert.ok(result.includes("DISPATCH_ACCEPTED_NOT_EXECUTION"));assert.ok(result.includes("ALREADY_CLAIMED"));assert.equal(a.calls.filter(x=>x.method==="POST").length,1);assert.equal(a.outcomes.length,1);
});
test("ambiguous POST never retried",async()=>{
 const a=fixture({failPost:true});assert.equal(await recoverMissedStart(now,a.env,a.fetcher,now),"DISPATCH_UNCERTAIN");
 assert.equal(await recoverMissedStart(now,a.env,a.fetcher,now),"ALREADY_CLAIMED");assert.equal(a.calls.filter(x=>x.method==="POST").length,1);
});
