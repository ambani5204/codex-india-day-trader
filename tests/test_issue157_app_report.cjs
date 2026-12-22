// Synthetic, offline app/report tests. No real trades or profitability claims.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const root = path.resolve(__dirname, '..');
const html = fs.readFileSync(path.join(root,'mobile/www/index.html'),'utf8');
const helperPath = path.join(root,'mobile/www/trade-report.js');
const report = fs.existsSync(helperPath) ? require(helperPath) : null;
function extract(name){
 const start=html.indexOf('function '+name+'('); assert.notEqual(start,-1,name);
 for(let end=html.indexOf('}',start);end>=0;end=html.indexOf('}',end+1)){
  const source=html.slice(start,end+1);
  try{new vm.Script('('+source+')'); return source;}catch{}
 }
 throw Error('Cannot extract '+name);
}
function app(){
 const elements=new Map();
 const element=()=>({textContent:'',innerHTML:'',className:'',style:{},children:[],replaceChildren(){this.children=[];},appendChild(x){this.children.push(x);}});
 const ctx={TradeReport:report,console,Date,Intl,Map,Number,Math,_hist:null,_fg:null,_data:null,_seg:'perf',_todayTrades:[],days:[],IST:'Asia/Kolkata',LOTS:{TEST:1},
  todayIST:()=> '2026-12-10',histDays:()=>ctx._hist?.days||null,daysInRange:()=>ctx.days,
  rangeDates:()=>['2026-12-10','2026-12-10'],rangeText:()=> 'Synthetic range',
  money:n=>n===null?'—':String(n),cls:n=>n<0?'neg':'flat',stratShort:n=>n,fmtDayShort:n=>n,compactSym:n=>n,
  _openPos:[],_showTV:()=>{},_cell:()=>'',lotLabel:()=>'',prem:n=>String(n),effectiveSessionStatus:()=> 'RUNNING',updateXlsBtn:()=>{},document:{getElementById(id){if(!elements.has(id))elements.set(id,element());return elements.get(id);},createElement:element},
  // Charts are SVG presentation over the same projected days the tables use;
  // the amount assertions below cover the numbers, so the renderer is stubbed.
  Chart:{equity(){},daily(){},strategies(){}},
  XLSX:{utils:{book_new:()=>({sheets:[]}),aoa_to_sheet:rows=>({rows,'!ref':'A1:T20'}),book_append_sheet:(wb,sheet,name)=>wb.sheets.push({name,...sheet})}}};
 vm.createContext(ctx);
 for(const name of ['istTime','allDays','todayReport','computeKPIs','lotsNum','rangeTradeRows','unresolvedRows','rangeCoverage','buildWorkbook','renderStrat','renderKPIs','renderRangeTrades','updateSummary','todayTradeRows','openPosDetail','_esc','_tlTime','_stopRejected','_stopWhy','_renderStops','_renderEvents','appendTradeTimeline'])vm.runInContext(extract(name),ctx);
 vm.runInContext(html.match(/^const TRADE_COLUMNS=.*$/m)[0],ctx);
 return {ctx,e:id=>ctx.document.getElementById(id)};
}
const row=(net=-10,status='CLOSED')=>['10:00','S1','TEST',100,90,'SL',net,'09:50',1,status];
const trade=(id,net=-10,extra={})=>({trade_id:id,source_record_ids:['src-'+id],session_id:'s',engine_instance_id:'e',strategy:'S1',market:'NIFTY',symbol:'TEST',status:'CLOSED',identity_status:'IDENTIFIED',entry_price:100,exit_price:90,quantity:1,entry_at:'2026-12-10T09:50:00+05:30',exit_at:'2026-12-10T10:00:00+05:30',net_pnl:net,realized_pnl_eligible:true,...extra});
const canonical=(revision,records,extra={})=>({date:'2026-12-10',report_schema_version:2,report_revision:revision,report_scope:{kind:'DAY',date:'2026-12-10',session_ids:['s']},trade_records:records,reconciliation:{status:'RECORDED',reasons:[]},...extra});
function p(x){assert.ok(report,'shared reporting helper is required');return report.project(x);}

