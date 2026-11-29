const {test}=require('node:test');
const assert=require('node:assert/strict');
const {create}=require('../server-state.js');
const state={profile:{},mood:'',craving:'',menuUrl:'',feedback:[]};
test('external mutations adopt only validated envelopes in established server mode',async()=>{
 const client=create(async path=>new Response(JSON.stringify(path==='/api/health'?{ok:true,database:{ok:true}}:{state,revision:2})));
 assert.throws(()=>client.acceptExternal({state,revision:9}),/ready/);
 await client.initialize();
 assert.equal(client.acceptExternal({state,revision:3}).revision,3);
 assert.equal(client.revision,3);
 assert.throws(()=>client.acceptExternal({state:{...state,profile:[]},revision:99}),/invalid/);
 assert.equal(client.revision,3);
});
