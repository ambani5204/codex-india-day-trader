// ALGOBANI staging: no broker access or actual paper execution.
import {observeMarket} from './watchdog.mjs';
import {recoverMissedStart, verifyDispatchCanary} from './startup.mjs';
import {syncIntraday,syncArchive,LIVE_CRON,ARCHIVE_CRON} from './data-sync.mjs';
const reply=(data,status=200)=>new Response(JSON.stringify(data),{status,headers:{"content-type":"application/json","cache-control":"no-store","x-content-type-options":"nosniff"}});
const idOk=x=>typeof x==="string"&&/^[A-Za-z0-9_-]{1,96}$/.test(x);
const secretOk=x=>typeof x==="string"&&/^[A-Za-z0-9_-]{43,128}$/.test(x);
const dateOk=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
const finite=x=>typeof x==="number"&&Number.isFinite(x);
async function equal(a,b){
  if(!secretOk(a)||!secretOk(b))return false;
  const e=new TextEncoder();
  const [x,y]=await Promise.all([crypto.subtle.digest("SHA-256",e.encode(a)),crypto.subtle.digest("SHA-256",e.encode(b))]);
  const aa=new Uint8Array(x),bb=new Uint8Array(y);let n=0;for(let i=0;i<aa.length;i++)n|=aa[i]^bb[i];return n===0;
}
async function role(req,env){
  const t=(req.headers.get("authorization")||"").match(/^Bearer ([A-Za-z0-9_-]{43,128})$/)?.[1];
  if(secretOk(env.REPORT_TOKEN)&&!await equal(env.REPORT_TOKEN,env.OWNER_TOKEN)&&!await equal(env.REPORT_TOKEN,env.IMPORT_TOKEN)&&await equal(t,env.REPORT_TOKEN))return "report";
  if(!secretOk(env.OWNER_TOKEN)||!secretOk(env.IMPORT_TOKEN)||await equal(env.OWNER_TOKEN,env.IMPORT_TOKEN)||await equal(env.REPORT_TOKEN,env.OWNER_TOKEN)||await equal(env.REPORT_TOKEN,env.IMPORT_TOKEN))return null;
  if(await equal(t,env.OWNER_TOKEN))return "owner";
  if(await equal(t,env.IMPORT_TOKEN))return "import";
  return null;
}
export function validateCommand(b){
  if(!b||!idOk(b.id)||!b.payload||typeof b.payload!=="object"||Array.isArray(b.payload))return null;
  const p=b.payload;
  if(b.kind==="EXIT_POSITION"&&Object.keys(p).length===1&&idOk(p.position_id))return {id:b.id,kind:b.kind,payload:{position_id:p.position_id}};
  if(b.kind==="UPDATE_STRATEGY_SETTINGS"&&Object.keys(p).length===4&&idOk(p.strategy)&&p.lots===1&&finite(p.sl_points)&&p.sl_points>0&&finite(p.tp_points)&&p.tp_points>0)return {id:b.id,kind:b.kind,payload:{strategy:p.strategy,lots:1,sl_points:p.sl_points,tp_points:p.tp_points}};
  return null;
}
export function validateSnapshot(b){
  if(!b||!dateOk(b.date)||typeof b.source_sha!=="string"||!/^[a-f0-9]{40}$/.test(b.source_sha)||!Number.isSafeInteger(b.trades)||b.trades<0||!finite(b.net_pnl)||!Array.isArray(b.trades_detail)||b.trades_detail.length!==b.trades)return null;
  if(!b.trades_detail.every(r=>Array.isArray(r)&&r.length>=10&&r[9]==="CLOSED"&&finite(r[6])&&r.slice(0,10).every(x=>x===null||typeof x==="string"&&x.length<=160||finite(x))))return null;
  const rows=b.trades_detail.map(r=>r.slice(0,10));
  if(Math.abs(rows.reduce((n,r)=>n+r[6],0)-b.net_pnl)>.011)return null;
  // Derive strategy totals from exact rows; do not accept arbitrary source fields.
  const g=new Map();for(const r of rows){const a=g.get(r[1])||{name:r[1],trades:0,wins:0,losses:0,pnl:0};a.trades++;a.pnl+=r[6];if(r[6]>0)a.wins++;if(r[6]<0)a.losses++;g.set(r[1],a);}
  const u=b.unresolved_positions??[];
  if(!Array.isArray(u)||u.some(p=>!p||typeof p.strategy!=="string"||typeof p.symbol!=="string"||!finite(p.entry)||!Number.isSafeInteger(p.qty)||p.qty<=0||
    (p.time!=null&&(typeof p.time!=="string"||!/^\d{2}:\d{2}$/.test(p.time)))||(p.sl!=null&&!finite(p.sl))||(p.tp!=null&&!finite(p.tp))))return null;
  const round=n=>Math.round(n*100)/100;
  const wins=rows.filter(r=>r[6]>0).length,losses=rows.filter(r=>r[6]<0).length;
  return {date:b.date,source_sha:b.source_sha,trades:b.trades,net_pnl:b.net_pnl,wins,losses,win_rate:wins+losses?Math.round(100*wins/(wins+losses))+"%":"—",
    gross_profit:round(rows.reduce((n,r)=>n+Math.max(0,r[6]),0)),gross_loss:round(rows.reduce((n,r)=>n+Math.max(0,-r[6]),0)),
    trades_detail:rows,strategies:[...g.values()].map(a=>({...a,pnl:round(a.pnl),win_rate:a.wins+a.losses?Math.round(100*a.wins/(a.wins+a.losses))+"%":"—"})),
    unresolved_positions:u.map(p=>({strategy:p.strategy,symbol:p.symbol,entry:p.entry,qty:p.qty,time:p.time??null,sl:p.sl??null,tp:p.tp??null,status:"RECOVERY_REQUIRED"})),opened_trades:b.trades+u.length};
}
async function body(req){
  const raw=await req.text();if(raw.length>250000)throw Error("too large");return JSON.parse(raw);
}
export default {async scheduled(event,env){if(event.cron===LIVE_CRON){await syncIntraday(event.scheduledTime,env.DB);return;}if(event.cron===ARCHIVE_CRON){await syncArchive(event.scheduledTime,env.DB,validateSnapshot);return;}await observeMarket(event.scheduledTime,env.DB,fetch,Date.now(),env.GITHUB_STARTUP_TOKEN);await verifyDispatchCanary(event.scheduledTime,env);await recoverMissedStart(event.scheduledTime,env);},async fetch(req,env){
  try{
    const who=await role(req,env);if(!who)return reply({error:"unauthorized"},401);
    const u=new URL(req.url),p=u.pathname;
    if(p==="/health"&&req.method==="GET")return reply({mode:"PAPER_STAGING",execution_enabled:false,one_lot:true});
    if(p==="/scheduler/status"&&req.method==="GET"&&(who==="owner"||who==="report")){
      const observation=await env.DB.prepare("SELECT scheduled_at,observed_at,market_date,status,workflow_status,feed_date,feed_age_seconds FROM scheduler_observations ORDER BY scheduled_at DESC LIMIT 1").first();
      return reply({mode:"PAPER_STAGING",execution_enabled:false,observation:observation??null});
    }
    if(p==="/intraday"&&req.method==="GET"&&(who==="owner"||who==="report")){
      const r=await env.DB.prepare("SELECT report,observed_at,source_sha256 FROM intraday_snapshots ORDER BY generated_at DESC LIMIT 1").first();
      return reply({mode:"PAPER_STAGING",execution_enabled:false,source:"GITHUB_MIRROR",observation:r?{report:JSON.parse(r.report),observed_at:r.observed_at,source_sha256:r.source_sha256}:null});
    }
    if(p==="/reports"&&req.method==="GET"&&(who==="owner"||who==="report")){
      const f=u.searchParams.get("from"),t=u.searchParams.get("to");
      if(!dateOk(f)||!dateOk(t)||f>t||(Date.parse(t)-Date.parse(f))/86400000>366)return reply({error:"invalid range"},400);
      const q=await env.DB.prepare("SELECT report FROM daily_snapshots WHERE id IN (SELECT MAX(id) FROM daily_snapshots WHERE session_date BETWEEN ? AND ? GROUP BY session_date) ORDER BY session_date").bind(f,t).all();
      return reply({mode:"PAPER_STAGING",days:q.results.map(r=>JSON.parse(r.report))});
    }
    if(p==="/snapshots"&&req.method==="POST"&&who==="import"){
      let v;try{v=validateSnapshot(await body(req));}catch{return reply({error:"invalid body"},400);}
      if(!v)return reply({error:"invalid or unreconciled snapshot"},400);
      const old=await env.DB.prepare("SELECT report FROM daily_snapshots WHERE session_date=? AND source_sha=?").bind(v.date,v.source_sha).first();
      const payload=JSON.stringify(v);
      if(old)return old.report===payload?reply({status:"ALREADY_STAGED"}):reply({error:"snapshot conflict"},409);
      // Reject a newer incomplete report that would hide known closed trades.
      const prior=await env.DB.prepare("SELECT report FROM daily_snapshots WHERE session_date=? ORDER BY id DESC LIMIT 1").bind(v.date).first();
      if(prior&&JSON.parse(prior.report).trades>v.trades)return reply({error:"trade count regression"},409);
      await env.DB.prepare("INSERT INTO daily_snapshots(session_date,source_sha,report) VALUES(?,?,?)").bind(v.date,v.source_sha,payload).run();
      return reply({status:"STAGED"},201);
    }
    if(p.startsWith("/commands/")&&req.method==="GET"&&who==="owner"){
      const id=p.slice("/commands/".length);
      if(!idOk(id))return reply({error:"invalid command id"},400);
      const row=await env.DB.prepare("SELECT id,kind,created_at FROM paper_commands WHERE id=?").bind(id).first();
      return row?reply({id:row.id,kind:row.kind,created_at:row.created_at,status:"STAGED_NOT_EXECUTED",executed:false}):reply({error:"not found"},404);
    }
    if(p==="/commands"&&req.method==="POST"&&who==="owner"){
      let v;try{v=validateCommand(await body(req));}catch{return reply({error:"invalid body"},400);}
      if(!v)return reply({error:"invalid command"},400);
      const payload=JSON.stringify(v.payload),old=await env.DB.prepare("SELECT kind,payload FROM paper_commands WHERE id=?").bind(v.id).first();
      if(old)return old.kind===v.kind&&old.payload===payload?reply({status:"ALREADY_STAGED",executed:false}):reply({error:"id conflict"},409);
      const inserted=await env.DB.prepare("INSERT INTO paper_commands(id,kind,payload) VALUES(?,?,?) ON CONFLICT(id) DO NOTHING").bind(v.id,v.kind,payload).run();
      const saved=await env.DB.prepare("SELECT kind,payload FROM paper_commands WHERE id=?").bind(v.id).first();
      if(!saved||saved.kind!==v.kind||saved.payload!==payload)return reply({error:"id conflict"},409);
      return inserted.meta?.changes===1?reply({status:"STAGED_NOT_EXECUTED",executed:false},202):reply({status:"ALREADY_STAGED",executed:false});
    }
    return reply({error:"not found or not permitted"},404);
  }catch{return reply({error:"service unavailable"},503);}
}};