test('unknown P&L remains null; explicit zero stays numeric',()=>{
 const {ctx}=app();
 assert.equal(ctx.computeKPIs([{date:'2026-12-10',trades:1,net_pnl:null}]).net,null);
 assert.equal(ctx.computeKPIs([{date:'2026-12-10',trades:0,net_pnl:0}]).net,0);
});
test('higher revision never drops B and conflicting correction for A is quarantined',()=>{
 const {ctx}=app();ctx._hist={days:[canonical(1,[trade('a',-100),trade('b',-100)])]};
 ctx._data={session_date:'2026-12-10',...canonical(2,[trade('a',-10)])};
 const d=ctx.allDays()[0];assert.equal(d.records.length,2);assert.equal(d.records.find(r=>r.trade_id==='a').status,'RECOVERY_REQUIRED');
 assert.equal(d.records.find(r=>r.trade_id==='b').net_pnl,-100);assert.equal(d.net_pnl,-100);assert.equal(d.partial,true);
});

test('legacy negative total and missing identities remain visible and unreconciled',()=>{
 const d=p({date:'2026-12-10',trades:1,net_pnl:-40,trades_detail:[row(-40)]});
 assert.equal(d.net_pnl,-40);assert.match(report.notice([d]),/reconcil/i);
 assert.equal(d.records[0].identity_status,'MISSING');
});
test('today overlay preserves both archived uncertainty and live unresolved positions',()=>{
 const {ctx}=app();ctx._hist={days:[{date:'2026-12-10',trades:1,net_pnl:-10,trades_detail:[row()],unresolved_positions:[{symbol:'OLD',entry:100,qty:1}]}]};
 ctx._data={session_date:'2026-12-10',status:'RECOVERY_REQUIRED',day:{trades:1,net_pnl:-10},history:[row()],open_positions:[{symbol:'NEW',entry:100,qty:1}]};
 const d=ctx.allDays()[0];assert.equal(d.unresolved_positions.length,2);assert.match(report.notice([d]),/reconcil/i);
});
test('shared signal never collapses different execution IDs or sessions',()=>{
 const d=p(canonical(1,[trade('a',-10,{signal_id:'sig',session_id:'s1'}),trade('b',-20,{signal_id:'sig',session_id:'s2'})]));
 assert.equal(d.trades,2);assert.equal(d.net_pnl,-30);assert.equal(d.records.length,2);
});
test('day and session snapshots are not added together',()=>{
 const {ctx}=app();ctx._hist={days:[canonical(1,[trade('a',-10)])]};
 ctx._data={session_date:'2026-12-10',...canonical(9,[trade('b',-99)],{report_scope:{kind:'SESSION',date:'2026-12-10',session_ids:['other']}})};
 const days=ctx.allDays();assert.equal(days.length,1);assert.equal(days[0].net_pnl,-10);assert.match(report.notice(days),/scope|session/i);
 assert.equal(days[0].separate_reports.length,1);assert.equal(days[0].partial,true);
});
test('equal revision conflicting snapshots retain warning and recorded alternatives',()=>{
 const {ctx}=app();ctx._hist={days:[canonical(1,[trade('a',-10)])]};
 ctx._data={session_date:'2026-12-10',...canonical(1,[trade('a',-90)])};
 const days=ctx.allDays();assert.match(report.notice(days),/conflict/i);assert.equal(days[0].separate_reports.length,1);assert.equal(days[0].records[0].status,'RECOVERY_REQUIRED');assert.equal(days[0].net_pnl,null);
});
test('conflicting and ineligible records stay visible without fabricated realized totals',()=>{
 const d=p(canonical(1,[trade('a',-50,{identity_status:'CONFLICT',realized_pnl_eligible:false})],{day:{net_pnl:null,recorded_net_pnl:-50},reconciliation:{status:'CONFLICT',reasons:['identity conflict']}}));
 assert.equal(d.records[0].net_pnl,-50);assert.equal(d.net_pnl,-50);assert.match(report.notice([d]),/conflict/i);
 assert.equal(report.metrics([d]).haveWL,false);
});
test('partial known subtotal retains real losses and leaves distribution unknown',()=>{
 const d=p({date:'2026-12-10',trades:2,net_pnl:null,trades_detail:[row(-25),row(null)]});
 const k=report.metrics([d]);assert.equal(k.net,-25);assert.equal(k.haveWL,false);assert.equal(k.maxDD,null);assert.match(report.notice([d]),/partial/i);
});
test('screen strategy table and workbook share amounts and uncertainty',()=>{
 const {ctx,e}=app();ctx.days=[p({date:'2026-12-10',trades:2,net_pnl:null,trades_detail:[row(-25),row(null)]})];
 ctx.renderStrat();ctx.renderKPIs();ctx.renderRangeTrades();ctx.updateSummary();
 assert.match(e('stratBody').innerHTML,/[−-].*25/);assert.match(e('stratNote').textContent,/partial|reconcil/i);
 assert.match(e('kpiNote').textContent,/partial|reconcil/i);assert.equal(e('sumPnl').textContent,report.money(-25));
 const result=ctx.buildWorkbook(),overview=result.wb.sheets[0].rows,detail=result.wb.sheets[1].rows;
 assert.equal(overview.find(r=>r[0]==='Recorded net P&L')[1],-25);
 assert.ok(overview.some(r=>r.some(x=>typeof x==='string'&&/reconcil/i.test(x))));
 assert.equal(detail.length,3);assert.equal(detail[1][11],-25);assert.equal(detail[2][11],'');
 assert.ok(detail[0].includes('Trade ID'));assert.doesNotMatch(JSON.stringify(overview),/Verified closed rows|Reconciled count/);
});
test('unknown screen and workbook amounts are blank, not zero',()=>{
 const {ctx,e}=app();ctx.days=[p({date:'2026-12-10',trades:1,net_pnl:null,trades_detail:[row(null)]})];
 ctx.renderStrat();ctx.renderKPIs();ctx.updateSummary();
 assert.equal(e('sumPnl').textContent,'—');assert.doesNotMatch(e('stratBody').innerHTML,/₹0/);
 assert.equal(ctx.buildWorkbook().wb.sheets[0].rows.find(r=>r[0]==='Recorded net P&L')[1],'');
});
test('unrecognized legacy status is recovery, not silently closed',()=>{
 const {ctx,e}=app();ctx.days=[p({date:'2026-12-10',trades:1,net_pnl:-8,trades_detail:[row(-8,'CONFLICT')]})];
 ctx.renderRangeTrades();assert.equal(ctx.rangeTradeRows().length,0);assert.equal(ctx.unresolvedRows().length,1);
 assert.ok(e('rangeTradesBody').children.length);assert.match(report.notice(ctx.days),/reconcil/i);
});
test('compatible explicit close advances recovery for the same ID without stale positions',()=>{
 const {ctx}=app();ctx._hist={days:[canonical(1,[trade('a',null,{status:'RECOVERY_REQUIRED'})])]};
 ctx._data={session_date:'2026-12-10',...canonical(2,[trade('a',-12)])};
 const d=ctx.allDays()[0];assert.equal(d.unresolved_positions.length,0);assert.equal(d.net_pnl,-12);
});
test('invalid numeric values and invalid revisions never establish canonical replacement',()=>{
 const d=p({date:'2026-12-10',trades:1,net_pnl:'-99',trades_detail:[row(NaN)]});assert.equal(d.net_pnl,null);
 const {ctx}=app();ctx._hist={days:[canonical(3,[trade('a',-20)])]};ctx._data={session_date:'2026-12-10',...canonical(-1,[trade('a',0)])};
 assert.equal(ctx.allDays()[0].net_pnl,-20);
});

