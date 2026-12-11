// Synthetic offline evidence; no real trading or profitability claim.
const test=require('node:test');
const assert=require('node:assert/strict');
const report=require('../mobile/www/trade-report.js');
const row=(id,pnl,extra={})=>({trade_id:id,strategy:'TEST',status:'CLOSED',identity_status:'INFERRED',realized_pnl_eligible:false,net_pnl:pnl,...extra});
const day=(rows,extra={})=>({report_schema_version:2,report_revision:1,report_scope:{kind:'DAY',date:'2026-12-10',session_ids:[]},trade_records:rows,report_day:{net_pnl:null},...extra});
const stats=rows=>report.strategyStats([day(rows)])[0];
test('recorded inferred money stays separate from qualified money, including losses and zero',()=>{
 const s=stats([row('a',10,{gross_pnl:12,charges:2,exit_reason:'TRAIL'}),row('b',-4,{gross_pnl:-3,charges:1}),row('c',0,{gross_pnl:0,charges:0}),row('d',null)]);
 assert.equal(s.pnl,null);assert.equal(s.known,0);assert.equal(s.partial,true);
 assert.equal(s.recordedPnl,6);assert.equal(s.recordedGross,9);assert.equal(s.recordedCharges,3);
 assert.equal(s.recordedKnown,3);assert.equal(s.recordedWins,1);assert.equal(s.recordedLosses,1);assert.equal(s.recordedWinRate,'33%');assert.equal(s.trailingTrades,1);
});
test('unknown money stays null; real zero remains zero',()=>{
 const unknown=stats([row('a',null),row('b','12')]);
 for(const key of ['recordedPnl','recordedGross','recordedCharges','recordedWins','recordedLosses'])assert.equal(unknown[key],null,key);
 assert.equal(unknown.recordedWinRate,'—');
 const zero=stats([row('a',0)]);assert.equal(zero.recordedPnl,0);assert.equal(zero.recordedWins,0);assert.equal(zero.recordedWinRate,'0%');
});
test('conflicts, open and recovery rows never supply recorded money or trailing exits',()=>{
 const s=stats([row('a',9,{identity_status:'CONFLICT',exit_reason:'TRAIL'}),row('b',8,{status:'OPEN',exit_reason:'TRAIL'}),row('c',7,{status:'RECOVERY_REQUIRED'}),row('d',-2)]);
 assert.equal(s.recordedPnl,-2);assert.equal(s.recordedKnown,1);assert.equal(s.trailingTrades,0);
});
test('repeated source views and duplicate execution IDs count recorded money once',()=>{
 const d=day([row('a',1.11),row('a',1.11),row('b',2.22)]);
 const s=report.strategyStats([d,d])[0];assert.equal(s.recordedPnl,3.33);assert.equal(s.recordedKnown,2);
});
test('contradictory same-ID closes remain quarantined',()=>{
 const s=stats([row('a',10),row('a',11)]);assert.equal(s.recordedPnl,null);assert.equal(s.recordedKnown,0);
});
test('ambiguous missing-ID source overlap suppresses recorded aggregates',()=>{
 const a=day([row(null,10)]),b=day([row(null,11)],{report_revision:2});
 const s=report.strategyStats([a,b])[0];
 for(const key of ['recordedPnl','recordedGross','recordedCharges','recordedKnown','recordedWins','recordedLosses','trailingTrades'])assert.equal(s[key],null,key);
 assert.equal(s.recordedWinRate,'—');
});
test('provided gross and charges do not require known net or imply qualification',()=>{
 const s=stats([row('a',null,{gross_pnl:5,charges:0,exit_reason:'TRAIL'})]);
 assert.equal(s.recordedPnl,null);assert.equal(s.recordedGross,5);assert.equal(s.recordedCharges,0);assert.equal(s.trailingTrades,1);assert.equal(s.pnl,null);
});
