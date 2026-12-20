// Pure VM regression: no live server, library, keychain, or model.
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
const nodes = new Map();
const $ = k => {
 if (!nodes.has(k)) nodes.set(k,{value:'',textContent:'',innerHTML:'',focus(){this.focused=true}});
 return nodes.get(k);
};
let route;
const sandbox = {
 $, console, Date, clearTimeout,
 setTimeout:(fn,ms)=>setTimeout(fn,ms===800?0:ms),
 history:{replaceState(_a,_b,hash){route=hash}},
 esc:String, btn:(a,t)=>a+': '+t, empty:String,
 model:()=>false, notice:()=>{}, api:async()=>({messages:[]}),
};
vm.createContext(sandbox);
vm.runInContext('let token=1; const db={};'+fs.readFileSync(path.join(__dirname,'../web/assistant.js'),'utf8'),sandbox);
vm.runInContext(`
 qa={serial:1,version:0,busy:false,polling:false,indexIssue:'',messages:[],
     all:[{key:'ok',title:'Ready paper',authors:[]},{key:'bad',title:'Missing paper',authors:[]}],
     selected:new Set(['ok','bad']),missingScope:new Set(['deleted']),
     state:{running:false,keys:['ok'],documents:1,chunks:1,error:'failed'}};
 const originalDraw=drawPapers;
 drawThread=()=>{};
 drawPapers();
`,sandbox);
assert.equal($('[data-act="ask"]').disabled,true);
assert.match($('#qaError').textContent,/Missing paper/);
assert.match($('#qaRecovery').innerHTML,/indexed-subset/);
$('#ask').value='draft stays';
(async()=>{
 await vm.runInContext('qaAction("indexed-subset",{})',sandbox);
 assert.equal(route,'#chat/ok');
 assert.equal($('#ask').value,'draft stays');
 assert.equal($('[data-act="ask"]').disabled,false);
 assert.equal(vm.runInContext('qa.missingScope.size',sandbox),0);
 // Missing selected article on an idle index resolves to a terminal error and
 // presents retry, keeping the selected article and the question unmodified.
 vm.runInContext('qa.selected.add("bad");qa.state.running=true;',sandbox);
 let reads=0;
 sandbox.api=async()=>{++reads;return {running:false,keys:['ok'],documents:1,chunks:1,error:'Index failed'}};
 await vm.runInContext('pollIndex(qa)',sandbox);
 assert.equal(reads,1);
 assert.match($('#qaError').textContent,/Index failed/);
 assert.equal($('[data-act="reindex"]').disabled,false);
 assert.equal($('#ask').value,'draft stays');
 // A late completion after leaving a page must not touch the new page.
 sandbox.api=async()=>{vm.runInContext('token=2',sandbox);return {running:false,keys:['ok','bad']}};
 await vm.runInContext('pollIndex(qa)',sandbox);
 assert.equal(vm.runInContext('qa.state.keys.length',sandbox),1);
 console.log('PASS: explicit indexed subset, draft preservation, terminal retry, stale poll.');
})().catch(err=>{console.error(err);process.exitCode=1});