test('one explicit trade ID keeps trailing timeline without extra trades or fees',()=>{
 const opening=trade('same',null,{status:'OPEN',exit_at:null,exit_price:null,charges:null,stop_updates:[{new_sl:80}],event_timeline:[{event:'OPEN'}]});
 const closing=trade('same',-15,{charges:5,stop_updates:[{new_sl:80},{new_sl:90}],event_timeline:[{event:'OPEN'},{event:'SL_UPDATE'},{event:'CLOSE'}]});
 const d=p(canonical(1,[opening,closing,{...closing}]));
 assert.equal(d.records.length,1);assert.equal(d.trades,1);assert.equal(d.net_pnl,-15);assert.equal(d.records[0].charges,5);
 assert.equal(d.records[0].stop_updates.length,2);assert.equal(d.records[0].event_timeline.length,3);
 const {ctx}=app();ctx.days=[d];const rows=ctx.buildWorkbook().wb.sheets[1].rows;
 assert.equal(rows.length,2);assert.equal(rows[1][rows[0].indexOf('Charges')],5);assert.equal(rows[1][12],'same');assert.equal(rows[1][13],'s');assert.ok(rows[0].includes('Stop updates'));assert.ok(rows[0].includes('Event timeline'));
});
test('conflicting closes for same ID stay one recovery row with alternatives',()=>{
 const d=p(canonical(1,[trade('same',-15),trade('same',-99)]));
 assert.equal(d.records.length,1);assert.equal(d.records[0].status,'RECOVERY_REQUIRED');assert.equal(d.records[0].net_pnl,null);
 assert.equal(d.records[0].identity_status,'CONFLICT');assert.equal(d.records[0].conflicting_records.length,2);
 assert.match(report.notice([d]),/conflict/i);
 const {ctx}=app();ctx.days=[d];const rows=ctx.buildWorkbook().wb.sheets[1].rows;
 assert.equal(rows.length,2);assert.match(JSON.stringify(rows),/-99/);assert.match(JSON.stringify(rows),/-15/);
});

