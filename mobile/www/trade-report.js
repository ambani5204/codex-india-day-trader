/* Stateless recorded PAPER read model. This is not an authoritative ledger. */
(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else root.TradeReport=api;})(typeof globalThis!=='undefined'?globalThis:this,function(){
  'use strict';
  const number=v=>typeof v==='number'&&Number.isFinite(v)?v:null;
  const count=v=>Number.isInteger(v)&&v>=0?v:null;
  const sum=values=>{const known=values.filter(v=>number(v)!==null);return known.length?Math.round(known.reduce((a,b)=>a+b,0)*100)/100:null;};
  const unique=rows=>{const seen=new Set();return rows.filter(x=>{const key=JSON.stringify(x);if(seen.has(key))return false;seen.add(key);return true;});};
  const text=v=>v==null?'':String(v);
  const money=v=>number(v)===null?'—':(v<0?'−':v>0?'+':'')+'₹'+Math.abs(Math.round(v)).toLocaleString('en-IN');
  const escape=v=>text(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  function canonical(s){return s.report_schema_version===2&&count(s.report_revision)!==null&&Array.isArray(s.trade_records)&&
    s.report_scope&&['DAY','SESSION'].includes(s.report_scope.kind)&&typeof s.report_scope.date==='string'&&Array.isArray(s.report_scope.session_ids);}
  function scope(s){return s.report_scope?.kind==='SESSION'?'SESSION:'+s.report_scope.date+':'+JSON.stringify([...s.report_scope.session_ids].sort()):'DAY:'+(s.report_scope?.date||s.date||s.session_date||'');}
  function stable(value){
    return JSON.stringify(value,(_,v)=>v&&typeof v==='object'&&!Array.isArray(v)?Object.fromEntries(Object.keys(v).filter(k=>!k.startsWith('_')).sort().map(k=>[k,v[k]])):v);
  }
  const sourceFacts=s=>Object.fromEntries(Object.entries(s).filter(([key])=>!['generated_at','updated_at','fetched_at','heartbeat_at'].includes(key)));
  function recordObservation(row){return stable({...row,source_record_ids:[...new Set(row.source_record_ids||[])].sort()});}
  function sourceViews(rows){
    const seen=new Set();return rows.filter(r=>{const key=r._source_key||stable(r);if(seen.has(key))return false;seen.add(key);return true;});
  }
  function missingFinancial(r){return !r.trade_id&&(r.recorded_close===true||r.status==='CLOSED'||['net_pnl','gross_pnl','charges'].some(k=>number(r[k])!==null));}
  function provenSameObservations(views){
    const fingerprint=v=>stable({records:v.records.map(recordObservation).sort(),totals:sourceFacts(v.report_day||v.day||{net_pnl:v.net_pnl,recorded_net_pnl:v.recorded_net_pnl})});
    return views.every(v=>v.records.filter(missingFinancial).every(r=>(r.source_record_ids||[]).length>0))&&views.every(v=>fingerprint(v)===fingerprint(views[0]));
  }
  function awareTime(value){
    if(typeof value!=='string')return null;
    const m=value.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d+)?(Z|[+-]\d{2}:\d{2})$/i);
    if(!m)return null;
    const [,y,mo,d,h,mi,se,zone]=m;
    if(+mo<1||+mo>12||+d<1||+d>new Date(Date.UTC(+y,+mo,0)).getUTCDate()||+h>23||+mi>59||+se>59)return null;
    if(zone.toUpperCase()!=='Z'&&(+zone.slice(1,3)>23||+zone.slice(4)>59))return null;
    const at=Date.parse(value);return Number.isFinite(at)?at:null;
  }
  function validStop(update,record,conflict){
    const code='STOP_UPDATE_OUTSIDE_EXECUTION';
    if(conflict||update.reason===code||update.rejection_reason===code||(update.reasons||[]).includes(code)||update.accepted===false||update.valid===false||update.rejected===true)return false;
    const entry=awareTime(record.entry_at),exit=awareTime(record.exit_at),at=awareTime(update.at||update.timestamp||update.ts);
    return entry!==null&&exit!==null&&exit>=entry&&at!==null&&at>=entry&&at<=exit;
  }
  function chronological(rows){
    return unique(rows).map((row,index)=>({row,index,at:Date.parse(row.at||row.timestamp||row.ts||'')}))
      .sort((a,b)=>Number.isFinite(a.at)&&Number.isFinite(b.at)?a.at-b.at||a.index-b.index:
        Number.isFinite(a.at)?-1:Number.isFinite(b.at)?1:a.index-b.index).map(x=>x.row);
  }
  function mergeRecords(rows){
    const out=[],ids=new Map(),observations=new Set();
    for(const input of rows){
      const r={...input,trade_id:typeof input.trade_id==='string'&&input.trade_id.length?input.trade_id:null,
        source_record_ids:[...(input.source_record_ids||[])],stop_updates:[...(input.stop_updates||[])],event_timeline:[...(input.event_timeline||[])]};
      if(!r.trade_id){
        // A repeat of the exact reporting-document slot is not a new observation.
        // Equal-looking missing-ID rows in different slots/documents stay separate.
        const key=(r.source_record_ids||[]).length?'PROVEN:'+recordObservation(r):r._observation_key;
        if(key&&observations.has(key))continue;
        if(key)observations.add(key);
        out.push(r);continue;
      }
      if(!ids.has(r.trade_id)){ids.set(r.trade_id,[]);out.push(r);}
      ids.get(r.trade_id).push(r);
    }
    return out.map(first=>{
      if(!first.trade_id)return first;
      const copies=ids.get(first.trade_id);
      const evidence=unique(copies.flatMap(r=>r.conflicting_records?.length?r.conflicting_records:[r]));
      const closed=evidence.filter(r=>r.status==='CLOSED');
      const immutable=['session_id','engine_instance_id','strategy','market','symbol','entry_price','quantity','entry_at'];
      const closeFields=['exit_price','exit_at','exit_reason','gross_pnl','charges','net_pnl'];
      const differs=(items,key)=>new Set(items.map(r=>r[key]).filter(v=>v!=null).map(v=>JSON.stringify(v))).size>1;
      const valueConflict=immutable.some(k=>differs(evidence,k))||closeFields.some(k=>differs(closed,k));
      const conflict=valueConflict||copies.some(r=>r.identity_status==='CONFLICT');
      const candidates=closed.length?closed:copies;
      // Prefer provided fields over unknown fields; contradictory provided close
      // values were checked above, rather than choosing a revision's winner.
      const chosen=Object.assign({},...candidates.map(r=>Object.fromEntries(Object.entries(r).filter(([,v])=>v!=null))));
      const stops=chronological(copies.flatMap(r=>r.stop_updates)),events=chronological(copies.flatMap(r=>r.event_timeline));
      const stopValues=[...copies.map(r=>r.current_stop_loss),...stops.filter(r=>validStop(r,chosen,conflict)).map(r=>r.new_sl)].filter(v=>number(v)!==null);
      const recovery=!closed.length&&copies.some(r=>r.status==='RECOVERY_REQUIRED');
      return {...chosen,trade_id:first.trade_id,realized_pnl_eligible:closed.length>0&&closed.every(r=>r.realized_pnl_eligible===true),
        source_record_ids:unique(copies.flatMap(r=>r.source_record_ids)),stop_updates:stops,event_timeline:events,
        ...(stopValues.length?{current_stop_loss:Math.max(...stopValues)}:{}),
        ...(conflict?{status:'RECOVERY_REQUIRED',identity_status:'CONFLICT',realized_pnl_eligible:false,
          ...(valueConflict?{net_pnl:null,gross_pnl:null,charges:null}:{}),
          conflicting_records:unique(copies.flatMap(r=>r.conflicting_records||[r]))}:
          recovery?{status:'RECOVERY_REQUIRED',realized_pnl_eligible:false}:{} )};
    });
  }
  function legacyRecord(r){
    const status=r[9]==null?'CLOSED':r[9];
    return {trade_id:typeof r[10]==='string'&&r[10]?r[10]:null,source_record_ids:[],session_id:r[11]??null,engine_instance_id:r[12]??null,strategy:r[1]||'UNATTRIBUTED',symbol:r[2]||'',
      status:['OPEN','CLOSED','RECOVERY_REQUIRED'].includes(status)?status:'RECOVERY_REQUIRED',identity_status:status==='CONFLICT'?'CONFLICT':typeof r[10]==='string'&&r[10]?'IDENTIFIED':'MISSING',
      entry_price:number(r[3]),exit_price:number(r[4]),quantity:number(r[8]),entry_at:r[7]||'',exit_at:r[0]||'',exit_reason:r[5]||'',
      net_pnl:number(r[6]),realized_pnl_eligible:false,stop_updates:r[13]||[],event_timeline:r[14]||[],legacy:true};
  }
  function position(p){return {...p,trade_id:p.trade_id||null,source_record_ids:p.source_record_ids||[],strategy:p.strategy||'UNATTRIBUTED',symbol:p.symbol||'',
    status:p.status==='OPEN'?'OPEN':'RECOVERY_REQUIRED',identity_status:p.identity_status||(p.trade_id?'IDENTIFIED':'MISSING'),
    entry_price:number(p.entry_price??p.entry),quantity:number(p.quantity??p.qty),entry_at:p.entry_at||p.time||'',exit_at:null,
    current_stop_loss:number(p.current_stop_loss??p.sl),target:number(p.target??p.tp),net_pnl:null,realized_pnl_eligible:false,stop_updates:p.stop_updates||[],event_timeline:p.event_timeline||[]};}
  function project(s){
    if(s._report_projected)return s;
    const can=canonical(s),date=s.report_scope?.date||s.date||s.session_date||'',day=can?(s.report_day||s.day||s):(s.day||s);
    const input=can?s.trade_records:[...(s.trades_detail||s.history||[]).map(legacyRecord),...(s.unresolved_positions||s.open_positions||[]).map(position)];
    const documentKey=stable([scope(s),s.report_revision??null,input,sourceFacts(day),s.reconciliation]);
    const raw=input.map((r,index)=>!r.trade_id?{...r,_observation_key:r._observation_key||(documentKey+'#'+index)}:r);
    const records=mergeRecords(raw).map(r=>({...r,net_pnl:number(r.net_pnl)}));
    const closed=records.filter(r=>r.status==='CLOSED'),pending=records.filter(r=>r.status!=='CLOSED');
    const explicit=raw.length>0&&raw.every(r=>typeof r.trade_id==='string'&&r.trade_id.length);
    const trades=can||explicit?closed.length:(count(day.trades)??closed.length);
    const eligible=closed.filter(r=>r.legacy||r.realized_pnl_eligible===true);
    const known=eligible.filter(r=>number(r.net_pnl)!==null);
    const declared=number(day.net_pnl),subtotal=number(day.recorded_net_pnl);
    const derived=sum(known.map(r=>r.net_pnl));
    const ambiguous=s._aggregate_ambiguous===true;
    const net=ambiguous?null:declared??subtotal??derived;
    const conflict=s.reconciliation?.status==='CONFLICT'||records.some(r=>r.identity_status==='CONFLICT');
    const partial=ambiguous||s._union_partial===true||Object.prototype.hasOwnProperty.call(day,'net_pnl')&&day.net_pnl===null||(!can&&declared===null&&trades>0)||net===null||closed.length!==trades||known.length!==trades||pending.length>0;
    const reasons=[...(s.reconciliation?.reasons||[])];
    if(!can)reasons.push('Legacy records: identity and reconciliation incomplete');
    if(ambiguous)reasons.push('Ambiguous missing-ID financial evidence: source views may overlap; aggregate P&L and recorded subtotal unknown');
    if(partial)reasons.push('Partial paper results; unknown P&L is not zero');
    if(conflict)reasons.push('Conflicting records require reconciliation');
    if(records.some(r=>r.identity_status!=='IDENTIFIED'))reasons.push('Missing or conflicting execution identity');
    if(s.reconciliation?.status==='REQUIRED'||s.report_status==='RECOVERY_REQUIRED'||s.status==='RECOVERY_REQUIRED')reasons.push('Recovery / reconciliation required');
    const result={...s,date,...(can?{report_day:day}:{}),_report_projected:true,_canonical:can,_scope:scope(s),_source_key:s._source_key||stable(sourceFacts(s)),_aggregate_ambiguous:ambiguous,records,trades,net_pnl:net,
      recorded_net_pnl:ambiguous?null:subtotal??derived,partial,conflict,reasons:unique(reasons),separate_reports:[],
      reconciliation:s.reconciliation||{status:'REQUIRED',reasons:[]},
      unresolved_positions:pending.map(r=>({...r,entry:r.entry_price,qty:r.quantity,time:r.entry_at,sl:r.current_stop_loss,tp:r.target})),
      trades_detail:closed.map(r=>[r.exit_at||'',r.strategy||'UNATTRIBUTED',r.symbol||'',r.entry_price,r.exit_price,r.exit_reason||'',r.net_pnl,r.entry_at||'',r.quantity,r.status,r.trade_id,r.session_id,r.engine_instance_id,r.stop_updates||[],r.event_timeline||[]])};
    const view={...result,separate_reports:[]};
    delete view._source_views;
    result._source_views=s._source_views||[view];
    return result;
  }
  function unionCanonical(prev,next){
    const metadata=next.report_revision>prev.report_revision?next:prev;
    const views=sourceViews([...(prev._source_views||[prev]),...(next._source_views||[next])]);
    const replay=views.length===1||provenSameObservations(views);
    const ambiguous=prev._aggregate_ambiguous||next._aggregate_ambiguous||views.length>1&&views.some(v=>v.records.some(missingFinancial))&&!replay;
    const records=mergeRecords([...prev.records,...next.records]);
    const closed=records.filter(r=>r.status==='CLOSED');
    const known=records.filter(r=>(r.status==='CLOSED'||r.recorded_close===true)&&number(r.net_pnl)!==null);
    let subtotal=sum(known.map(r=>r.net_pnl));
    if(!records.length&&number(prev.net_pnl)===0&&number(next.net_pnl)===0)subtotal=0;
    const conflict=records.some(r=>r.identity_status==='CONFLICT')||[prev,next].some(r=>r.conflict);
    const completeRecords=!conflict&&closed.length===records.length&&closed.every(r=>number(r.net_pnl)!==null&&r.realized_pnl_eligible===true);
    const coversAll=snapshot=>!snapshot.partial&&snapshot.records.length===records.length&&
      records.every(r=>r.trade_id?snapshot.records.some(x=>x.trade_id===r.trade_id):snapshot.records.some(x=>x._observation_key===r._observation_key))&&
      number((snapshot.report_day||snapshot.day||snapshot).net_pnl)!==null&&number(snapshot.net_pnl)===subtotal;
    const complete=!ambiguous&&completeRecords&&[prev,next].some(coversAll);
    const status=conflict?'CONFLICT':ambiguous?'REQUIRED':[prev,next].some(r=>r.reconciliation.status!=='RECORDED')?'REQUIRED':'RECORDED';
    const reasons=unique([...prev.reconciliation.reasons||[],...next.reconciliation.reasons||[],
      ...(!complete?['Same-scope snapshot union: known recorded subtotal; completeness not established']:[])]);
    const combined=project({...metadata,_report_projected:false,_union_partial:!complete,
      report_revision:Math.max(prev.report_revision,next.report_revision),trade_records:records,
      _source_views:views,_aggregate_ambiguous:!!ambiguous,
      report_day:ambiguous?{net_pnl:null,recorded_net_pnl:null}:replay?{...(views[0].report_day||views[0].day),recorded_net_pnl:views[0].recorded_net_pnl}:{...(metadata.report_day||metadata.day),net_pnl:complete?subtotal:null,recorded_net_pnl:subtotal},
      reconciliation:{...metadata.reconciliation,status,reasons}});
    return {...combined,separate_reports:sourceViews([...prev.separate_reports,...next.separate_reports,
      ...(ambiguous?views:conflict?[next]:[])])};
  }
  function selectDays(snapshots){
    const map=new Map();
    for(const snapshot of snapshots){
      const next=project(snapshot);if(!next.date)continue;
      const prev=map.get(next.date);if(!prev){map.set(next.date,next);continue;}
      if(prev._scope!==next._scope){
        const day=prev._scope.startsWith('DAY:')?prev:next._scope.startsWith('DAY:')?next:prev;
        const other=day===prev?next:prev;
        map.set(next.date,{...day,partial:true,separate_reports:unique([...day.separate_reports,other]),reasons:unique([...day.reasons,'Other session scopes kept separate; totals are not combined'])});continue;
      }
      if(prev._canonical&&next._canonical){map.set(next.date,unionCanonical(prev,next));continue;}
      let chosen=prev,other=next;
      if(next._canonical||!prev._canonical){chosen=next;other=prev;}
      // Preserve unidentified closed legacy evidence separately: it may overlap
      // canonical executions, so its aggregate is not added a second time.
      const legacyClosed=other.records.some(r=>!r.trade_id&&r.status==='CLOSED')||!other._canonical&&other.trades>other.records.length;
      const different=chosen._source_key!==other._source_key;
      if(legacyClosed&&different)chosen={...chosen,partial:true,
        separate_reports:sourceViews([...prev.separate_reports,...next.separate_reports,...(other._source_views||[other])]).filter(v=>v._source_key!==chosen._source_key),
        reasons:unique([...chosen.reasons,'Legacy source views retained separately: overlap unknown; totals not combined; reconciliation required'])};
      else if(!different)chosen={...chosen,partial:prev.partial||next.partial,reasons:unique([...prev.reasons,...next.reasons]),separate_reports:sourceViews([...prev.separate_reports,...next.separate_reports])};
      const extra=other.records.filter(r=>r.status!=='CLOSED');
      if(extra.length){const records=mergeRecords([...chosen.records,...extra]);chosen={...chosen,records,partial:true,reasons:unique([...chosen.reasons,...other.reasons]),
        unresolved_positions:records.filter(r=>r.status!=='CLOSED').map(r=>({...r,entry:r.entry_price,qty:r.quantity,time:r.entry_at,sl:r.current_stop_loss,tp:r.target}))};}
      map.set(next.date,chosen);
    }
    return [...map.values()].sort((a,b)=>a.date.localeCompare(b.date));
  }
  function metrics(input){
    const days=input.map(project),knownDays=days.filter(d=>number(d.net_pnl)!==null),net=days.some(d=>d._aggregate_ambiguous)?null:sum(knownDays.map(d=>d.net_pnl));
    const trades=days.reduce((n,d)=>n+d.trades,0),records=days.flatMap(d=>d.records),closed=records.filter(r=>r.status==='CLOSED');
    const known=closed.filter(r=>number(r.net_pnl)!==null&&(r.legacy||r.realized_pnl_eligible===true));
    const wins=known.filter(r=>r.net_pnl>0),losses=known.filter(r=>r.net_pnl<0);
    const haveWL=days.length>0&&known.length===trades&&closed.length===trades&&!days.some(d=>d.conflict||d._aggregate_ambiguous);
    const gp=sum(wins.map(r=>r.net_pnl))??0,gl=-(sum(losses.map(r=>r.net_pnl))??0);
    const complete=knownDays.length===days.length&&!days.some(d=>d.partial||d.conflict);
    let peak=0,cum=0,maxDD=complete?0:null;
    if(complete)for(const d of days){cum+=d.net_pnl;peak=Math.max(peak,cum);maxDD=Math.max(maxDD,peak-cum);}
    const sorted=[...knownDays].sort((a,b)=>a.net_pnl-b.net_pnl);
    return {net,trades,wins:wins.length,losses:losses.length,gp,gl,haveWL,maxDD,
      best:complete?sorted.at(-1)||null:null,worst:complete?sorted[0]||null:null,
      winRate:haveWL&&known.length?Math.round(100*wins.length/known.length)+'%':'—',pf:haveWL?(gl>0?gp/gl:gp>0?Infinity:null):null,
      tradingDays:days.filter(d=>d.trades>0).length,winDays:knownDays.filter(d=>d.net_pnl>0).length,partial:!complete,
      pending:records.filter(r=>r.status!=='CLOSED').length,knownPnl:known.length};
  }
  // One row per strategy. Records keep the name they were traded under; only the
  // grouped views use the family, so the original name stays visible in exports.
  const ROSTER={1:'S1_orb',2:'S2_supertrend_sma',3:'S3_utbot_macd',4:'S4_buffer_breakout',5:'S5_sma_rsi',6:'S6_equity_rsima_scanner',
    7:'S7_reversal_v1',8:'S8_ema9_ema15_v2',9:'S9_three_candle_v2',10:'S10_st1_approx',11:'S11_nifty_1000_reversal',12:'S12_st1_v2'};
  const OLD_NAMES={ORB:1,OPENING_RANGE_BREAKOUT:1,OPENING_RANGE_TRANSITION:1,OPENING_RANGE_TRAP:1,SUPERTREND_SMA:2,UTBOT_MACD:3,UT_BOT_MACD:3,
    BUFFER_BREAKOUT:4,SMA_RSI:5,EQUITY_RSIMA_SCANNER:6,RSI_MA:6,RSIMA:6,REVERSAL_V1:7,REVERSAL:7,MEAN_REVERSION:7,
    EMA9_EMA15_V2:8,EMA_8_21_CROSS:8,EMA9_EMA15:8,EMA_9_15:8,EMA9_EMA15_20DEG_85BODY:8,THREE_CANDLE_V2:9,THREE_CANDLE:9,THREE_CANDLE_TOP_DOWN_V2:9,
    ST1_APPROX:10,NIFTY_1000_REVERSAL:11,ST1_V2:12};
  function family(value){
    const name=text(value).trim();if(!name)return 'UNATTRIBUTED';
    const n=name.match(/^S(\d+)(?:_|$)/i),old=name.toUpperCase();
    return n&&ROSTER[+n[1]]||(Object.hasOwn(OLD_NAMES,old)?ROSTER[OLD_NAMES[old]]:name);
  }
  function strategyStats(input){
    // Recorded evidence is separate from qualification. Reconcile source views
    // before counting it, and never infer money from an unknown value.
    const recorded=new Map(),recordedDays=selectDays(input);
    const recordedAmbiguous=recordedDays.some(d=>d._aggregate_ambiguous);
    for(const d of recordedDays)for(const r of d.records){
      const name=family(r.strategy),source=text(r.strategy)||'UNATTRIBUTED';
      const g=recorded.get(name)||{net:[],gross:[],charges:[],wins:0,losses:0,trailing:0,sources:new Map()};
      const part=g.sources.get(source)||{name:source,trades:0,net:[]};g.sources.set(source,part);
      if(r.status==='CLOSED')part.trades++;
      if(r.status==='CLOSED'&&r.identity_status!=='CONFLICT'){
        if(number(r.net_pnl)!==null){g.net.push(r.net_pnl);part.net.push(r.net_pnl);if(r.net_pnl>0)g.wins++;if(r.net_pnl<0)g.losses++;}
        if(number(r.gross_pnl)!==null)g.gross.push(r.gross_pnl);
        if(number(r.charges)!==null)g.charges.push(r.charges);
        if(r.exit_reason==='TRAIL')g.trailing++;
      }
      recorded.set(name,g);
    }
    const groups=new Map(),ambiguous=input.map(project).some(d=>d._aggregate_ambiguous);
    for(const d of input.map(project)){
      for(const r of d.records){const name=family(r.strategy);const g=groups.get(name)||{name,trades:0,pending:0,wins:0,losses:0,known:0,pnl:null,gp:0,gl:0,partial:false};
        if(r.status==='CLOSED'){g.trades++;if(number(r.net_pnl)!==null&&(r.legacy||r.realized_pnl_eligible===true)){g.known++;g.pnl=(g.pnl??0)+r.net_pnl;if(r.net_pnl>0){g.wins++;g.gp+=r.net_pnl;}if(r.net_pnl<0){g.losses++;g.gl-=r.net_pnl;}}else g.partial=true;}
        else {g.pending++;g.partial=true;}groups.set(name,g);}
      if(!d.records.length)for(const s of (d.strategies||[])){const name=family(s.name);const g=groups.get(name)||{name,trades:0,pending:0,wins:0,losses:0,known:0,pnl:null,gp:0,gl:0,partial:true};
        g.trades+=count(s.trades)??0;if(number(s.pnl)!==null)g.pnl=(g.pnl??0)+s.pnl;groups.set(name,g);}
    }
    return [...groups.values()].map(g=>{
      const r=recorded.get(g.name),known=!recordedAmbiguous&&r&&r.net.length>0;
      return {...g,pnl:ambiguous?null:g.pnl,partial:ambiguous||g.partial,winRate:ambiguous?'—':!g.partial&&g.trades?Math.round(100*g.wins/g.trades)+'%':'—',
        recordedPnl:recordedAmbiguous?null:sum(r?.net||[]),recordedGross:recordedAmbiguous?null:sum(r?.gross||[]),recordedCharges:recordedAmbiguous?null:sum(r?.charges||[]),
        recordedKnown:recordedAmbiguous?null:r?.net.length||0,recordedWins:known?r.wins:null,recordedLosses:known?r.losses:null,
        recordedWinRate:known?Math.round(100*r.wins/r.net.length)+'%':'—',trailingTrades:recordedAmbiguous?null:r?.trailing||0,
        sources:[...(r?.sources.values()||[])].map(x=>({name:x.name,trades:x.trades,recordedPnl:recordedAmbiguous?null:sum(x.net)}))};
    }).sort((a,b)=>(b.pnl??-Infinity)-(a.pnl??-Infinity));
  }
  function notice(input){
    const days=input.map(project),reasons=unique(days.flatMap(d=>d.reasons));
    return days.length?'Recorded paper results · '+(days.some(d=>d._aggregate_ambiguous)?'Ambiguous aggregate · ':days.some(d=>d.partial)?'Partial known subtotal · ':'')+'Reconciliation '+(days.some(d=>d.conflict)?'conflict':days.some(d=>!d._canonical||d.reconciliation.status!=='RECORDED')?'required':'not independently established')+(reasons.length?' · '+reasons.join('; '):''): 'No recorded sessions';
  }
  const columns=['Date','Entry Time','Exit Time','Strategy','Symbol','Entry Price','Exit Price','Qty','Lots','Exit Reason','Status','Net P&L',
    'Trade ID','Session ID','Engine instance','Identity status','P&L eligible','Record sources','Stop updates','Event timeline','Conflicting records','Gross P&L','Charges'];
  function exportRow(date,r,lots){return [date,r.entry_at||'',r.exit_at||'',r.strategy||'UNATTRIBUTED',r.symbol||'',number(r.entry_price)??'',number(r.exit_price)??'',
    number(r.quantity)??'',lots?lots(r.symbol,r.quantity):'',r.exit_reason||(r.status!=='CLOSED'?'NO_VERIFIED_EXIT':''),r.status,number(r.net_pnl)??'',r.trade_id||'',text(r.session_id),text(r.engine_instance_id),r.identity_status||'MISSING',r.realized_pnl_eligible===true?'YES':'NO',JSON.stringify(r.source_record_ids||[]),JSON.stringify(r.stop_updates||[]),JSON.stringify(r.event_timeline||[]),JSON.stringify(r.conflicting_records||[]),number(r.gross_pnl)??'',number(r.charges)??''];}
  // S11 leaves on the index, not on the option premium; its wide premium levels are only a safety guard.
  // From 4 Jan 2027 S1 to S5, S7 to S10 and S12 trade improved rules that leave on the index. Their recorded
  // premium target is a guard 5,000 points away, which tells them apart from trades made under the old rules.
  const indexExit=p=>{const n=String(p?.strategy||'');return /^S11_/i.test(n)?{stop:'Index 0.2%',target:'None · 15:05',stopNote:'0.2% stop',targetNote:'sells 15:05',t:'None'}:!(p?.tp!==''&&p?.tp!=null&&Number(p.tp)-Number(p.entry)>=4000)?null:/^S1_/i.test(n)?{stop:'Index, other side of range',target:'Index 1:3 or 15:05',stopNote:'range stop',targetNote:'or 15:05',t:'1:3'}:/^S2_/i.test(n)?{stop:'Index, Supertrend line',target:'Index 1:2 or 15:05',stopNote:'trend line',targetNote:'or 15:05',t:'1:2'}:/^S3_/i.test(n)?{stop:'Index, quarter of a normal day',target:'None · 15:05',stopNote:'0.25 day',targetNote:'sells 15:05',t:'None'}:/^S4_/i.test(n)?{stop:'Index, other side of the hour',target:'Index 1:3 or 15:05',stopNote:'hour low/high',targetNote:'or 15:05',t:'1:3'}:/^S5_/i.test(n)?{stop:'Index, distance to the 50 average, then entry price',target:'None · opposite signal or 15:05',stopNote:'50 average',targetNote:'signal or 15:05',t:'None'}:/^S7_/i.test(n)?{stop:'Index, quarter of a normal day, then entry price',target:'Index 1:5 or 15:05',stopNote:'0.25 day',targetNote:'or 15:05',t:'1:5'}:/^S8_/i.test(n)?{stop:'Index, 0.15 of a normal day',target:'None · 15:05',stopNote:'0.15 day',targetNote:'sells 15:05',t:'None'}:/^S9_/i.test(n)?{stop:'Index, last pattern candle, then entry price',target:'Index 1:5 or 15:05',stopNote:'pattern candle',targetNote:'or 15:05',t:'1:5'}:/^S10_/i.test(n)?{stop:'Index, quarter of a normal day, then entry price',target:'None · 15:05',stopNote:'0.25 day',targetNote:'sells 15:05',t:'None'}:/^S12_/i.test(n)?{stop:'Index, 0.4 of a normal day, follows the price',target:'Index 1:3, opposite signal or 15:05',stopNote:'0.4 day, trails',targetNote:'or signal, 15:05',t:'1:3'}:null;};
  // project() rebuilds open trades from trade_records, which carry no prices. Put the latest price back by trade id.
  // memory keeps the newest price per trade, so a late or empty answer never replaces a newer one. Closed trades get none.
  const MARK=['ltp','bid','unrealized_pnl','quote_at','price_stale'];
  const newest={};
  function withMarks(report,data,memory=newest){
    if(!report)return report;
    for(const p of Array.isArray(data?.open_positions)?data.open_positions:[]){
      const at=Date.parse(p?.quote_at||''),old=p?.trade_id?memory[p.trade_id]:null;
      if(!p?.trade_id||number(p.ltp)===null||!Number.isFinite(at)||old&&Date.parse(old.quote_at)>=at)continue;
      memory[p.trade_id]=Object.fromEntries(MARK.map(k=>[k,p[k]]));
    }
    const open=(report.unresolved_positions||[]).map(p=>p.status==='OPEN'&&memory[p.trade_id]?{...p,...memory[p.trade_id]}:p),ids=new Set(open.map(p=>p.trade_id));
    for(const id of Object.keys(memory))if(!ids.has(id))delete memory[id];
    return {...report,unresolved_positions:open};
  }
  const quoteTime=t=>{const d=new Date(t);return Number.isNaN(d.getTime())?'—':d.toLocaleTimeString('en-IN',{timeZone:'Asia/Kolkata',hour12:false});};
  return {indexExit,withMarks,quoteTime,number,money,escape,project,selectDays,metrics,strategyStats,family,notice,columns,exportRow};
});
