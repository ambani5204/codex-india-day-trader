/* Read-only staging connector. Credentials stay in memory, never in storage. */
(function(root){
"use strict";
const ORIGIN="https://algobani-paper-staging.ambanihimanshupatidar.workers.dev";
const tokenOk=t=>typeof t==="string"&&/^[A-Za-z0-9_-]{43,128}$/.test(t);
const dateOk=d=>typeof d==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(d)&&Number.isFinite(Date.parse(d))&&new Date(d).toISOString().slice(0,10)===d;
const textOk=v=>typeof v==="string"&&v.length<=160&&!/[<>&"'\x00-\x1f]/.test(v);
const num=v=>typeof v==="number"&&Number.isFinite(v);
function validateDay(d){
 if(!d||!dateOk(d.date)||!(/^[a-f0-9]{40}$/).test(d.source_sha)||!Number.isSafeInteger(d.trades)||d.trades<0||!num(d.net_pnl)||!Array.isArray(d.trades_detail)||d.trades_detail.length!==d.trades)return false;
 if(!d.trades_detail.every(r=>Array.isArray(r)&&r.length===10&&r[9]==="CLOSED"&&num(r[6])&&r.every(v=>v===null||num(v)||textOk(v))))return false;
 if(Math.abs(d.trades_detail.reduce((a,r)=>a+r[6],0)-d.net_pnl)>.011)return false;
 if(!Array.isArray(d.strategies)||d.strategies.some(s=>!s||!textOk(s.name)||!Number.isSafeInteger(s.trades)||!num(s.pnl)||!Number.isSafeInteger(s.wins)||!Number.isSafeInteger(s.losses)))return false;
 const g=new Map();for(const r of d.trades_detail){const a=g.get(r[1])||{trades:0,wins:0,losses:0,pnl:0};a.trades++;a.wins+=r[6]>0?1:0;a.losses+=r[6]<0?1:0;a.pnl+=r[6];g.set(r[1],a);}
 if(g.size!==d.strategies.length||new Set(d.strategies.map(s=>s.name)).size!==g.size||d.strategies.some(s=>{const a=g.get(s.name);return !a||a.trades!==s.trades||a.wins!==s.wins||a.losses!==s.losses||Math.abs(a.pnl-s.pnl)>.011;}))return false;
 const wins=d.trades_detail.filter(r=>r[6]>0).length,losses=d.trades_detail.filter(r=>r[6]<0).length;
 if(d.wins!==wins||d.losses!==losses||!num(d.gross_profit)||!num(d.gross_loss)||Math.abs(d.gross_profit-d.trades_detail.reduce((a,r)=>a+Math.max(0,r[6]),0))>.011||Math.abs(d.gross_loss-d.trades_detail.reduce((a,r)=>a+Math.max(0,-r[6]),0))>.011)return false;
 return Array.isArray(d.unresolved_positions)&&d.opened_trades===d.trades+d.unresolved_positions.length&&d.unresolved_positions.every(p=>p&&textOk(p.strategy)&&textOk(p.symbol)&&num(p.entry)&&Number.isSafeInteger(p.qty)&&p.qty>0&&p.status==="RECOVERY_REQUIRED"&&(p.time===null||textOk(p.time))&&(p.sl===null||num(p.sl))&&(p.tp===null||num(p.tp)));
}
function merge(existing,cloud){
 const map=new Map(existing.map(d=>[d.date,d]));let accepted=0,conflicts=0;
 for(const d of cloud){
  if(!validateDay(d)){conflicts++;continue;}
  const old=map.get(d.date);
  if(old&&(!Array.isArray(old.trades_detail)||old.trades!==d.trades||Math.abs(old.net_pnl-d.net_pnl)>.011||JSON.stringify(old.trades_detail)!==JSON.stringify(d.trades_detail))){conflicts++;continue;}
  map.set(d.date,d);accepted++;
 }
 return {days:[...map.values()],accepted,conflicts};
}
async function getReports(http,token,from,to){
 if(!tokenOk(token)||!http||!dateOk(from)||!dateOk(to)||from>to||(Date.parse(to)-Date.parse(from))/86400000>366)throw Error("INVALID_CONFIG");
 const get=async(path)=>{const r=await http.get({url:ORIGIN+path,headers:{Authorization:"Bearer "+token,Accept:"application/json","User-Agent":"Algobani-Android/1.0"},disableRedirects:true,connectTimeout:7000,readTimeout:7000});
 if(r.status!==200)throw Error(r.status===401?"AUTH_REQUIRED":"CLOUD_UNAVAILABLE");
 return typeof r.data==="string"?JSON.parse(r.data):r.data;};
 const health=await get("/health");
 if(health?.mode!=="PAPER_STAGING"||health.execution_enabled!==false||health.one_lot!==true)throw Error("UNVERIFIED_MODE");
 const report=await get("/reports?from="+from+"&to="+to);
 if(report?.mode!=="PAPER_STAGING"||!Array.isArray(report.days)||report.days.some(d=>!validateDay(d)||d.date<from||d.date>to)||new Set(report.days.map(d=>d.date)).size!==report.days.length)throw Error("UNVERIFIED_REPORT");
 return report.days;
}
const api={ORIGIN,tokenOk,validateDay,merge,getReports};
if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.AlgobaniCloud=api;
})(typeof globalThis!=="undefined"?globalThis:this);