test('canonical overlay cannot silently retire unidentified legacy recovery positions',()=>{
 const {ctx}=app();ctx._hist={days:[{date:'2026-12-10',trades:0,net_pnl:0,unresolved_positions:[{symbol:'OLD',entry:100,qty:1}]}]};
 ctx._data={session_date:'2026-12-10',...canonical(2,[trade('new',-10)])};
 const d=ctx.allDays()[0];assert.equal(d.unresolved_positions.length,1);assert.equal(d.records.length,2);assert.match(report.notice([d]),/reconcil/i);
});

test('actual XLSX round trip preserves losses, unknown blanks, IDs and timelines',()=>{
 const {ctx}=app();ctx.XLSX=require(path.join(root,'mobile/www/vendor/xlsx.full.min.js'));
 ctx.days=[p(canonical(1,[trade('loss',-25,{stop_updates:[{new_sl:95}],event_timeline:[{event:'CLOSE'}]}),trade('unknown',null)]))];
 const {wb}=ctx.buildWorkbook();const roundtrip=ctx.XLSX.read(ctx.XLSX.write(wb,{type:'buffer',bookType:'xlsx'}),{type:'buffer'});
 const overview=ctx.XLSX.utils.sheet_to_json(roundtrip.Sheets['Overall Performance'],{header:1,defval:''});
 const detail=ctx.XLSX.utils.sheet_to_json(roundtrip.Sheets['Trade Details'],{header:1,defval:''});
 assert.equal(overview.find(r=>r[0]==='Recorded net P&L')[1],-25);
 assert.equal(detail[1][11],-25);assert.equal(detail[2][11],'');assert.equal(detail[1][12],'loss');assert.equal(detail[1][13],'s');
 assert.match(detail[1][18],/new_sl/);assert.match(detail[1][19],/CLOSE/);
});
test('per-record recovery keeps manual exit disabled even if overall feed says running',()=>{
 const {ctx,e}=app();ctx._data={status:'RUNNING'};ctx._openPos=[{status:'RECOVERY_REQUIRED',identity_status:'CONFLICT',symbol:'TEST',strategy:'S1'}];
 ctx.openPosDetail(0);const row=e('tvBody').children.at(-1);assert.equal(row.children.at(-1).disabled,true);
});
test('known IDs in legacy detail extension still have one visible execution',()=>{
 const left=[...row(-15),'same','s','e',[],[]],right=[...left];
 const d=p({date:'2026-12-10',trades:2,net_pnl:-15,trades_detail:[left,right]});
 assert.equal(d.records.length,1);assert.equal(d.trades,1);assert.equal(d.net_pnl,-15);
});

test('replayed close with false eligibility cannot upgrade to eligible by input order',()=>{
 for(const records of [[trade('same',-10),trade('same',-10,{realized_pnl_eligible:false})],[trade('same',-10,{realized_pnl_eligible:false}),trade('same',-10)]]){
  const d=p(canonical(1,records));assert.equal(d.records.length,1);assert.equal(d.records[0].realized_pnl_eligible,false);assert.equal(report.metrics([d]).haveWL,false);
 }
});

