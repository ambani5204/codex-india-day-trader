// Independent read-only market watchdog. It never launches a runner or makes a trade.
const REPO="ambani5204/codex-india-day-trader";
const API="https://api.github.com/repos/"+REPO+"/actions/workflows/cloud-ce-pe-paper-split.yml/runs";
const FEED="https://raw.githubusercontent.com/"+REPO+"/monitor-data/data.json";
export function marketTime(ms){
 const local=new Date(ms+19800000),day=local.toISOString().slice(0,10),minute=local.getUTCHours()*60+local.getUTCMinutes();
 return {day,weekday:local.getUTCDay(),minute,active:local.getUTCDay()>0&&local.getUTCDay()<6&&minute>=555&&minute<935};
}
export function classify(now,runs,feed){
 const t=marketTime(now);
 if(!t.active)return {status:"OUTSIDE_WINDOW",workflow_status:null,feed_date:null,feed_age_seconds:null};
 const today=Array.isArray(runs)?runs.filter(r=>Number.isFinite(Date.parse(r.created_at))&&marketTime(Date.parse(r.created_at)).day===t.day):null;
 const active=today?.find(r=>["in_progress","queued","waiting","requested","pending"].includes(r.status));
 const last=today?.[0];
 const age=feed&&Number.isFinite(Date.parse(feed.generated_at))?Math.floor((now-Date.parse(feed.generated_at))/1000):null;
 const feedDate=typeof feed?.session_date==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(feed.session_date)?feed.session_date:null;
 const fresh=feedDate===t.day&&age!==null&&age>=-30&&age<=600;
 let status;
 if(today===null)status="WORKFLOW_UNKNOWN";
 else if(!today.length)status="NO_WORKFLOW_OBSERVED";
 else if(active)status=fresh&&feed.status==="RUNNING"?"RUN_OBSERVED_FEED_FRESH":"RUN_OBSERVED_FEED_STALE_OR_UNCONFIRMED";
 else status="NO_ACTIVE_WORKFLOW_OBSERVED";
 const workflow_status=active?.status??last?.status??null;
 return {status,workflow_status,feed_date:feedDate,feed_age_seconds:age};
}
async function getJson(fetcher,url,token){
 try{
  const r=await fetcher(url,{headers:{"User-Agent":"Algobani-Cloudflare-Watchdog/1.0","Accept":"application/json","Cache-Control":"no-cache",...(url.startsWith(API+"?")&&typeof token==="string"&&token.length>=30?{"Authorization":"Bearer "+token}:{})},redirect:"manual",signal:AbortSignal.timeout(10000)});
  if(!r.ok){console.log("WATCHDOG_UPSTREAM_HTTP",url.startsWith(API)?"WORKFLOW":"FEED",r.status);return null;}
  return await r.json();
 }catch(e){console.log("WATCHDOG_UPSTREAM_ERROR",url.startsWith(API)?"WORKFLOW":"FEED",e?.name??"Error");return null;}
}
export async function observeMarket(scheduled,db,fetcher=fetch,now=Date.now(),token){
 const t=marketTime(now),tick=marketTime(scheduled);
 if(!t.active||!tick.active||tick.day!==t.day||Math.abs(now-scheduled)>900000)return;
 const [runs,feed]=await Promise.all([getJson(fetcher,API+"?per_page=10&created="+t.day,token),getJson(fetcher,FEED+"?tick="+Math.floor(scheduled/300000))]);
 const v=classify(now,runs?.workflow_runs??null,feed);
 await db.prepare("INSERT INTO scheduler_observations(scheduled_at,observed_at,market_date,status,workflow_status,feed_date,feed_age_seconds) VALUES(?,?,?,?,?,?,?) ON CONFLICT(scheduled_at) DO NOTHING").bind(scheduled,now,t.day,v.status,v.workflow_status,v.feed_date,v.feed_age_seconds).run();
 console.log("ALGOBANI_WATCHDOG",t.day,v.status);
}
