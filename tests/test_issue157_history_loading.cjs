// Offline synthetic fixtures; executes the app's actual asynchronous loading flow.
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const html=fs.readFileSync('mobile/www/index.html','utf8'),TradeReport=require('../mobile/www/trade-report.js');
function extract(name){const pos=html.indexOf('function '+name+'(');assert.notEqual(pos,-1,name);for(let end=html.indexOf('}',pos);end>=0;end=html.indexOf('}',end+1)){const source=(html.slice(pos-6,pos)==='async '?'async ':'')+html.slice(pos,end+1);try{new vm.Script('('+source+')');return source;}catch{}}throw Error(name);}
function fixture(date,id,net){return {date,report_schema_version:2,report_revision:2,report_scope:{kind:'DAY',date,session_ids:[1]},reconciliation:{status:'RECORDED',reasons:[]},report_day:{net_pnl:net,recorded_net_pnl:net},trade_records:id?[{trade_id:id,source_record_ids:[id],session_id:1,strategy:'S1',symbol:'TEST',status:'CLOSED',identity_status:'IDENTIFIED',realized_pnl_eligible:true,recorded_close:true,net_pnl:net,event_timeline:[],stop_updates:[]}]:[]};}
const dates=['2026-11-27','2026-11-30','2026-12-01','2026-12-02','2026-12-03','2026-12-04','2026-12-07','2026-12-08'];
function app(previous=null){const elements=new Map(),requests=[],cache=new Map(),rendered=[];const ctx={TradeReport,Promise,Date,console,_reset:null,_n:0,_hist:previous,_fg:null,_data:null,_connected:false,_loading:false,_timer:null,_seg:'today',responses:{},document:{getElementById(id){if(!elements.has(id))elements.set(id,{disabled:false,dataset:{k:'0'},classList:{add(){},remove(){}},textContent:'',className:''});return elements.get(id);}},fetchFeed:async name=>{requests.push(name);return ctx.responses[name]??null;},storeCache:(key,value)=>cache.set(key,JSON.parse(JSON.stringify(value))),applyStatus(){},feedAge:()=>Infinity,todayIST:()=> '2026-12-10',effectiveSessionStatus:()=> 'COMPLETE',showSegRefresh:()=>rendered.push(ctx._hist?.days.length||0),renderPerf(){},isMarketHours:()=>false,setTimeout:()=>1,clearTimeout(){}};vm.createContext(ctx);for(const name of ['acceptReset','sameEpoch','isEngineFresh'])vm.runInContext(extract(name),ctx);if(html.includes('function mergeHistorySources('))vm.runInContext(extract('mergeHistorySources'),ctx);vm.runInContext(extract('loadData'),ctx);return {ctx,requests,cache,rendered};}
test('loads eight archived days plus two daily days and refreshes today after history arrives',async()=>{const a=app();a.ctx.responses={'archived_history.json':{days:dates.map(d=>fixture(d,null,0))},'daily_history.json':{days:[fixture('2026-12-09','y',-7),fixture('2026-12-10','t',-11)]}};await a.ctx.loadData();assert.ok(a.requests.includes('archived_history.json'));assert.equal(a.ctx._hist.days.length,10);assert.equal(a.cache.get('daily').days.length,10);assert.equal(a.rendered.at(-1),10);});
test('partial or empty refresh cannot erase cached older days',async()=>{const a=app({days:[...dates.map(d=>fixture(d,null,0)),fixture('2026-12-09','y',-7)]});a.ctx.responses={'archived_history.json':{days:[]},'daily_history.json':{days:[fixture('2026-12-10','t',-11)]}};await a.ctx.loadData();assert.equal(a.ctx._hist.days.length,10);a.ctx._n=0;a.ctx.responses={'daily_history.json':{days:[]}};await a.ctx.loadData();assert.equal(a.ctx._hist.days.length,10);assert.equal(a.ctx._hist.days.find(d=>d.date==='2026-12-09').net_pnl,-7);});
test('same-date cached morning and fresh afternoon keep both IDs without double replay',async()=>{const a=app({days:[fixture('2026-12-10','morning',-20)]});a.ctx.responses={'archived_history.json':{days:[]},'daily_history.json':{days:[fixture('2026-12-10','afternoon',-30)]}};await a.ctx.loadData();let day=a.ctx._hist.days[0];assert.equal(day.records.length,2);assert.equal(day.net_pnl,-50);a.ctx._n=0;await a.ctx.loadData();day=a.ctx._hist.days[0];assert.equal(day.records.length,2);assert.equal(day.net_pnl,-50);});
test('unavailable or invalid history keeps the existing recorded loss',async()=>{const a=app({days:[fixture('2026-12-09','old',-90)]});a.ctx.responses={'daily_history.json':{error:'unavailable'},'archived_history.json':{days:'invalid'}};await a.ctx.loadData();assert.equal(TradeReport.project(a.ctx._hist.days[0]).net_pnl,-90);assert.equal(a.ctx._hist.days.length,1);assert.equal(a.ctx._loading,false);});