test('morning A and partial higher-revision afternoon B union once and repeat stably',()=>{
 const morning=canonical(1,[trade('morning',-20)],{day:{net_pnl:-20,recorded_net_pnl:-20}});
 const afternoon=canonical(2,[trade('afternoon',-30)],{day:{net_pnl:-30,recorded_net_pnl:-30}});
 for(const snapshots of [[morning,afternoon],[afternoon,morning],[morning,afternoon,JSON.parse(JSON.stringify(afternoon))]]){
  const [d]=report.selectDays(snapshots);assert.equal(d.records.length,2);assert.equal(d.trades,2);assert.equal(d.net_pnl,-50);assert.equal(d.recorded_net_pnl,-50);
  assert.deepEqual(d.records.map(r=>r.trade_id).sort(),['afternoon','morning']);
  const {ctx}=app();ctx.days=[d];assert.equal(ctx.buildWorkbook().wb.sheets[1].rows.length,3);
 }
});
test('cross-snapshot same-ID OPEN to CLOSE retains one timeline and charges once',()=>{
 const opening=trade('same',null,{status:'OPEN',exit_at:null,exit_price:null,charges:null,realized_pnl_eligible:false,current_stop_loss:80,event_timeline:[{action:'OPEN',at:'2026-12-10T09:50:00+05:30',source_record_id:'open'}]});
 const close=trade('same',-15,{charges:5,event_timeline:[{action:'CLOSE',at:'2026-12-10T10:00:00+05:30',source_record_id:'close'}]});
 for(const snapshots of [[canonical(1,[opening]),canonical(2,[close])],[canonical(2,[close]),canonical(1,[opening])]]){
  const [d]=report.selectDays(snapshots);assert.equal(d.records.length,1);assert.equal(d.records[0].status,'CLOSED');assert.equal(d.net_pnl,-15);assert.equal(d.records[0].charges,5);assert.equal(d.records[0].event_timeline.length,2);
 }
});
test('same-ID stop snapshots union without stop or timeline regression on replay',()=>{
 const base=trade('same',null,{status:'OPEN',exit_price:null,exit_at:null,realized_pnl_eligible:false});
 const first={...base,current_stop_loss:90,stop_updates:[{at:'2026-12-10T09:55:00+05:30',old_sl:80,new_sl:90,source_record_id:'stop-1'}]};
 const next={...base,current_stop_loss:110,stop_updates:[{at:'2026-12-10T09:58:00+05:30',old_sl:90,new_sl:110,source_record_id:'stop-2'}]};
 for(const snapshots of [[canonical(1,[first]),canonical(2,[next]),canonical(3,[first])],[canonical(2,[next]),canonical(1,[first])]]){
  const [d]=report.selectDays(snapshots);assert.equal(d.records.length,1);assert.equal(d.records[0].current_stop_loss,110);assert.equal(d.records[0].stop_updates.length,2);
  assert.deepEqual(d.records[0].stop_updates.map(r=>r.new_sl),[90,110]);
 }
});
test('unknown canonical close stays partial even with finite producer subtotal',()=>{
 const morning=canonical(1,[trade('known',-25)]),later=canonical(2,[trade('unknown',null)],{day:{net_pnl:null,recorded_net_pnl:0}});
 const [d]=report.selectDays([morning,later]);assert.equal(d.records.length,2);assert.equal(d.net_pnl,-25);assert.equal(d.partial,true);assert.equal(report.metrics([d]).maxDD,null);assert.equal(report.metrics([d]).haveWL,false);
});
test('missing-ID observations remain visible and exact snapshot replay is stable',()=>{
 const unknown=trade(null,-7,{source_record_ids:[],identity_status:'MISSING',realized_pnl_eligible:false});
 const first=canonical(1,[unknown,{...unknown}]),next=canonical(2,[trade('known',-20)]);
 const [d]=report.selectDays([first,next,JSON.parse(JSON.stringify(first))]);
 assert.equal(d.records.length,3);assert.equal(d.records.filter(r=>!r.trade_id).length,2);assert.match(report.notice([d]),/identity|legacy/i);
});
test('legacy unidentified closed evidence survives canonical overlay without adding its total twice',()=>{
 const legacy={date:'2026-12-10',trades:1,net_pnl:-30,trades_detail:[row(-30)]};
 const [d]=report.selectDays([legacy,canonical(2,[trade('known',-20)])]);
 assert.equal(d.records.some(r=>!r.trade_id)||d.separate_reports.some(r=>r.records.some(t=>!t.trade_id)),true);
 assert.match(report.notice([d]),/legacy|identity/i);assert.equal(d.net_pnl,-20);
});

