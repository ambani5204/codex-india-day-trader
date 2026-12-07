import test from "node:test";
import assert from "node:assert/strict";
import {classify,marketTime,observeMarket} from "./src/watchdog.mjs";
const now=Date.parse("2026-12-07T04:29:00Z"),run={created_at:"2026-12-07T03:40:00Z",status:"in_progress"},fresh={session_date:"2026-12-07",generated_at:"2026-12-07T04:25:00Z",status:"RUNNING"};
test("IST window boundaries",()=>{assert.equal(marketTime(Date.parse("2026-12-07T03:44:00Z")).active,false);assert.equal(marketTime(Date.parse("2026-12-07T03:45:00Z")).active,true);assert.equal(marketTime(Date.parse("2026-12-06T04:00:00Z")).active,false);assert.equal(marketTime(Date.parse("2026-12-07T10:05:00Z")).active,false);});
test("missing, unknown, stale, active not proof of execution",()=>{
 assert.equal(classify(now,[],fresh).status,"NO_WORKFLOW_OBSERVED");
 assert.equal(classify(now,null,fresh).status,"WORKFLOW_UNKNOWN");
 assert.equal(classify(now,[run],{...fresh,session_date:"2026-12-04"}).status,"RUN_OBSERVED_FEED_STALE_OR_UNCONFIRMED");
 assert.equal(classify(now,[run],fresh).status,"RUN_OBSERVED_FEED_FRESH");
 assert.equal(classify(now,[{...run,status:"completed"}],fresh).status,"NO_ACTIVE_WORKFLOW_OBSERVED");
});
test("tick idempotency and read-only network calls",async()=>{
 const rows=new Map(),calls=[];
 const db={prepare(sql){assert.match(sql,/ON CONFLICT\(scheduled_at\) DO NOTHING/);return {bind(...a){return {async run(){if(!rows.has(a[0]))rows.set(a[0],a);}};}};}};
 const fetcher=async(url,opt)=>{calls.push(url);assert.equal(opt.method,undefined);assert.equal(opt.redirect,"manual");return {ok:true,json:async()=>url.includes("api.github.com")?{workflow_runs:[run]}:fresh};};
 await observeMarket(now,db,fetcher,now);await observeMarket(now,db,fetcher,now);
 assert.equal(rows.size,1);assert.equal(calls.length,4);
 await observeMarket(now-3600000,db,fetcher,now);assert.equal(calls.length,4);
});

test("redirect responses remain unknown, never followed",async()=>{
 const rows=[];const db={prepare(){return {bind(...a){return {async run(){rows.push(a);}};}};}};
 const fetcher=async(url,opt)=>{assert.equal(opt.redirect,"manual");return {status:302,ok:false,json:async()=>{throw Error("must not read redirect");}};};
 await observeMarket(now,db,fetcher,now);assert.equal(rows[0][3],"WORKFLOW_UNKNOWN");assert.equal(rows[0][5],null);
});

test("startup credential only sent to fixed GitHub workflow API",async()=>{
 const token="x".repeat(40),calls=[];
 const db={prepare(){return {bind(){return {run:async()=>{}};}};}};
 const fetcher=async(url,opt)=>{calls.push(url);assert.equal(opt.redirect,"manual");assert.equal(opt.headers.Authorization,url.startsWith("https://api.github.com/")?"Bearer "+token:undefined);return {ok:true,json:async()=>url.includes("api.github.com")?{workflow_runs:[run]}:fresh};};
 await observeMarket(now,db,fetcher,now,token);assert.equal(calls.length,2);
});