const marker={data_epoch:'reset-190',history_start:'2026-12-11T04:30:00Z'};
const current={...marker,status:'NO_SESSION',day:{},session_date:'2026-12-11'};
test('explicit reset clears all financial caches and rejects delayed old history',async()=>{
 const a=app({days:[fixture('2026-12-09','old',-90)]});
 a.ctx._fg={sessions:[fixture('2026-12-09','old',-90)]};a.ctx._data={status:'COMPLETE',day:{}};
 let release;const delayed=new Promise(resolve=>release=resolve);
 a.ctx.fetchFeed=name=>name==='data.json'?Promise.resolve(current):delayed;
 const pending=a.ctx.loadData();await new Promise(resolve=>setImmediate(resolve));
 assert.equal(a.ctx._hist,null);assert.equal(a.ctx._fg,null);
 assert.equal(a.cache.get('daily'),null);assert.equal(a.cache.get('goal'),null);
 assert.equal(a.cache.get('reset').data_epoch,marker.data_epoch);
 release({data_epoch:'old',days:[fixture('2026-12-09','old',-90)],sessions:[fixture('2026-12-09','old',-90)]});
 await pending;assert.equal(a.ctx._hist,null);assert.equal(a.ctx._fg,null);
 assert.equal(a.ctx._data.data_epoch,marker.data_epoch);
});
test('same epoch merges; empty refresh preserves; stale data cannot reverse reset',async()=>{
 const a=app();a.ctx.responses={'data.json':current,'daily_history.json':{...marker,days:[fixture('2026-12-11','new',-5)]},'first_goal_report.json':{...marker,sessions:[]}};
 await a.ctx.loadData();assert.equal(a.ctx._hist.days.length,1);
 a.ctx._n=0;a.ctx.responses={'data.json':current,'daily_history.json':{...marker,days:[]}};
 await a.ctx.loadData();assert.equal(a.ctx._hist.days.length,1);
 a.ctx._n=0;a.ctx.responses={'data.json':{...current,data_epoch:'old',history_start:'2026-12-10T00:00:00Z'},'daily_history.json':{data_epoch:'old',days:[fixture('2026-12-09','old',-90)]}};
 await a.ctx.loadData();assert.equal(a.ctx._data.data_epoch,marker.data_epoch);assert.equal(a.ctx._hist.days.length,1);assert.equal(a.ctx._connected,false);
});
test('marker without valid reset timestamp cannot clear legacy history',async()=>{
 const a=app({days:[fixture('2026-12-09','old',-90)]});a.ctx.responses={'data.json':{status:'COMPLETE',day:{},data_epoch:'partial',history_start:'bad'},'daily_history.json':{days:[]}};
 await a.ctx.loadData();assert.equal(a.ctx._hist.days.length,1);assert.equal(a.ctx._reset,null);
});
test('reset on a non-history polling cycle requests matching history immediately',async()=>{
 const a=app({days:[fixture('2026-12-09','old',-90)]});a.ctx._n=1;
 a.ctx.responses={'data.json':current,'daily_history.json':{...marker,days:[]}};
 await a.ctx.loadData();assert.ok(a.requests.includes('daily_history.json'));assert.equal(a.ctx._hist.days.length,0);
});

