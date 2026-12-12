/* Read-only admission of evidence-checked historical PAPER batches. */
export const recoveryQueries=[
 "SELECT * FROM paper_recovery_runs WHERE status='ACTIVE' ORDER BY run_id",
 "SELECT t.* FROM paper_recovery_trades t JOIN paper_recovery_runs r ON r.run_id=t.run_id WHERE r.status='ACTIVE' ORDER BY t.trade_date,t.trade_id",
 "SELECT e.* FROM paper_recovery_events e JOIN paper_recovery_runs r ON r.run_id=e.run_id WHERE r.status='ACTIVE' ORDER BY e.trade_id,e.event_sequence"
];
export function recoveryRecords(runs,trades,events,{timestamp,fail}){
 const bad=()=>fail('D1_RECOVERY_INVALID',503);
 const require=v=>{if(!v)bad();};
 const object=v=>v&&typeof v==='object'&&!Array.isArray(v);
 const parse=s=>{require(typeof s==='string');try{return JSON.parse(s);}catch{bad();}};
 const stamp=s=>{try{return timestamp(s);}catch{bad();}};
 const text=v=>typeof v==='string'&&v.trim()===v&&v.length>0&&!/[\x00-\x1f\x7f]/.test(v);
 const hash=v=>typeof v==='string'&&/^[a-f0-9]{64}$/.test(v);
 const number=(v,positive=false)=>v===null||typeof v==='number'&&Number.isFinite(v)&&(!positive||v>0);
 const seen=new Set(),output=[];
 require(Array.isArray(runs)&&Array.isArray(trades)&&Array.isArray(events));
 for(const run of runs){
  require(text(run.run_id)&&!seen.has(run.run_id)&&run.status==='ACTIVE'&&hash(run.manifest_sha256));seen.add(run.run_id);
  const dates=parse(run.source_dates_json),ts=trades.filter(t=>t.run_id===run.run_id),es=events.filter(e=>e.run_id===run.run_id);
  require(Array.isArray(dates)&&dates.every(d=>typeof d==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(d)&&stamp(d+'T00:00:00Z').date===d)&&new Set(dates).size===dates.length);
  require(Number.isSafeInteger(run.trade_count)&&run.trade_count>=0&&Number.isSafeInteger(run.event_count)&&run.event_count>=0&&ts.length===run.trade_count&&es.length===run.event_count);
  const tradeIds=new Set();
  for(const t of ts){
   require(text(t.trade_id)&&!tradeIds.has(t.trade_id)&&dates.includes(t.trade_date));tradeIds.add(t.trade_id);
   const r=parse(t.record_json);require(object(r)&&r.trade_id===t.trade_id&&r.engine_instance_id===null&&text(r.session_id)&&r.session_id.startsWith('archive:')&&['SOURCE_ID_PRESENT','INFERRED_SESSION_SEQUENCE'].includes(r.identity_status)&&['OPEN','CLOSED'].includes(r.status));
   require(['strategy','market','symbol'].every(k=>text(r[k]))&&Number.isSafeInteger(r.quantity)&&r.quantity>0&&typeof r.entry_price==='number'&&number(r.entry_price,true));
   require(stamp(r.entry_at).date===t.trade_date&&r.recorded_close===(r.status==='CLOSED')&&r.realized_pnl_eligible===false);
   require(['exit_price','current_stop_loss','target'].every(k=>number(r[k],true))&&['gross_pnl','charges','net_pnl'].every(k=>number(r[k]))&&(r.charges===null||r.charges>=0));
   require(Array.isArray(r.reconciliation_reasons)&&r.reconciliation_reasons.every(text)&&object(r.provenance)&&r.provenance.paper_only===true&&Array.isArray(r.provenance.source_files));
   if(r.source_trade_id!=null)require(text(r.source_trade_id));
   require(r.exit_reason===null||text(r.exit_reason));
   if(r.status==='CLOSED')require(r.exit_price!==null&&stamp(r.exit_at).at>=stamp(r.entry_at).at&&stamp(r.exit_at).date===t.trade_date);
   if(r.status==='CLOSED'&&r.gross_pnl!==null)require(Math.abs((r.exit_price-r.entry_price)*r.quantity-r.gross_pnl)<=0.011);
   else if(r.status==='OPEN')require(r.exit_at===null&&r.exit_price===null&&r.gross_pnl===null&&r.charges===null&&r.net_pnl===null);
   if([r.gross_pnl,r.charges,r.net_pnl].every(v=>v!==null))require(Math.abs(r.gross_pnl-r.charges-r.net_pnl)<=0.011);
   const ee=es.filter(e=>e.trade_id===t.trade_id).sort((a,b)=>a.event_sequence-b.event_sequence),timeline=[];let prior=null,closed=false,lastStop=null;
   require(ee.length>0);
   for(const [i,e] of ee.entries()){
    require(text(e.event_id)&&hash(e.source_hash)&&e.event_sequence===i+1&&['OPEN','SL_UPDATE','CLOSE'].includes(e.action)&&!closed);
    const at=stamp(e.at);require(at.date===t.trade_date&&(!prior||at.at>=prior));prior=at.at;
    require(i===0?e.action==='OPEN'&&at.at===stamp(r.entry_at).at:e.action!=='OPEN');
    const p=parse(e.payload_json);require(object(p));
    // Table columns are authoritative. Optional normalized aliases must agree;
    // raw originals may be nested by the importer and remain audit-only.
    for(const [key,value] of Object.entries({trade_id:t.trade_id,event_id:e.event_id,event_sequence:e.event_sequence,action:e.action}))if(Object.hasOwn(p,key))require(p[key]===value);
    if(Object.hasOwn(p,'at'))require(stamp(p.at).at===at.at);
    for(const k of ['strategy','market','symbol','quantity','session_id'])if(Object.hasOwn(p,k))require(p[k]===r[k]);
    if(Object.hasOwn(p,'qty'))require(p.qty===r.quantity);
    if(Object.hasOwn(p,'paper_only'))require(p.paper_only===true);
    for(const [key,value] of Object.entries(e.action==='OPEN'?{entry_price:r.entry_price,entry_premium:r.entry_price}:e.action==='CLOSE'?{exit_price:r.exit_price,exit_premium:r.exit_price,gross_pnl:r.gross_pnl,net_pnl:r.net_pnl}:{}))if(Object.hasOwn(p,key))require(p[key]===value);
    const item={action:e.action,at:e.at,source_record_id:e.event_id,event_sequence:e.event_sequence,source_hash:e.source_hash};
    if(e.action==='SL_UPDATE')for(const k of ['old_sl','new_sl'])if(p[k]!=null){require(typeof p[k]==='number'&&number(p[k],true));item[k]=p[k];}
    if(e.action==='SL_UPDATE'&&p.new_sl!=null){if(lastStop!==null){require(p.new_sl>=lastStop);if(p.old_sl!=null)require(p.old_sl===lastStop);}lastStop=p.new_sl;}
    if(e.action==='CLOSE'){require(r.status==='CLOSED'&&at.at===stamp(r.exit_at).at);closed=true;}
    timeline.push(item);
   }
   require(closed===(r.status==='CLOSED'));
   if(lastStop!==null&&r.current_stop_loss!==null)require(lastStop===r.current_stop_loss);
   const reasons=[...new Set([...r.reconciliation_reasons,'IMPORTED_HISTORICAL_EXECUTION',...(r.exit_reason==='TRAIL'&&!timeline.some(e=>e.action==='SL_UPDATE')?['TRAIL_EXIT_WITHOUT_STOP_EVENT_HISTORY']:[])])];
   output.push({date:t.trade_date,record:{...r,engine_instance_id:null,identity_source:'D1_IMPORTED_RECOVERY',realized_pnl_eligible:false,reconciliation_reasons:reasons,event_timeline:timeline,source_record_ids:timeline.map(e=>e.source_record_id),stop_updates:timeline.filter(e=>e.action==='SL_UPDATE'),provenance:{...r.provenance,source:'CLOUDFLARE_D1',table:'paper_recovery_trades',inferred:true,paper_only:true,run_id:run.run_id,manifest_sha256:run.manifest_sha256}}});
  }
  require(es.every(e=>tradeIds.has(e.trade_id)));
 }
 require(trades.every(t=>seen.has(t.run_id))&&events.every(e=>seen.has(e.run_id))&&new Set(output.map(x=>x.record.trade_id)).size===output.length&&new Set(events.map(e=>e.event_id)).size===events.length);
 return output;
}
