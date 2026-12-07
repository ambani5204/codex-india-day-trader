import test from "node:test";
import assert from "node:assert/strict";
import app,{validateCommand,validateSnapshot} from "./src/worker.mjs";
test("only one lot; no fake exits or added fields",()=>{
 const b={id:"a",kind:"UPDATE_STRATEGY_SETTINGS",payload:{strategy:"ORB",lots:1,sl_points:30,tp_points:40}};
 assert.equal(validateCommand(b).payload.lots,1);
 assert.equal(validateCommand({...b,payload:{...b.payload,lots:2}}),null);
 assert.equal(validateCommand({id:"b",kind:"EXIT_POSITION",payload:{position_id:"p",exit_price:123}}),null);
});
test("known realized totals only; preserve unresolved",()=>{
 const b={date:"2026-12-03",source_sha:"a".repeat(40),trades:1,net_pnl:-10,trades_detail:[["11:00","ORB","P",100,99,"STOP",-10,"10:00",1,"CLOSED"]],unresolved_positions:[{strategy:"EMA",symbol:"Q",entry:815.41,qty:80}]};
 assert.equal(validateSnapshot(b).opened_trades,2);
 const pending={...b.unresolved_positions[0],time:"13:35",sl:670.85,tp:999.2};
 const v=validateSnapshot({...b,unresolved_positions:[pending]});
 assert.equal(v.unresolved_positions[0].time,"13:35");assert.equal(v.unresolved_positions[0].sl,670.85);assert.equal(v.unresolved_positions[0].tp,999.2);assert.equal(v.gross_loss,10);assert.equal(v.losses,1);
 assert.equal(validateSnapshot(b).strategies[0].pnl,-10);
 assert.equal(validateSnapshot({...b,net_pnl:0}),null);
 assert.equal(validateSnapshot({...b,trades:2}),null);
});
test("unauthenticated or unconfigured requests fail closed",async()=>{
 const req=new Request("https://example.test/health");
 assert.equal((await app.fetch(req,{})).status,401);
 const env={OWNER_TOKEN:"a".repeat(43),IMPORT_TOKEN:"b".repeat(43)};
 assert.equal((await app.fetch(req,env)).status,401);
 assert.equal((await app.fetch(new Request(req,{headers:{authorization:"Bearer "+env.OWNER_TOKEN}}),env)).status,200);
});

test("owner-only staged command status, replay and conflict never imply execution",async()=>{
 const rows=new Map();
 const db={prepare(sql){return {bind(...v){return {async first(){
  return rows.get(v[0])??null;
 },async run(){if(!rows.has(v[0])){rows.set(v[0],{id:v[0],kind:v[1],payload:v[2],created_at:1});return {meta:{changes:1}};}return {meta:{changes:0}};}};}};}};
 const env={DB:db,OWNER_TOKEN:"a".repeat(43),IMPORT_TOKEN:"b".repeat(43)};
 const request=(path,role,body)=>new Request("https://example.test"+path,{method:body?"POST":"GET",headers:{authorization:"Bearer "+role,"content-type":"application/json"},...(body?{body:JSON.stringify(body)}:{})});
 const cmd={id:"x",kind:"EXIT_POSITION",payload:{position_id:"position-a"}};
 assert.equal((await app.fetch(request("/commands",env.IMPORT_TOKEN,cmd),env)).status,404);
 const first=await app.fetch(request("/commands",env.OWNER_TOKEN,cmd),env);
 assert.equal(first.status,202);assert.equal((await first.json()).executed,false);
 assert.equal((await app.fetch(request("/commands",env.OWNER_TOKEN,cmd),env)).status,200);
 assert.equal((await app.fetch(request("/commands",env.OWNER_TOKEN,{...cmd,payload:{position_id:"different"}}),env)).status,409);
 const status=await app.fetch(request("/commands/x",env.OWNER_TOKEN),env);
 assert.equal(status.status,200);assert.equal((await status.json()).status,"STAGED_NOT_EXECUTED");
 assert.equal((await app.fetch(request("/commands/x",env.IMPORT_TOKEN),env)).status,404);
 assert.equal((await app.fetch(request("/commands/missing",env.OWNER_TOKEN),env)).status,404);
});

test("report credential is independently read only and collision fails closed",async()=>{
 const env={REPORT_TOKEN:"r".repeat(43),DB:{prepare(){return {bind(){return {async all(){return {results:[]};}};}};}}};
 const req=(path,method="GET")=>new Request("https://example.test"+path,{method,headers:{authorization:"Bearer "+env.REPORT_TOKEN}});
 assert.equal((await app.fetch(req("/health"),env)).status,200);
 assert.equal((await app.fetch(req("/reports?from=2026-11-27&to=2026-12-04"),env)).status,200);
 for(const path of ["/commands","/snapshots"])assert.equal((await app.fetch(req(path,"POST"),env)).status,404);
 assert.equal((await app.fetch(req("/commands/test"),env)).status,404);
 assert.equal((await app.fetch(req("/health"),{...env,OWNER_TOKEN:env.REPORT_TOKEN})).status,401);
});

test("scheduler endpoint requires owner/report role and cannot execute",async()=>{
 const env={REPORT_TOKEN:"r".repeat(43),DB:{prepare(){return {async first(){return {status:"NO_WORKFLOW_OBSERVED"};}};}}};
 const url="https://example.test/scheduler/status";
 assert.equal((await app.fetch(new Request(url),env)).status,401);
 const r=await app.fetch(new Request(url,{headers:{authorization:"Bearer "+env.REPORT_TOKEN}}),env);
 assert.equal(r.status,200);const body=await r.json();assert.equal(body.execution_enabled,false);assert.equal(body.observation.status,"NO_WORKFLOW_OBSERVED");
});