test('persistent reset boundary rejects leftover pre-reset caches after restart',()=>{
 const a=app();a.ctx._reset=marker;
 const storage=new Map([['today',{data_epoch:'old',day:{}}],['daily',{days:[fixture('2026-12-09','old',-90)]}],['goal',{sessions:[fixture('2026-12-09','old',-90)]}]]);
 a.ctx.loadCache=key=>storage.get(key);
 const start=html.indexOf('_data=loadCache("today");');
 const end=html.indexOf('// Clear stale cached data',start);
 vm.runInContext(html.slice(start,end),a.ctx);
 for(const name of ['_data','_hist','_fg'])assert.equal(a.ctx[name],null);
 for(const key of ['today','daily','goal'])assert.equal(a.cache.get(key),null);
 // The real storeCache must persist tombstones; leaving the old value is unsafe.
 a.ctx.LS={set:(key,value)=>storage.set(key,value)};
 vm.runInContext(extract('storeCache'),a.ctx);a.ctx.storeCache('daily',null);
 assert.equal(storage.get('algobani.cloudflare.v1.daily'),'null');
});
test('second reset rejects delayed responses from the immediately preceding epoch',async()=>{
 const a=app();a.ctx._reset=marker;a.ctx._hist={...marker,days:[fixture('2026-12-11','previous',-5)]};
 const next={...current,data_epoch:'reset-next',history_start:'2026-12-11T05:00:00Z'};
 a.ctx.responses={'data.json':next,'daily_history.json':{...marker,days:[fixture('2026-12-11','previous',-5)]},'first_goal_report.json':{...marker,sessions:[fixture('2026-12-11','previous',-5)]}};
 await a.ctx.loadData();assert.equal(a.ctx._hist,null);assert.equal(a.ctx._fg,null);assert.equal(a.ctx._data.data_epoch,'reset-next');
});

test('ordinary empty goal refresh does not erase cached session history',async()=>{
 const a=app();a.ctx._fg={sessions:[fixture('2026-12-09','old',-90)]};
 a.ctx.responses={'first_goal_report.json':{sessions:[]}};
 await a.ctx.loadData();assert.equal(a.ctx._fg.sessions.length,1);
});

