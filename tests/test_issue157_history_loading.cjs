// Offline synthetic fixtures; executes the app's actual asynchronous loading flow.
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const html=fs.readFileSync('mobile/www/index.html','utf8'),TradeReport=require('../mobile/www/trade-report.js');
function extract(name){const pos=html.indexOf('function '+name+'(');assert.notEqual(pos,-1,name);for(let end=html.indexOf('}',pos);end>=0;end=html.indexOf('}',end+1)){const source=(html.slice(pos-6,pos)==='async '?'async ':'')+html.slice(pos,end+1);try{new vm.Script('('+source+')');return source;}catch{}}throw Error(name);}
function fixture(date,id,net){return {date,report_schema_version:2,report_revision:2,report_scope:{kind:'DAY',date,session_ids:[1]},reconciliation:{status:'RECORDED',reasons:[]},report_day:{net_pnl:net,recorded_net_pnl:net},trade_records:id?[{trade_id:id,source_record_ids:[id],session_id:1,strategy:'S1',symbol:'TEST',status:'CLOSED',identity_status:'IDENTIFIED',realized_pnl_eligible:true,recorded_close:true,net_pnl:net,event_timeline:[],stop_updates:[]}]:[]};}
const dates=['2026-11-27','2026-11-30','2026-12-01','2026-12-02','2026-12-03','2026-12-04','2026-12-07','2026-12-08'];
function app(previous=null){const elements=new Map(),requests=[],cache=new Map(),rendered=[];const ctx={TradeReport,Promise,Date,console,_reset:null,_n:0,_hist:previous,_fg:null,_data:null,_connected:false,_loading:false,_timer:null,_seg:'today',responses:{},document:{getElementById(id){if(!elements.has(id))elements.set(id,{disabled:false,dataset:{k:'0'},classList:{add(){},remove(){}},textContent:'',className:''});return elements.get(id);}},fetchFeed:async name=>{requests.push(name);return ctx.responses[name]??null;},storeCache:(key,value)=>cache.set(key,JSON.parse(JSON.stringify(value))),applyStatus(){},feedAge:()=>Infinity,todayIST:()=> '2026-12-10',effectiveSessionStatus:()=> 'COMPLETE',showSegRefresh:()=>rendered.push(ctx._hist?.days.length||0),renderPerf(){},isMarketHours:()=>false,setTimeout:()=>1,clearTimeout(){}};vm.createContext(ctx);for(const name of ['acceptReset','sameEpoch'])vm.runInContext(extract(name),ctx);if(html.includes('function mergeHistorySources('))vm.runInContext(extract('mergeHistorySources'),ctx);vm.runInContext(extract('loadData'),ctx);return {ctx,requests,cache,rendered};}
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
