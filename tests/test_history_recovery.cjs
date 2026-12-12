const {test}=require('node:test');
const assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const path=require('node:path');
const {spawnSync}=require('node:child_process');
globalThis.crypto=require('node:crypto').webcrypto;
const load=()=>import(pathToFileURL(path.resolve(__dirname,'../cloudflare/worker/src/paper.js')).href);
const fence={PAPER_DATA_EPOCH:'CHG-20261211-0190',PAPER_HISTORY_START:'2026-12-11T06:00:00Z'};
function fixture(date='2026-12-09'){
 const r={trade_id:'recovered-1',source_trade_id:'original-1',session_id:'archive:'+date+':s1',engine_instance_id:null,strategy:'S1',market:'NIFTY',symbol:'NFO:TEST',status:'CLOSED',identity_status:'SOURCE_ID_PRESENT',entry_price:100,exit_price:110,quantity:65,entry_at:date+'T10:00:00+05:30',exit_at:date+'T10:05:00+05:30',exit_reason:'TRAIL',current_stop_loss:null,target:null,gross_pnl:650,charges:50,net_pnl:600,recorded_close:true,realized_pnl_eligible:false,reconciliation_reasons:[],provenance:{source:'ARCHIVE',table:'journal',capital_basis:50000,paper_only:true,source_files:['a.jsonl']}};
 const run={run_id:'run-1',manifest_sha256:'a'.repeat(64),status:'ACTIVE',source_dates_json:JSON.stringify([date]),trade_count:1,event_count:2};
 const trade={trade_id:r.trade_id,run_id:run.run_id,trade_date:date,record_json:JSON.stringify(r)};
 const events=['OPEN','CLOSE'].map((action,i)=>({event_id:'e'+i,run_id:run.run_id,trade_id:r.trade_id,event_sequence:i+1,action,at:i?r.exit_at:r.entry_at,source_hash:'b'.repeat(64),payload_json:'{}'}));
 return {r,run,trade,events};
}
class DB{
 constructor(f){this.f=f;this.native=[];}
 prepare(sql){return {sql};}
 async batch(ss){return ss.map(({sql})=>{let results=[];
 if(sql.startsWith('SELECT * FROM paper_engine_trades'))results=this.native;
 if(sql.startsWith('SELECT * FROM paper_recovery_runs'))results=this.f.run.status==='ACTIVE'?[this.f.run]:[];
 if(sql.startsWith('SELECT t.*'))results=this.f.run.status==='ACTIVE'?[this.f.trade]:[];
 if(sql.startsWith('SELECT e.*'))results=this.f.run.status==='ACTIVE'?this.f.events:[];
 return {success:true,results};});}
}
test('ACTIVE recovery before reset is explicit, imported and repeat reads deduplicate',async()=>{
 const {readDays,feed}=await load(),f=fixture(),env={...fence,PAPER_DB:new DB(f)};
 const days=await readDays(env);assert.equal(days.length,1);const r=days[0].trade_records[0];
 assert.equal(r.source_trade_id,'original-1');assert.equal(r.identity_status,'SOURCE_ID_PRESENT');assert.equal(r.identity_source,'D1_IMPORTED_RECOVERY');assert.equal(r.realized_pnl_eligible,false);assert.equal(r.provenance.inferred,true);assert.equal(r.engine_instance_id,null);
 assert.deepEqual(r.source_record_ids,['e0','e1']);assert.equal(r.stop_updates.length,0);assert.equal(days[0].net_pnl,null);assert.equal(days[0].recorded_net_pnl,600);
 assert.equal((await readDays(env))[0].trade_records.length,1);
 assert.equal((await feed('data.json',new URL('https://test?date=2026-12-09'),env)).date,'2026-12-09');
 await assert.rejects(feed('data.json',new URL('https://test?date=2026-12-08'),env),/NO_RECORDED_SESSION/);
 for(const status of ['STAGED','REVERSED']){f.run.status=status;assert.deepEqual(await readDays(env),[]);await assert.rejects(feed('data.json',new URL('https://test?date=2026-12-09'),env),/NO_RECORDED_SESSION/);}
});
test('same-day 18 native identities and reset guards preserved; collision fails closed',async()=>{
 const {readDays,ingest}=await load(),f=fixture('2026-12-11'),db=new DB(f);
 db.native=Array.from({length:18},(_,i)=>({trade_id:'native-'+i,trade_date:'2026-12-11',engine_instance_id:'engine',session_id:'2',strategy:'S1',market:'NIFTY',symbol:'NFO:TEST',qty:65,entry_price:100,entry_at:'2026-12-11T06:00:00Z',status:'OPEN'}));
 const before=JSON.stringify(db.native),env={...fence,PAPER_DB:db,CF_ENGINE_INGEST_TOKEN:'secret'};
 const day=(await readDays(env))[0];assert.equal(day.trade_records.length,19);assert.equal(day.provenance.live_event_records,18);assert.equal(JSON.stringify(db.native),before);
 await assert.rejects(ingest(new Request('https://test',{method:'POST',headers:{Authorization:'Bearer secret'},body:JSON.stringify({schema_version:1,events:[{event_id:'old',trade_id:'old',engine_instance_id:'e',session_id:'1',event_sequence:1,action:'OPEN',at:'2026-12-09T10:00:00Z',paper_only:true,strategy:'S1',market:'NIFTY',symbol:'NFO:TEST',side:1,qty:65,entry_premium:100}]})}),env),/EVENT_BEFORE_HISTORY_START/);
 db.native[0].trade_id=f.trade.trade_id;await assert.rejects(readDays(env),/D1_IDENTITY_CONFLICT/);
 await assert.rejects(readDays({...env,PAPER_HISTORY_START:undefined}),/RESET_EPOCH_NOT_CONFIGURED/);
});
test('corrupt counts, records, hashes and lifecycle fail closed',async()=>{
 const {readDays}=await load();
 const edits=[f=>f.run.trade_count++,f=>f.run.event_count++,f=>f.run.manifest_sha256='bad',f=>f.events[0].source_hash='bad',f=>f.events[1].event_sequence=4,f=>f.events[1].action='OPEN',f=>f.events[1].run_id='other',f=>f.trade.record_json='{',f=>{f.r.trade_id='other';},f=>{f.r.realized_pnl_eligible=true;},f=>{f.r.quantity='65';},f=>{f.r.entry_at='2026-12-09T10:00:00';},f=>{f.r.net_pnl=999;},f=>f.events[0].payload_json='{"trade_id":"wrong"}',f=>{f.r.gross_pnl=651;f.r.net_pnl=601;},f=>f.run.source_dates_json='["2026-02-30"]'];
 for(const edit of edits){const f=fixture();edit(f);if(f.trade.record_json!=='{')f.trade.record_json=JSON.stringify(f.r);await assert.rejects(readDays({...fence,PAPER_DB:new DB(f)}),/D1_RECOVERY_INVALID/);}
});
test('OPEN remains unresolved; stop history comes only from actual events',async()=>{
 const {readDays}=await load(),f=fixture();Object.assign(f.r,{status:'OPEN',recorded_close:false,exit_price:null,exit_at:null,gross_pnl:null,charges:null,net_pnl:null});f.events.pop();f.run.event_count=1;f.trade.record_json=JSON.stringify(f.r);
 const d=(await readDays({...fence,PAPER_DB:new DB(f)}))[0];assert.equal(d.trades,0);assert.equal(d.open_positions.length,1);
 f.events.push({...f.events[0],event_id:'stop',event_sequence:2,action:'SL_UPDATE',at:'2026-12-09T10:01:00+05:30',payload_json:'{"old_sl":90,"new_sl":95}'});f.run.event_count=2;
 const r=(await readDays({...fence,PAPER_DB:new DB(f)}))[0].trade_records[0];assert.equal(r.stop_updates[0].new_sl,95);
 f.r.current_stop_loss=94;f.trade.record_json=JSON.stringify(f.r);await assert.rejects(readDays({...fence,PAPER_DB:new DB(f)}),/D1_RECOVERY_INVALID/);
});
test('actual SQLite migration enforces staged admission, count activation, immutable evidence and irreversible reversal',()=>{
 const script=String.raw`import sqlite3,pathlib
c=sqlite3.connect(':memory:');c.execute('PRAGMA foreign_keys=ON');c.executescript(pathlib.Path('cloudflare/worker/migrations/0004_paper_history_recovery.sql').read_text())
def rejected(sql):
 try:c.execute(sql)
 except sqlite3.IntegrityError:return
 raise AssertionError(sql)
c.execute("INSERT INTO paper_recovery_runs(run_id,manifest_sha256,status,source_dates_json,trade_count,event_count) VALUES('r',?,'STAGED','[\"2026-12-09\"]',1,1)",('a'*64,))
rejected("UPDATE paper_recovery_runs SET status='ACTIVE' WHERE run_id='r'")
rejected("INSERT OR REPLACE INTO paper_recovery_runs SELECT * FROM paper_recovery_runs")
c.execute("INSERT INTO paper_recovery_trades VALUES('t','r','2026-12-09',json_object('trade_id','t'))")
c.execute("INSERT INTO paper_recovery_events VALUES('e','r','t',1,'OPEN','2026-12-09T10:00:00Z',?,'{}')",('b'*64,))
rejected("INSERT INTO paper_recovery_events SELECT 'duplicate',run_id,trade_id,event_sequence,action,at,source_hash,payload_json FROM paper_recovery_events")
for table in ['paper_recovery_trades','paper_recovery_events']:
 rejected('DELETE FROM '+table)
rejected("UPDATE paper_recovery_trades SET record_json='{}'")
rejected("UPDATE paper_recovery_events SET payload_json='{}'")
rejected('INSERT OR REPLACE INTO paper_recovery_trades SELECT * FROM paper_recovery_trades')
rejected('INSERT OR REPLACE INTO paper_recovery_events SELECT * FROM paper_recovery_events')
rejected("UPDATE paper_recovery_runs SET manifest_sha256='"+'b'*64+"'")
c.execute("UPDATE paper_recovery_runs SET status='ACTIVE'")
rejected("INSERT INTO paper_recovery_trades VALUES('late','r','2026-12-09','{}')")
c.execute("UPDATE paper_recovery_runs SET status='REVERSED'")
rejected("UPDATE paper_recovery_runs SET status='ACTIVE'")
rejected('DELETE FROM paper_recovery_runs')
assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
assert not c.execute('PRAGMA foreign_key_check').fetchall()
print('SQLite recovery lifecycle and integrity OK')`;
 const r=spawnSync('python',['-c',script],{cwd:path.resolve(__dirname,'..'),encoding:'utf8'});assert.equal(r.status,0,r.stderr);assert.match(r.stdout,/integrity OK/);
});

