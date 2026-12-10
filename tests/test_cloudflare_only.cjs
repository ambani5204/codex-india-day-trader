const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const html=fs.readFileSync('mobile/www/index.html','utf8');
test('all feed names request only the Cloudflare endpoint including offline failures',async()=>{
  const source=html.match(/function fetchFeed\(name\)\{[^}]+\}/)[0];
  const calls=[];const context={CF:'https://algobani-monitor-api.ambanihimanshupatidar.workers.dev/feed/',fetchJson:async urls=>{calls.push([...urls]);return null;}};
  vm.createContext(context);vm.runInContext(source,context);
  for(const name of ['data.json','daily_history.json','archived_history.json','first_goal_report.json']){
    assert.equal(await context.fetchFeed(name),null);
    assert.deepEqual(calls.at(-1),[context.CF+name]);
  }
});
test('old mixed-source cache cannot populate the Cloudflare-only app',()=>{
  assert.ok(!html.includes('algobani.feed.'));
  assert.ok(html.includes('algobani.cloudflare.v1.'));
  assert.ok(!html.includes('raw.githubusercontent.com'));
  assert.ok(!html.includes('api.github.com/repos/'));
});
test('a current D1 read does not establish that the engine is alive',()=>{
  const source=html.slice(html.indexOf('function effectiveSessionStatus('),html.indexOf('function renderSessionStatus('));
  const context={};vm.createContext(context);vm.runInContext(source,context);
  const report={source:'CLOUDFLARE_D1',session_date:'2026-12-10',status:'RUNNING',open_positions:[{}]};
  assert.equal(context.effectiveSessionStatus(report,new Date('2026-12-10T10:00:00+05:30')),'STATUS_UNCONFIRMED');
  assert.equal(context.effectiveSessionStatus({...report,engine_activity_verified:true},new Date('2026-12-10T10:00:00+05:30')),'RUNNING');
  assert.equal(context.effectiveSessionStatus(report,new Date('2026-12-10T16:00:00+05:30')),'RECOVERY_REQUIRED');
});
