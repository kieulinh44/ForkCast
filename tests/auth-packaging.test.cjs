const {test}=require('node:test');const assert=require('node:assert/strict');const fs=require('node:fs');const path=require('node:path');
const read=name=>fs.readFileSync(path.join(__dirname,'..',name),'utf8');
test('auth bootstrap is packaged in preview and Docker allowlists before app consumers',()=>{
 assert.match(read('scripts/preview.py'),/['"]\/auth\.js['"]/);assert.match(read('Dockerfile'),/COPY[^\n]*\bauth\.js\b/);assert.match(read('.dockerignore'),/^!auth\.js$/m);
 const html=read('index.html');for(const name of ['app.js','menu-flow.js','personalization.js'])assert.ok(html.indexOf('src="auth.js"')<html.indexOf(`src="${name}"`));
});