test('real SQLite joined ACTIVE queries drive reader and rollback preserves subsequent native rows',async()=>{
 const f=fixture('2026-12-08');
 const {recoveryQueries}=await import(pathToFileURL(path.resolve(__dirname,'../cloudflare/worker/src/recovery.js')).href);
 const script=String.raw`import sqlite3,pathlib,json,sys
f=json.loads(sys.stdin.read());c=sqlite3.connect(':memory:');c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=ON')
c.executescript(pathlib.Path('cloudflare/worker/migrations/0004_paper_history_recovery.sql').read_text())
c.execute("INSERT INTO paper_recovery_runs(run_id,manifest_sha256,status,source_dates_json,trade_count,event_count) VALUES(?,?,'STAGED',?,?,?)",[f['run'][k] for k in ['run_id','manifest_sha256','source_dates_json','trade_count','event_count']])
c.execute('INSERT INTO paper_recovery_trades VALUES(?,?,?,?)',[f['trade'][k] for k in ['trade_id','run_id','trade_date','record_json']])
for e in f['events']:c.execute('INSERT INTO paper_recovery_events VALUES(?,?,?,?,?,?,?,?)',[e[k] for k in ['event_id','run_id','trade_id','event_sequence','action','at','source_hash','payload_json']])
def read():return [[dict(r) for r in c.execute(q)] for q in f['queries']]
assert read()==[[],[],[]]
c.execute("UPDATE paper_recovery_runs SET status='ACTIVE'");active=read()
c.execute('CREATE TABLE native_fixture(id TEXT PRIMARY KEY,payload TEXT)');c.execute("INSERT INTO native_fixture VALUES('subsequent','unchanged')")
c.execute("UPDATE paper_recovery_runs SET status='REVERSED'");assert read()==[[],[],[]]
assert tuple(c.execute('SELECT * FROM native_fixture').fetchone())==('subsequent','unchanged')
print(json.dumps(active))`;
 const result=spawnSync('python',['-c',script],{cwd:path.resolve(__dirname,'..'),input:JSON.stringify({...f,queries:recoveryQueries}),encoding:'utf8'});assert.equal(result.status,0,result.stderr);
 const rows=JSON.parse(result.stdout),db={prepare(sql){return {sql};},async batch(ss){return ss.map((s,i)=>({success:true,results:i>=8?rows[i-8]:[]}));}};
 const {feed}=await load(),report=await feed('data.json',new URL('https://test?date=2026-12-08'),{...fence,PAPER_DB:db});assert.equal(report.trade_records[0].trade_id,f.r.trade_id);assert.equal(report.engine_activity_verified,false);
});

