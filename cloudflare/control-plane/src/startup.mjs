import {marketTime} from "./watchdog.mjs";
const REPO="ambani5204/codex-india-day-trader";
const API="https://api.github.com/repos/"+REPO;
const SPLIT="cloud-ce-pe-paper-split.yml",LEGACY="cloud-ce-pe-paper.yml";
const GUARD="f9d3820bdd8f5ef47f536bf412c5841611ba0a0c";
const CANARY="cloudflare-startup-canary.yml",CANARY_DATE="2026-12-07";
const PILOT_DATE="2026-12-08";
const headers=token=>({"User-Agent":"Algobani-Startup/1.0","Accept":"application/vnd.github+json","Authorization":"Bearer "+token,"X-GitHub-Api-Version":"2022-11-28"});
async function read(fetcher,url,h){
 const r=await fetcher(url,{headers:h,redirect:"manual",signal:AbortSignal.timeout(10000)});
 if(!r.ok)throw Error("READ_FAILED");
 return r.json();
}
export function eligibleFeed(feed,day){
 return feed&&feed.status==="COMPLETE"&&/^\d{4}-\d{2}-\d{2}$/.test(feed.session_date)&&feed.session_date==="2026-12-07"&&day===PILOT_DATE&&Array.isArray(feed.open_positions)&&feed.open_positions.length===0&&Number.isFinite(Date.parse(feed.generated_at))&&marketTime(Date.parse(feed.generated_at)).day>=feed.session_date&&Date.parse(day)-Date.parse(feed.session_date)<=4*86400000;
}
export function emptyInventory(doc,day){
 if(!doc||!Array.isArray(doc.workflow_runs)||!Number.isSafeInteger(doc.total_count)||doc.total_count!==doc.workflow_runs.length)return false;
 return doc.workflow_runs.every(r=>r.head_branch==="main"&&r.status==="completed"&&Number.isFinite(Date.parse(r.created_at))&&marketTime(Date.parse(r.created_at)).day<day);
}
export async function recoverMissedStart(scheduled,env,fetcher=fetch,now=Date.now()){
 const t=marketTime(now),tick=marketTime(scheduled),token=env.GITHUB_STARTUP_TOKEN;
 if(t.day!==PILOT_DATE||tick.day!==t.day||!t.active||t.minute<555||t.minute>=705||Math.abs(now-scheduled)>900000)return "OUTSIDE_PILOT";
 if(typeof token!=="string"||token.length<30)return "CREDENTIAL_NOT_CONFIGURED";
 const db=env.DB;
 const canary=await db.prepare("SELECT outcome FROM startup_canary_outcomes WHERE test_date=?").bind(CANARY_DATE).first();
 if(canary?.outcome!=="CANARY_ACCEPTED")return "CANARY_NOT_ACCEPTED";
 if(await db.prepare("SELECT market_date FROM startup_claims WHERE market_date=?").bind(t.day).first())return "ALREADY_CLAIMED";
 let ref,feed,lists;
 try{
  const h=headers(token);
  ref=await read(fetcher,API+"/git/ref/heads/main",h);
  if(ref?.object?.sha!==GUARD)return "GUARD_CHANGED";
  const proof=await read(fetcher,API+"/actions/workflows/"+CANARY+"/runs?branch=main&per_page=20",h);
  if(!successfulCanary(proof))return "CANARY_EXECUTION_UNVERIFIED";
  const yesterday=new Date(Date.parse(t.day)-86400000).toISOString().slice(0,10);
  lists=await Promise.all([SPLIT,LEGACY].map(w=>read(fetcher,API+"/actions/workflows/"+w+"/runs?branch=main&per_page=100&created="+encodeURIComponent(">="+yesterday),h)));
  if(!lists.every(d=>emptyInventory(d,t.day)))return "RUN_EXISTS_OR_UNKNOWN";
  feed=await read(fetcher,"https://raw.githubusercontent.com/"+REPO+"/monitor-data/data.json?tick="+scheduled,{"User-Agent":"Algobani-Startup/1.0","Cache-Control":"no-cache"});
  if(!eligibleFeed(feed,t.day))return "PRIOR_FEED_NOT_VERIFIED_FLAT";
 }catch{return "READ_UNCERTAIN";}
 const claim=await db.prepare("INSERT INTO startup_claims(market_date,claimed_at,guard_sha) VALUES(?,?,?) ON CONFLICT(market_date) DO NOTHING").bind(t.day,now,GUARD).run();
 if(claim?.meta?.changes!==1)return "ALREADY_CLAIMED";
 let outcome="DISPATCH_UNCERTAIN",status=null;
 try{
  const r=await fetcher(API+"/actions/workflows/"+SPLIT+"/dispatches",{method:"POST",headers:{...headers(token),"Content-Type":"application/json"},body:JSON.stringify({ref:"main"}),redirect:"manual",signal:AbortSignal.timeout(10000)});
  status=r.status;
  outcome=status===204||status===200?"DISPATCH_ACCEPTED_NOT_EXECUTION": "DISPATCH_REJECTED_OR_UNCERTAIN";
 }catch{}
 await db.prepare("INSERT INTO startup_outcomes(market_date,recorded_at,outcome,http_status) VALUES(?,?,?,?) ON CONFLICT(market_date) DO NOTHING").bind(t.day,Date.now(),outcome,status).run();
 console.log("ALGOBANI_STARTUP",t.day,outcome,status);
 return outcome;
}

