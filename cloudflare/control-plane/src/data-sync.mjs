import {marketTime} from "./watchdog.mjs";
export const LIVE_CRON="2-57/5 3-12 * * 1-5",ARCHIVE_CRON="17 2-12 * * *";
const BASE="https://raw.githubusercontent.com/ambani5204/codex-india-day-trader/monitor-data/";
const num=v=>typeof v==="number"&&Number.isFinite(v),count=v=>Number.isSafeInteger(v)&&v>=0;
const dayOk=s=>typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
const textOk=s=>typeof s==="string"&&s.length<=160&&!/[<>&"'\x00-\x1f]/.test(s);
const pct=s=>s==="—"||typeof s==="string"&&/^\d{1,3}%$/.test(s)&&parseInt(s)<=100;
const nullable=v=>v===null||num(v);
const hex=b=>Array.from(new Uint8Array(b),n=>n.toString(16).padStart(2,"0")).join("");
async function load(fetcher,name,limit,tick){
 const r=await fetcher(BASE+name+"?tick="+Math.floor(tick/300000),{headers:{"User-Agent":"Algobani-D1-Sync/1.0","Cache-Control":"no-cache"},redirect:"manual",signal:AbortSignal.timeout(15000)});
 if(!r.ok)throw Error("UPSTREAM_HTTP_"+r.status);
 const len=Number(r.headers?.get("content-length")||0);
 if(len>limit)throw Error("SOURCE_TOO_LARGE");
 const bytes=new Uint8Array(await r.arrayBuffer());
 if(!bytes.length||bytes.length>limit)throw Error("SOURCE_SIZE");
 return {bytes,data:JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes))};
}
export function projectIntraday(d,now){
 const t=marketTime(now),stamp=Date.parse(d?.generated_at),age=now-stamp;
 if(d?.source!=="LIVE"||d.session_date!==t.day||!["RUNNING","COMPLETE","NO_SESSION"].includes(d.status)||!Number.isFinite(stamp)||marketTime(stamp).day!==t.day||age< -30000||age>20*60000)return null;
 const k=d.day;
 if(!k||!num(k.net_pnl)||!nullable(k.gross_pnl)||!nullable(k.options_charges)||!count(k.trades)||!count(k.pnl_coverage)||k.pnl_coverage>k.trades||!pct(k.win_rate))return null;
 if(k.gross_pnl!==null&&k.options_charges!==null&&Math.abs(k.gross_pnl-k.options_charges-k.net_pnl)>.02)return null;
 if(!Array.isArray(d.strategies)||d.strategies.length>100||d.strategies.some(s=>!textOk(s.name)||!num(s.pnl)||!count(s.trades)||!pct(s.win)))return null;
 if(!Array.isArray(d.open_positions)||d.open_positions.length>100||!Array.isArray(d.history)||d.history.length>100)return null;
 return {session_date:t.day,generated_at:new Date(stamp).toISOString(),status:d.status,source:"GITHUB_MIRROR",day:{net_pnl:k.net_pnl,gross_pnl:k.gross_pnl,options_charges:k.options_charges,trades:k.trades,pnl_coverage:k.pnl_coverage,win_rate:k.win_rate},strategies:d.strategies.map(s=>({name:s.name,pnl:s.pnl,trades:s.trades,win:s.win})),open_position_count:d.open_positions.length,visible_closed_rows:d.history.length};
}
export async function syncIntraday(tick,db,fetcher=fetch,now=Date.now()){
 if(Math.abs(now-tick)>900000)return "STALE_TICK";
 const {bytes,data}=await load(fetcher,"data.json",200000,tick);
 const p=projectIntraday(data,now);if(!p)return "FEED_UNVERIFIED_OR_STALE";
 const digest=hex(await crypto.subtle.digest("SHA-256",bytes)),payload=JSON.stringify(p),stamp=Date.parse(p.generated_at);
 const q=await db.prepare("INSERT INTO intraday_snapshots(session_date,generated_at,observed_at,source_sha256,report) VALUES(?,?,?,?,?) ON CONFLICT(session_date,generated_at) DO NOTHING").bind(p.session_date,stamp,now,digest,payload).run();
 const r=await db.prepare("SELECT report,source_sha256 FROM intraday_snapshots WHERE session_date=? AND generated_at=?").bind(p.session_date,stamp).first();
 if(!r||r.report!==payload||r.source_sha256!==digest)throw Error("INTRADAY_CONFLICT");
 console.log("INTRADAY_SYNC_VERIFIED",p.session_date,p.status,p.day.trades);return q.meta?.changes===1?"INSERTED":"REPLAY";
}
function canonical(value){
 if(Array.isArray(value))return value.map(canonical);
 if(value&&typeof value==="object")return Object.fromEntries(Object.keys(value).sort().map(k=>[k,canonical(value[k])]));
 return value;
}
function semantic(r){const {source_sha,...rest}=r;return JSON.stringify(canonical(rest));}
export async function syncArchive(tick,db,validator,fetcher=fetch,now=Date.now()){
 if(Math.abs(now-tick)>900000)return "STALE_TICK";
 const {bytes,data}=await load(fetcher,"archived_history.json",500000,tick);
 if(!Array.isArray(data?.days)||!data.days.length||data.days.length>366)throw Error("ARCHIVE_COUNT");
 const head=new TextEncoder().encode("blob "+bytes.length+"\0"),blob=new Uint8Array(head.length+bytes.length);blob.set(head);blob.set(bytes,head.length);
 const sha=hex(await crypto.subtle.digest("SHA-1",blob)),today=marketTime(now).day;
 const rows=new Map();
 for(const d of data.days){
  if(!dayOk(d.date)||d.date>=today||rows.has(d.date)||!Array.isArray(d.strategies)||!Array.isArray(d.unresolved_positions)||d.opened_trades!==d.trades+d.unresolved_positions.length)throw Error("ARCHIVE_DATE_OR_COUNT");
  const p=validator({...d,source_sha:sha});
  if(!p||p.trades!==d.trades||p.wins!==d.wins||p.losses!==d.losses||p.gross_profit!==d.gross_profit||p.gross_loss!==d.gross_loss||p.strategies.length!==d.strategies.length)throw Error("ARCHIVE_RECONCILIATION");
  const by=new Map(d.strategies.map(s=>[s.name,s]));
  if(by.size!==d.strategies.length||p.strategies.some(s=>{const x=by.get(s.name);return !x||s.trades!==x.trades||s.wins!==x.wins||Math.abs(s.pnl-x.pnl)>.011;}))throw Error("ARCHIVE_STRATEGY");
  rows.set(d.date,p);
 }
 const before=(await db.prepare("SELECT session_date,report FROM daily_snapshots ORDER BY session_date").all()).results,seen=new Set();
 for(const r of before){if(seen.has(r.session_date)||!rows.has(r.session_date)||semantic(JSON.parse(r.report))!==semantic(rows.get(r.session_date)))throw Error("ARCHIVE_EXISTING_CONFLICT");seen.add(r.session_date);}
 const missing=[...rows.values()].filter(r=>!seen.has(r.date));
 if(missing.length>20)throw Error("ARCHIVE_BATCH_LIMIT");
 for(const p of missing){
  await db.prepare("INSERT INTO daily_snapshots(session_date,source_sha,report) SELECT ?,?,? WHERE NOT EXISTS (SELECT 1 FROM daily_snapshots WHERE session_date=?)").bind(p.date,sha,JSON.stringify(p),p.date).run();
  const r=await db.prepare("SELECT report FROM daily_snapshots WHERE session_date=?").bind(p.date).first();
  if(!r||semantic(JSON.parse(r.report))!==semantic(p))throw Error("ARCHIVE_READBACK");
 }
 console.log("ARCHIVE_SYNC_VERIFIED",rows.size,missing.length);return missing.length;
}
