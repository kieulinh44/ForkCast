const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'); const vm=require('node:vm');
const {create}=require('../server-state.js');
const state={profile:{},mood:'',craving:'',feedback:[],menuUrl:''};
function auth(fetch){const window={fetch};vm.runInNewContext(fs.readFileSync(require('node:path').join(__dirname,'../auth.js'),'utf8'),{window,globalThis:window,setTimeout,clearTimeout,AbortController});return window.ForkCastAuth;}
test('a stale revision message includes the ordinary other-tab conflict, not just account expiry',async()=>{
 const helper=auth(async()=>({ok:true,json:async()=>({account:null,workspace_nonce:'guest-a'})}));await helper.bootstrap();assert.throws(()=>helper.requireReload(409),/saved data changed in another tab/);
});

test('accounts false leaves the auth helper idle and preserves legacy guest initialization',async()=>{
 let bootstrapCalls=0;global.ForkCastAuth={bootstrap:async()=>{bootstrapCalls++;throw Error('must not bootstrap');},headers:()=>({})};const calls=[];const client=create(async path=>{calls.push(path);return {ok:true,json:async()=>path==='/api/health'?{ok:true,database:{ok:true},features:{accounts:false}}:{state,revision:0}};});try{await client.initialize();assert.equal(bootstrapCalls,0);assert.deepEqual(calls,['/api/health','/api/state']);assert.equal(client.mode,'server');}finally{delete global.ForkCastAuth;}
});
test('failed auth bootstrap never requests state or downgrades server mode to local',async()=>{
 const calls=[];global.ForkCastAuth=auth(async()=>{throw Error('Synthetic network failure');});const client=create(async path=>{calls.push(path);return {ok:true,json:async()=>({ok:true,database:{ok:true},features:{accounts:true}})};});try{await assert.rejects(client.initialize(),/Reload/);assert.deepEqual(calls,['/api/health']);assert.equal(client.mode,'offline');}finally{delete global.ForkCastAuth;}
});
test('bootstrap is idempotent and the nonce is not persisted in browser storage',async()=>{
 let calls=0;const helper=auth(async()=>{calls++;return {ok:true,json:async()=>({account:null,workspace_nonce:'guest-a'})};});assert.equal(helper.initPromise,null);const first=helper.bootstrap();assert.equal(first,helper.bootstrap());await first;assert.equal(helper.initPromise,first);assert.equal(calls,1);assert.deepEqual({...helper.headers()},{'X-ForkCast-Workspace':'guest-a'});
});
test('late state JSON after identity invalidation is rejected with an explicit reload message',async()=>{
 const helper=auth(async()=>({ok:true,json:async()=>({account:null,workspace_nonce:'guest-a'})}));global.ForkCastAuth=helper;let release;let saving=false;
 const client=create(async path=>({ok:true,json:async()=>path==='/api/health'?{ok:true,database:{ok:true},features:{accounts:true}}:saving?await new Promise(r=>release=r):{state,revision:1}}));
 try{await client.initialize();saving=true;const pending=client.save(state);await new Promise(r=>setImmediate(r));assert.throws(()=>helper.requireReload(409));release({state,revision:2});await assert.rejects(pending,/Reload/);assert.equal(client.revision,1);}finally{delete global.ForkCastAuth;}
});
test('health-gated bootstrap resolves identity before state and attaches dynamic workspace headers',async()=>{
 let release;const calls=[];const helper=auth(async(path)=>{calls.push(path);await new Promise(r=>release=r);return {ok:true,json:async()=>({account:{id:'a',email:'sample@example.test',email_verified:false},workspace_nonce:'account-a'})};});
 global.ForkCastAuth=helper;
 const client=create(async(path,options)=>{calls.push([path,options]);return {ok:true,json:async()=>path==='/api/health'?{ok:true,database:{ok:true},features:{accounts:true}}:{state,revision:1}};});
 try{const initializing=client.initialize();await new Promise(r=>setImmediate(r));assert.equal(calls.some(c=>c[0]==='/api/state'),false);assert.equal(typeof release,'function');release();await initializing;assert.equal(calls.find(c=>c[0]==='/api/state')[1].headers['X-ForkCast-Workspace'],'account-a');await client.save(state);assert.equal(calls.at(-1)[1].headers['X-ForkCast-Workspace'],'account-a');assert.deepEqual({...helper.headers()},{'X-ForkCast-Workspace':'account-a'});assert.equal(helper.session.account.id,'a');await helper.initPromise;}finally{delete global.ForkCastAuth;}
});
