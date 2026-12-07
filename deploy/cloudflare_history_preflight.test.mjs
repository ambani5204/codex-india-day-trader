import test from "node:test";
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {reconcile} from "./cloudflare_history_preflight.mjs";
const day={date:"2026-12-03",trades:1,net_pnl:-10,strategies:[{name:"ORB",trades:1,wins:0,pnl:-10}],trades_detail:[["11:00","ORB","P",100,99,"STOP",-10,"10:00",1,"CLOSED"]],opened_trades:2,unresolved_positions:[{strategy:"EMA",symbol:"Q",entry:90,qty:20,time:"13:35",sl:80,tp:100}]};
function fixture(days){const raw=Buffer.from(JSON.stringify({days}));return [raw,createHash("sha1").update("blob "+raw.length+"\0").update(raw).digest("hex")];}
test("reconciled totals preserve pending count and all historical metadata",()=>{
 const r=reconcile(...fixture([day]));assert.equal(r.closed,1);assert.equal(r.net_pnl,-10);assert.equal(r.unresolved,1);assert.equal(r.metadata_gaps,0);assert.equal(r.ready_for_import,true);
});
test("refuse duplicates, hash mismatch, and wrong totals",()=>{
 assert.throws(()=>reconcile(...fixture([day,day])));
 assert.throws(()=>reconcile(...fixture([{...day,net_pnl:1}])));
 assert.throws(()=>reconcile(fixture([day])[0],"0".repeat(40)));
});
