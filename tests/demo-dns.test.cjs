const { test } = require('node:test');
const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const path = require('node:path');
const preload = path.resolve(__dirname, 'demo/dns-preload.js');
test('demo DNS preload reaches child Node processes and pins only the assigned host', () => {
  const source = `const dns=require('node:dns'); dns.lookup=(host,options,callback)=>callback(null,'unchanged',4); require(${JSON.stringify(preload)}); dns.lookup('quiet-bird.trycloudflare.com',{all:true},(error,addresses)=>{if(error)throw error; console.log(JSON.stringify(addresses));}); dns.lookup('other.example',{},(error,address)=>console.log(address));`;
  const result = spawnSync(process.execPath, ['-e', source], {encoding:'utf8',env:{...process.env,NODE_OPTIONS:'',FORKCAST_DEMO_TEST_HOST:'quiet-bird.trycloudflare.com',FORKCAST_DEMO_RESOLVED_IPV4:'104.16.231.132'}});
  assert.equal(result.status,0,result.stderr);
  assert.deepEqual(result.stdout.trim().split('\n'),['unchanged','[{"address":"104.16.231.132","family":4}]']);
});
test('demo DNS preload pins the promise resolver used by Playwright dual-stack requests', () => {
  const source = `const dns=require('node:dns'); dns.promises.lookup=async()=>[{address:'unchanged',family:4}]; require(${JSON.stringify(preload)}); (async()=>console.log(JSON.stringify([await dns.promises.lookup('quiet-bird.trycloudflare.com',{all:true,family:4}),await dns.promises.lookup('other.example',{all:true})])))();`;
  const result=spawnSync(process.execPath,['-e',source],{encoding:'utf8',env:{...process.env,NODE_OPTIONS:'',FORKCAST_DEMO_TEST_HOST:'quiet-bird.trycloudflare.com',FORKCAST_DEMO_RESOLVED_IPV4:'104.16.231.132'}});
  assert.equal(result.status,0,result.stderr);
  assert.deepEqual(JSON.parse(result.stdout),[[{address:'104.16.231.132',family:4}],[{address:'unchanged',family:4}]]);
});

test('demo DNS preload rejects loopback rather than bypassing destination validation', () => {
  const result = spawnSync(process.execPath,['-e',`require(${JSON.stringify(preload)})`],{encoding:'utf8',env:{...process.env,NODE_OPTIONS:'',FORKCAST_DEMO_TEST_HOST:'quiet-bird.trycloudflare.com',FORKCAST_DEMO_RESOLVED_IPV4:'127.0.0.1'}});
  assert.notEqual(result.status,0);
  assert.match(result.stderr,/Invalid test-only demo DNS destination/);
});