test('quarantined same-ID close conflict stays quarantined on repeated later snapshots',()=>{
 const a=canonical(1,[trade('same',-15)]),b=canonical(2,[trade('same',-99)]);
 const [d]=report.selectDays([a,b,JSON.parse(JSON.stringify(a)),canonical(3,[trade('same',-15)])]);
 assert.equal(d.records.length,1);assert.equal(d.records[0].status,'RECOVERY_REQUIRED');assert.equal(d.records[0].net_pnl,null);assert.equal(d.net_pnl,null);
 assert.equal(d.records[0].conflicting_records.length,2);
});
test('canonical report_day overrides legacy day zero including unknown-to-zero conflicts',()=>{
 const d=p(canonical(1,[trade('unknown',null)],{day:{net_pnl:0,recorded_net_pnl:0},report_day:{net_pnl:null,recorded_net_pnl:null}}));
 assert.equal(d.net_pnl,null);assert.equal(d.partial,true);
 const [u]=report.selectDays([canonical(1,[trade('morning',-25)]),canonical(2,[trade('unknown',null)],{day:{net_pnl:0},report_day:{net_pnl:null,recorded_net_pnl:0}})]);
 assert.equal(u.records.length,2);assert.equal(u.net_pnl,-25);assert.equal(u.partial,true);
});
test('today summary and today export use the same morning/afternoon union as range export',()=>{
 const {ctx,e}=app();ctx._seg='today';ctx._hist={days:[canonical(1,[trade('morning',-20)])]};
 ctx._data={session_date:'2026-12-10',...canonical(2,[trade('afternoon',-30)])};
 ctx.updateSummary();assert.equal(e('sumPnl').textContent,report.money(-50));assert.equal(ctx.todayTradeRows().length,2);
 assert.deepEqual(Array.from(ctx.todayTradeRows(),r=>r[12]).sort(),['afternoon','morning']);
});

test('aggregate-only legacy loss evidence remains separate when canonical detail arrives',()=>{
 const legacy={date:'2026-12-10',trades:1,net_pnl:-70};
 const [d]=report.selectDays([legacy,canonical(2,[trade('afternoon',-20)])]);
 assert.equal(d.net_pnl,-20);assert.equal(d.separate_reports.length,1);assert.equal(d.separate_reports[0].net_pnl,-70);assert.equal(d.partial,true);
});

test('union currency subtotal preserves paise exactly without binary floating residue',()=>{
 const a=canonical(1,[trade('a',-0.1)]),b=canonical(2,[trade('b',-0.2)]);
 const [d]=report.selectDays([a,b,JSON.parse(JSON.stringify(a))]);
 assert.equal(d.net_pnl,-0.3);assert.equal(d.recorded_net_pnl,-0.3);
});

