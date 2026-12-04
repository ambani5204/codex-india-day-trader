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