// CHG0192: execute real async loader and status renderers using a fixed IST clock.
function statusApp(){
 const a=app();
 const fixed=Date.parse('2026-12-10T05:00:00Z');
 a.ctx.Date=class extends Date{constructor(...args){super(...(args.length?args:[fixed]));}static now(){return fixed;}};
 for(const name of ['feedAge','effectiveSessionStatus','isEngineFresh','sessionPresentation','applyStatus','renderSessionStatus'])vm.runInContext(extract(name),a.ctx);
 const badge=a.ctx.document.getElementById('srcBadge');badge.classes=new Set();
 badge.classList={add:x=>badge.classes.add(x),remove:x=>badge.classes.delete(x)};
 a.element=id=>a.ctx.document.getElementById(id);
 return a;
}
function heartbeatFeed(extra={}){return {status:'RUNNING',source:'CLOUDFLARE_D1',session_date:'2026-12-10',day:{trades:0},open_positions:[],engine_activity_verified:true,engine_phase:'WARMING_UP',heartbeat_at:'2026-12-10T04:59:45Z',generated_at:'2026-12-10T05:00:00Z',...extra};}
test('healthy zero-trade warming session is LIVE using heartbeat even when report generation is old',async()=>{
 const a=statusApp();a.ctx.responses={'data.json':heartbeatFeed({generated_at:'2026-12-09T00:00:00Z'})};
 await a.ctx.loadData();a.ctx.renderSessionStatus();
 assert.match(a.element('srcBadge').textContent,/^LIVE/);assert.ok(a.element('srcBadge').classes.has('on'));
 assert.equal(a.element('statusTxt').textContent,'WARMING UP');assert.equal(a.element('ssState').textContent,'WARMING UP');assert.equal(a.element('ssHeartbeat').textContent,'Just now');
 assert.equal(a.ctx._data.day.trades,0);
});
test('healthy scanning with zero trades stays RUNNING without requiring financial activity',async()=>{
 const a=statusApp();a.ctx.responses={'data.json':heartbeatFeed({engine_phase:'SCANNING'})};await a.ctx.loadData();
 assert.match(a.element('srcBadge').textContent,/^LIVE/);assert.equal(a.element('statusTxt').textContent,'RUNNING');
});
test('current empty NO_SESSION is cloud report and NOT STARTED, never globally stale',async()=>{
 const a=statusApp();a.ctx.responses={'data.json':heartbeatFeed({status:'NO_SESSION',engine_activity_verified:false,heartbeat_at:null,engine_phase:'STOPPED'})};
 await a.ctx.loadData();a.ctx.renderSessionStatus();
 assert.match(a.element('srcBadge').textContent,/^CLOUD REPORT/);assert.equal(a.element('statusTxt').textContent,'NOT STARTED');assert.equal(a.element('ssState').textContent,'NOT STARTED');assert.equal(a.element('ssHeartbeat').textContent,'—');assert.ok(!a.element('srcBadge').classes.has('on'));
});
test('cached stale session remains offline despite recent report generation and verification bit',async()=>{
 const a=statusApp();a.ctx._data=heartbeatFeed({heartbeat_at:'2026-12-10T03:00:00Z'});
 await a.ctx.loadData();a.ctx.renderSessionStatus();
 assert.match(a.element('srcBadge').textContent,/^CACHED/);assert.equal(a.element('statusTxt').textContent,'OFFLINE');assert.equal(a.element('ssState').textContent,'OFFLINE');assert.equal(a.element('ssSource').textContent,'Cached Cloudflare report');assert.ok(!a.element('srcBadge').classes.has('on'));
});
test('fresh generated and received timestamps cannot rescue expired, missing or unhealthy engine heartbeat',async()=>{
 for(const extra of [
  {heartbeat_at:'2026-12-10T04:50:00Z'},
  {heartbeat_at:null},
  {heartbeat_at:'invalid'},
  {heartbeat_at:'2026-12-10T05:01:00Z'},
  {engine_activity_verified:false},
  {engine_phase:'DATA_UNAVAILABLE'},
  {engine_phase:'STOPPED'},
 ]){
  const a=statusApp();a.ctx.responses={'data.json':heartbeatFeed({...extra,heartbeat_received_at:'2026-12-10T05:00:00Z'})};await a.ctx.loadData();a.ctx.renderSessionStatus();
  assert.ok(!a.element('srcBadge').classes.has('on'),JSON.stringify(extra));assert.match(a.element('srcBadge').textContent,/^CLOUD REPORT/);
  assert.equal(a.element('statusTxt').textContent,extra.heartbeat_at===null?'UNCONFIRMED':'STALE DATA');
  assert.equal(a.element('ssState').textContent,a.element('statusTxt').textContent);
 }
});
test('ended session and recovery states survive heartbeat status presentation',async()=>{
 for(const extra of [{status:'COMPLETE'},{status:'RECOVERY_REQUIRED'},{status:'COMPLETE',open_positions:[{}]}]){
  const a=statusApp();a.ctx.responses={'data.json':heartbeatFeed(extra)};await a.ctx.loadData();a.ctx.renderSessionStatus();
  const expected=extra.status==='RECOVERY_REQUIRED'||extra.open_positions?'RECOVERY REQUIRED':'ENDED';
  assert.equal(a.element('statusTxt').textContent,expected);assert.equal(a.element('ssState').textContent,expected);assert.ok(!a.element('srcBadge').classes.has('on'));
 }
});
test('APK helper pins CHG0192 version and release notes derive both version fields',()=>{
 const helper=fs.readFileSync('deploy/prepare_monitor_apk.py','utf8'),workflow=fs.readFileSync('.github/workflows/build-apk.yml','utf8');
 assert.match(helper,/VERSION_NAME = "2026\.12\.11\.192"/);assert.match(helper,/VERSION_CODE = 2026121103/);
 assert.ok(workflow.includes('from deploy.prepare_monitor_apk import VERSION_NAME, VERSION_CODE'));
 assert.ok(workflow.includes('--notes "Version ${APK_VERSION}.'));assert.ok(!workflow.includes('Version 2026.12.10.157'));
});

test('all assigned frontend and APK sources are strict UTF-8',()=>{
 for(const name of ['mobile/www/index.html','tests/test_issue157_history_loading.cjs','deploy/prepare_monitor_apk.py','.github/workflows/build-apk.yml']){
  assert.doesNotThrow(()=>new TextDecoder('utf-8',{fatal:true}).decode(fs.readFileSync(name)),name);
 }
});

test('engine heartbeat age 91 seconds is stale even if cached verification is true',async()=>{
 const a=statusApp();a.ctx.responses={'data.json':heartbeatFeed({heartbeat_at:'2026-12-10T04:58:29Z'})};
 await a.ctx.loadData();a.ctx.renderSessionStatus();
 assert.equal(a.ctx.feedAge(a.ctx._data),91);assert.equal(a.ctx.isEngineFresh(a.ctx._data),false);
 assert.ok(!a.element('srcBadge').classes.has('on'));assert.equal(a.element('statusTxt').textContent,'STALE DATA');assert.equal(a.element('ssState').textContent,'STALE DATA');
});