test('exact conditional SQL package twice is a no-op; conflicts and malformed admission reject',()=>{
 const script=String.raw`import sqlite3,pathlib,json
c=sqlite3.connect(':memory:');c.execute('PRAGMA foreign_keys=ON');c.executescript(pathlib.Path('cloudflare/worker/migrations/0004_paper_history_recovery.sql').read_text())
def rejected(sql,args=()):
 try:c.execute(sql,args)
 except sqlite3.IntegrityError:return
 raise AssertionError(sql)
for dates in ['["2026-02-30"]','["2026-12-09","2026-12-09"]','[4]']:
 rejected("INSERT INTO paper_recovery_runs(run_id,manifest_sha256,status,source_dates_json,trade_count,event_count) VALUES('bad',?,'STAGED',?,0,0)",('a'*64,dates))
run=('r','a'*64,'STAGED','["2026-12-09"]',1,1)
trade=('t','r','2026-12-09',json.dumps({'trade_id':'t'}))
event=('e','r','t',1,'OPEN','2026-12-09T10:00:00Z','b'*64,'{}')
def exact(table,columns,row):
 names=columns.split(',');sql='INSERT INTO '+table+'('+columns+') SELECT '+','.join('?' for _ in row)+' WHERE NOT EXISTS(SELECT 1 FROM '+table+' WHERE '+' AND '.join(k+' IS ?' for k in names if k!='status')+')'
 c.execute(sql,tuple(row)+tuple(v for k,v in zip(names,row) if k!='status'))
def package():
 exact('paper_recovery_runs','run_id,manifest_sha256,status,source_dates_json,trade_count,event_count',run)
 exact('paper_recovery_trades','trade_id,run_id,trade_date,record_json',trade)
 exact('paper_recovery_events','event_id,run_id,trade_id,event_sequence,action,at,source_hash,payload_json',event)
 c.execute("UPDATE paper_recovery_runs SET status='ACTIVE' WHERE run_id='r' AND status='STAGED'")
package();changes=c.total_changes;package();assert c.total_changes==changes
rejected("INSERT INTO paper_recovery_trades VALUES('wrong','r','2026-12-08',json_object('trade_id','wrong'))")
try:exact('paper_recovery_trades','trade_id,run_id,trade_date,record_json',trade[:-1]+(json.dumps({'trade_id':'t','changed':True}),))
except sqlite3.IntegrityError:pass
else:raise AssertionError('changed replay accepted')
c.execute("UPDATE paper_recovery_runs SET status='REVERSED'");rejected("UPDATE paper_recovery_runs SET status='ACTIVE'")
# A correctly shaped count-matched batch with an unaware event cannot activate.
c.execute("INSERT INTO paper_recovery_runs(run_id,manifest_sha256,status,source_dates_json,trade_count,event_count) VALUES('b',?,'STAGED','[\"2026-12-09\"]',1,1)",('c'*64,))
c.execute("INSERT INTO paper_recovery_trades VALUES('u','b','2026-12-09',json_object('trade_id','u'))")
c.execute("INSERT INTO paper_recovery_events VALUES('v','b','u',1,'OPEN','2026-12-09T10:00:00',?,'{}')",('d'*64,))
rejected("UPDATE paper_recovery_runs SET status='ACTIVE' WHERE run_id='b'")
print('conditional exact replay and activation guards OK')`;
 const r=spawnSync('python',['-c',script],{cwd:path.resolve(__dirname,'..'),encoding:'utf8'});assert.equal(r.status,0,r.stderr);
});
test('native economic and source identity collisions reject despite different recovery IDs',async()=>{
 const {readDays}=await load();for(const sourceMatch of [true,false]){const f=fixture(),db=new DB(f);db.native=[{trade_id:sourceMatch?f.r.source_trade_id:'different',strategy:f.r.strategy,market:f.r.market,symbol:f.r.symbol,qty:f.r.quantity,entry_price:f.r.entry_price,entry_at:f.r.entry_at,trade_date:'2026-12-09',status:'OPEN'}];await assert.rejects(readDays({...fence,PAPER_DB:db}),/D1_IDENTITY_CONFLICT/);}
});