// CHG0178: independent source views are evidence, not additive financial books.
const recoveryClose=(refs=[])=>trade(null,-7,{source_record_ids:refs,status:'RECOVERY_REQUIRED',recorded_close:true,identity_status:'MISSING',realized_pnl_eligible:false});
const sourceView=(revision,records,total)=>canonical(revision,records,{report_day:{net_pnl:total,recorded_net_pnl:total},reconciliation:{status:'REQUIRED',reasons:['MULTIPLE_RECORDED_SESSIONS']}});
test('different source views with missing-ID recorded closes keep aggregate financials unknown',()=>{
 const db=sourceView(1,[trade('a',-10),recoveryClose()],-17),journal=sourceView(2,[trade('a',-10)],-10);
 const before=JSON.stringify([db,journal]);
 for(const snapshots of [[db,journal],[journal,db],[db,journal,JSON.parse(JSON.stringify(db))]]){
  const [d]=report.selectDays(snapshots);assert.equal(d.records.length,2);assert.equal(d.net_pnl,null);assert.equal(d.recorded_net_pnl,null);
  assert.equal(d.report_day.net_pnl,null);assert.equal(d.report_day.recorded_net_pnl,null);assert.equal(d.separate_reports.length,2);
  assert.deepEqual(d.separate_reports.map(r=>r.net_pnl).sort((a,b)=>a-b),[-17,-10]);assert.match(report.notice([d]),/ambig|overlap/i);
  assert.equal(report.metrics([d]).net,null);assert.equal(report.metrics([d]).haveWL,false);assert.equal(report.strategyStats([d])[0].pnl,null);
  const {ctx,e}=app();ctx.days=[d];ctx.renderKPIs();ctx.updateSummary();assert.equal(e('sumPnl').textContent,'—');
  const overview=ctx.buildWorkbook().wb.sheets[0].rows;assert.equal(overview.find(r=>r[0]==='Recorded net P&L')[1],'');
 }
 assert.equal(JSON.stringify([db,journal]),before);
});
test('single source and exact snapshot repeats preserve the original loss subtotal',()=>{
 const db=sourceView(1,[trade('a',-10),recoveryClose()],-17);
 for(const snapshots of [[db],[db,JSON.parse(JSON.stringify(db)),JSON.parse(JSON.stringify(db))]]){
  const [d]=report.selectDays(snapshots);assert.equal(d.records.length,2);assert.equal(d.net_pnl,-17);assert.equal(d.recorded_net_pnl,-17);
 }
});
test('matching contract and price cannot deduplicate missing-ID financial observations',()=>{
 const a=sourceView(1,[recoveryClose()],-7),b=sourceView(2,[recoveryClose()],-7);
 const [d]=report.selectDays([a,b]);assert.equal(d.records.length,2);assert.equal(d.net_pnl,null);assert.equal(d.recorded_net_pnl,null);assert.equal(d.separate_reports.length,2);
});
test('stable source reference plus exact same observations permits replay deduplication',()=>{
 const a=sourceView(1,[recoveryClose(['journal:close:7'])],-7),b=sourceView(2,[recoveryClose(['journal:close:7'])],-7);
 const [d]=report.selectDays([a,b,JSON.parse(JSON.stringify(a))]);assert.equal(d.records.length,1);assert.equal(d.net_pnl,-7);assert.equal(d.recorded_net_pnl,-7);
});
test('ambiguous missing-ID overlap stays unknown when a later identified view omits it',()=>{
 const [d]=report.selectDays([sourceView(1,[recoveryClose()],-7),sourceView(2,[trade('a',-10)],-10),sourceView(3,[trade('a',-10),trade('b',-20)],-30)]);
 assert.equal(d.records.length,3);assert.equal(d.net_pnl,null);assert.equal(d.recorded_net_pnl,null);assert.equal(d.separate_reports.length,3);
});
test('ambiguous range cannot become a known subtotal by adding a different known day',()=>{
 const [d]=report.selectDays([sourceView(1,[recoveryClose()],-7),sourceView(2,[trade('a',-10)],-10)]);
 const other=p({date:'2026-12-09',trades:1,net_pnl:-20,trades_detail:[row(-20)]});
 assert.equal(report.metrics([other,d]).net,null);assert.match(report.notice([other,d]),/ambig|overlap/i);
});
test('single-copy rejected or out-of-execution stop updates never override backend stop',()=>{
 const invalid=[
  {at:'2026-12-10T09:49:00+05:30',new_sl:999},
  {at:'2026-12-10T10:01:00+05:30',new_sl:999},
  {at:'2026-12-10T09:55:00',new_sl:999},
  {new_sl:999},
  {at:'2026-02-30T09:55:00+05:30',new_sl:999},
  {at:'2026-12-10T09:55:00+05:30',new_sl:999,reason:'STOP_UPDATE_OUTSIDE_EXECUTION'}
 ];
 for(const update of invalid){
  const r=trade('a',-10,{current_stop_loss:95,stop_updates:[update],event_timeline:[{action:'SL_UPDATE',...update}]});
  const d=p(canonical(1,[r]));assert.equal(d.records[0].current_stop_loss,95);assert.equal(d.records[0].stop_updates.length,1);assert.equal(d.records[0].event_timeline.length,1);
 }
});
test('only proven aware in-interval stops contribute while invalid evidence survives',()=>{
 const stops=[{at:'2026-12-10T09:55:00+05:30',new_sl:105},{at:'2026-12-10T10:01:00+05:30',new_sl:999}];
 const d=p(canonical(1,[trade('a',-10,{current_stop_loss:95,stop_updates:stops})]));
 assert.equal(d.records[0].current_stop_loss,105);assert.equal(d.records[0].stop_updates.length,2);
});
test('unproven execution bounds cannot validate a stop update',()=>{
 for(const extra of [{entry_at:'2026-12-10T09:50:00'},{exit_at:null},{status:'OPEN',exit_at:null}]){
  const d=p(canonical(1,[trade('a',-10,{current_stop_loss:95,stop_updates:[{at:'2026-12-10T09:55:00+05:30',new_sl:999}],...extra})]));
  assert.equal(d.records[0].current_stop_loss,95);assert.equal(d.records[0].stop_updates.length,1);
 }
});