export function successfulCanary(doc){
 return Array.isArray(doc?.workflow_runs)&&doc.workflow_runs.some(r=>r.head_branch==="main"&&r.head_sha===GUARD&&r.event==="workflow_dispatch"&&r.status==="completed"&&r.conclusion==="success"&&Number.isFinite(Date.parse(r.created_at))&&marketTime(Date.parse(r.created_at)).day===CANARY_DATE);
}
export async function verifyDispatchCanary(scheduled,env,fetcher=fetch,now=Date.now()){
 const t=marketTime(now),tick=marketTime(scheduled),token=env.GITHUB_STARTUP_TOKEN;
 if(t.day!==CANARY_DATE||tick.day!==t.day||!t.active||Math.abs(now-scheduled)>900000)return "OUTSIDE_CANARY";
 if(typeof token!=="string"||token.length<30)return "CREDENTIAL_NOT_CONFIGURED";
 const db=env.DB;
 if(await db.prepare("SELECT test_date FROM startup_canary_claims WHERE test_date=?").bind(t.day).first())return "CANARY_ALREADY_CLAIMED";
 try{
  const ref=await read(fetcher,API+"/git/ref/heads/main",headers(token));
  if(ref?.object?.sha!==GUARD)return "GUARD_CHANGED";
  const wf=await read(fetcher,API+"/actions/workflows/"+CANARY,headers(token));
  if(wf?.path!==".github/workflows/"+CANARY||wf.state!=="active")return "CANARY_NOT_AVAILABLE";
 }catch{return "CANARY_READ_UNCERTAIN";}
 const claim=await db.prepare("INSERT INTO startup_canary_claims(test_date,claimed_at,guard_sha) VALUES(?,?,?) ON CONFLICT(test_date) DO NOTHING").bind(t.day,now,GUARD).run();
 if(claim?.meta?.changes!==1)return "CANARY_ALREADY_CLAIMED";
 let outcome="CANARY_UNCERTAIN",status=null;
 try{
  const r=await fetcher(API+"/actions/workflows/"+CANARY+"/dispatches",{method:"POST",headers:{...headers(token),"Content-Type":"application/json"},body:JSON.stringify({ref:"main"}),redirect:"manual",signal:AbortSignal.timeout(10000)});
  status=r.status;outcome=status===204||status===200?"CANARY_ACCEPTED":"CANARY_REJECTED_OR_UNCERTAIN";
 }catch{}
 await db.prepare("INSERT INTO startup_canary_outcomes(test_date,recorded_at,outcome,http_status) VALUES(?,?,?,?) ON CONFLICT(test_date) DO NOTHING").bind(t.day,Date.now(),outcome,status).run();
 console.log("ALGOBANI_CANARY",t.day,outcome,status);return outcome;
}
