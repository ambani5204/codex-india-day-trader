const {test}=require('node:test');const assert=require('node:assert/strict');const fs=require('node:fs');const path=require('node:path');
const W=path.resolve(__dirname,'../mobile/www'),read=f=>fs.readFileSync(path.join(W,f),'utf8'),js=read('light.js'),html=read('index.html');
test('the screens are display only',()=>{for(const bad of [/\bfetch\(/,/XMLHttpRequest/,/fetchFeed/,/WebSocket/,/\/exit\//,/\/control/,/localStorage/])assert.doesNotMatch(js,bad);});
test('they ship no sample prices or results',()=>{assert.doesNotMatch(js,/\d{4,6}[_ ](CE|PE)/);assert.doesNotMatch(js,/(ltp|bid|net_pnl|entry_price)\s*[:=]\s*-?\d/);assert.doesNotMatch(js,/₹\d{2}/);});
test('the old layout is gone',()=>{for(const old of ['class="phone"','srcBadge','stratCfg','killBtn','tvSheet','calGrid','<style>'])assert.ok(!html.includes(old),old);assert.doesNotMatch(js,/classic/i);});
test('the version on screen is the APK version and both files are packed',()=>{const p=fs.readFileSync(path.resolve(__dirname,'../deploy/prepare_monitor_apk.py'),'utf8');assert.equal(js.match(/VERSION = '([^']+)'/)[1],p.match(/VERSION_NAME = "([^"]+)"/)[1]);assert.ok(p.includes('"light.css"')&&p.includes('"light.js"'));});