test('different equal-count legacy closed views are preserved separately without summed totals',()=>{
 const a={date:'2026-12-10',trades:1,net_pnl:-10,trades_detail:[['10:00','S1','LEGACY_A',100,90,'SL',-10,'09:50',1,'CLOSED']]};
 const b={date:'2026-12-10',trades:1,net_pnl:-30,trades_detail:[['11:00','S1','LEGACY_B',100,70,'SL',-30,'10:50',1,'CLOSED']]};
 for(const snapshots of [[a,b],[b,a],[a,b,JSON.parse(JSON.stringify(b))]]){
  const [d]=report.selectDays(snapshots);assert.equal(d.partial,true);assert.equal(d.separate_reports.length,1);assert.match(report.notice([d]),/legacy|overlap/i);
  assert.deepEqual([d.net_pnl,...d.separate_reports.map(r=>r.net_pnl)].sort((x,y)=>x-y),[-30,-10]);
  const {ctx,e}=app();ctx.days=[d];ctx.renderRangeTrades();const book=ctx.buildWorkbook();
  const exported=JSON.stringify(book.wb.sheets);assert.match(exported,/LEGACY_A/);assert.match(exported,/LEGACY_B/);
  assert.match(e('rangeTradesNote').textContent,/Separate/);
 }
});
test('legacy primary follows source order rather than greatest count and replay stays idempotent',()=>{
 const many={date:'2026-12-10',trades:3,net_pnl:-70,trades_detail:[row(-20),row(-20),row(-30)]};
 const last={date:'2026-12-10',trades:1,net_pnl:-10,trades_detail:[row(-10)]};
 const [d]=report.selectDays([many,last,JSON.parse(JSON.stringify(last))]);
 assert.equal(d.trades,1);assert.equal(d.net_pnl,-10);assert.equal(d.separate_reports.length,1);assert.equal(d.separate_reports[0].trades,3);assert.equal(d.partial,true);
});

test('heartbeat-only generated_at refresh keeps facts/source views and missing-ID observations stable',()=>{
 const a={...sourceView(1,[trade('a',-10),recoveryClose()],-17),generated_at:'2026-12-10T10:01:00+05:30'};
 const b={...a,generated_at:'2026-12-10T10:02:00+05:30'};
 const [d]=report.selectDays([a,b,{...b,generated_at:'2026-12-10T10:03:00+05:30'}]);
 assert.equal(d.records.length,2);assert.equal(d.net_pnl,-17);assert.equal(d.recorded_net_pnl,-17);assert.equal(d._source_views.length,1);assert.equal(d.separate_reports.length,0);
 const [changed]=report.selectDays([a,{...b,report_day:{net_pnl:-18,recorded_net_pnl:-18}}]);
 assert.equal(changed.net_pnl,null);assert.equal(changed.separate_reports.length,2);
});
test('heartbeat refresh with implicit canonical day also preserves one observation',()=>{
 const a={...canonical(1,[recoveryClose()]),net_pnl:-7,recorded_net_pnl:-7,generated_at:'2026-12-10T10:01:00+05:30'};
 const [d]=report.selectDays([a,{...a,generated_at:'2026-12-10T10:02:00+05:30'}]);
 assert.equal(d.records.length,1);assert.equal(d.net_pnl,-7);assert.equal(d._source_views.length,1);
});