test('STAGED review batches reverse without activation or completeness and retain immutable evidence',async()=>{
 const script=String.raw`import sqlite3,pathlib
c=sqlite3.connect(':memory:');c.execute('PRAGMA foreign_keys=ON');c.executescript(pathlib.Path('cloudflare/worker/migrations/0004_paper_history_recovery.sql').read_text())
c.execute("INSERT INTO paper_recovery_runs(run_id,manifest_sha256,status,source_dates_json,trade_count,event_count) VALUES('review',?,'STAGED','[\"2026-12-10\"]',188,625)",('a'*64,))
c.execute("INSERT INTO paper_recovery_trades VALUES('t','review','2026-12-10',json_object('trade_id','t'))")
c.execute("INSERT INTO paper_recovery_events VALUES('e','review','t',1,'OPEN','2026-12-10T10:00:00Z',?,'{}')",('b'*64,))
c.execute("UPDATE paper_recovery_runs SET status='REVERSED' WHERE run_id='review' AND status='STAGED'")
assert c.execute("SELECT status FROM paper_recovery_runs").fetchone()[0]=='REVERSED'
assert c.execute('SELECT count(*) FROM paper_recovery_trades').fetchone()[0]==1
assert c.execute('SELECT count(*) FROM paper_recovery_events').fetchone()[0]==1
for sql in ["UPDATE paper_recovery_runs SET status='ACTIVE'", "UPDATE paper_recovery_runs SET status='STAGED'",'DELETE FROM paper_recovery_trades','DELETE FROM paper_recovery_events']:
 try:c.execute(sql)
 except sqlite3.IntegrityError:pass
 else:raise AssertionError(sql)
assert not c.execute('PRAGMA foreign_key_check').fetchall()
assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
print('STAGED reversal retained evidence; reactivation rejected')`;
 const result=spawnSync('python',['-c',script],{cwd:path.resolve(__dirname,'..'),encoding:'utf8'});assert.equal(result.status,0,result.stderr);
 const {readDays}=await load(),f=fixture('2026-12-10');f.run.status='STAGED';const env={...fence,PAPER_DB:new DB(f)};assert.deepEqual(await readDays(env),[]);f.run.status='REVERSED';assert.deepEqual(await readDays(env),[]);
});
