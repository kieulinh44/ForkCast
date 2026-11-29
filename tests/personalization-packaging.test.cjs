const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
test('personalization frontend is included in the exclusion-first Docker source package',()=>{
 const root=path.resolve(__dirname,'..');
 const docker=fs.readFileSync(path.join(root,'Dockerfile'),'utf8');
 const ignore=fs.readFileSync(path.join(root,'.dockerignore'),'utf8');
 assert.match(docker,/^COPY .*\bpersonalization\.js\b.* \.\/$/m);
 assert.match(ignore,/^!personalization\.js$/m);
});
