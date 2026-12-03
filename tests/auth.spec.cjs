const {test,expect}=require('@playwright/test');
const fs=require('node:fs/promises');const path=require('node:path');
// All API and asset traffic is fulfilled locally: no app server or models.
async function setup(page,{account=null,preview=false,holdSession=false,accounts=true}={}){
 const api={account,nonce:account?'account-a':'guest-a',calls:[],fail:0,sessionRoute:null,preview,state:{profile:{},mood:'',craving:'',feedback:[],menuUrl:'',menuUrls:[]},revision:2};
 api.session=()=>({account:api.account,workspace_nonce:api.nonce});
 await page.route('http://forkcast.test/**',async r=>{
  const p=new URL(r.request().url()).pathname,method=r.request().method();
  if(!p.startsWith('/api/')){try{return await r.fulfill({body:await fs.readFile(path.join(__dirname,'..',p==='/'?'index.html':p)),contentType:p.endsWith('.js')?'text/javascript':p.endsWith('.css')?'text/css':p.endsWith('.svg')?'image/svg+xml':'text/html'});}catch{return r.fulfill({status:404,body:''});}}
  api.calls.push({p,method,headers:r.request().headers(),body:method==='GET'?null:r.request().postDataJSON()});
  if(p==='/api/health')return r.fulfill(preview?{status:404,json:{}}:{json:{ok:true,database:{ok:true,schema_version:5},features:{accounts,preference_learning:true},services:{}}});
  if(p==='/api/auth/session'){if(holdSession){api.sessionRoute=r;return;}return r.fulfill({json:api.session()});}
  if(p.startsWith('/api/auth/')){
   if(api.fail)return r.fulfill({status:api.fail,json:{detail:'Do not expose server detail'}});
   const body=r.request().postDataJSON();const empty={profile:{},mood:'',craving:'',feedback:[],menuUrl:'',menuUrls:[]};
   api.state=p.endsWith('login')?(api.accountState||empty):p.endsWith('register')&&body.transfer_guest?api.state:empty;
   api.account=p.endsWith('logout')?null:{id:'account-a',email:'sample@example.test',email_verified:false};api.nonce=api.account?'new-account-a':'new-guest';return r.fulfill({json:api.session()});
  }
  if(p==='/api/state'){if(method==='PUT'){api.state=r.request().postDataJSON().state;api.revision++;}if(method==='DELETE'){api.state={profile:{},mood:'',craving:'',feedback:[],menuUrl:'',menuUrls:[]};api.revision++;}return r.fulfill({json:{state:api.state,revision:api.revision}});}
  if(p==='/api/menu')return r.fulfill({json:{menu:null,menu_revision:0,state_revision:api.revision,recommendations:null,context_changed:false}});
  if(p==='/api/personalization')return r.fulfill({json:{state_revision:api.revision,personalization_revision:0,reviews:[],preferences:[]}});
  if(p==='/api/menu/import-jobs/active')return r.fulfill({json:{job:null}});
  return r.fulfill({status:404,json:{}});
 });
 await page.goto('http://forkcast.test/#mood');
 if(!holdSession)await expect.poll(()=>page.evaluate(()=>window.ForkCastApp?.ready&&!window.ForkCastApp.busy)).toBe(true);
 return api;
}
async function open(page){await page.locator('#account-toggle').click();await expect(page.locator('#account-panel')).toBeVisible();}
async function credentials(page){await page.locator('#account-email').fill('sample@example.test');await page.locator('#account-password').fill('sample-password-12345');}

test('account copy is concise and password limits remain compatible with existing accounts',async({page})=>{
 const api=await setup(page);await open(page);
 await expect(page.locator('#account-title')).toHaveText('Sign in');
 await expect(page.locator('#account-help')).toHaveText('Sign in to return to your saved meals and preferences.');
 await expect(page.locator('#account-help')).not.toContainText(/workspace|unverified identifiers|sample credentials/);
 await expect(page.locator('#account-password')).toHaveAttribute('maxlength','128');
 await expect(page.locator('#account-password-help')).not.toContainText('128');
 await page.locator('#account-register-mode').click();await expect(page.locator('#account-title')).toHaveText('Create account');
 await expect(page.locator('#account-password-help')).toContainText('At least 6 characters');await expect(page.locator('#account-transfer')).not.toBeChecked();
 await expect(page.locator('#account-info')).toHaveJSProperty('open',false);
 expect(api.calls.filter(c=>c.method==='POST')).toHaveLength(0);
});

test('password visibility never submits or changes the password and resets when closing or switching modes',async({page})=>{
 const api=await setup(page);await open(page);const password=page.locator('#account-password');await password.fill('  sample passphrase for testing  ');
 await page.getByRole('button',{name:'Show password',exact:true}).click();await expect(password).toHaveAttribute('type','text');await expect(password).toHaveValue('  sample passphrase for testing  ');
 await page.getByRole('button',{name:'Hide password',exact:true}).click();await expect(password).toHaveAttribute('type','password');
 await page.getByRole('button',{name:'Show password',exact:true}).click();await page.locator('#account-register-mode').click();await expect(password).toHaveAttribute('type','password');await expect(password).toHaveValue('');
 await password.fill('sample-only-password');await page.getByRole('button',{name:'Show password',exact:true}).click();await page.locator('#account-close').click();await open(page);await expect(password).toHaveAttribute('type','password');await expect(password).toHaveValue('');
 expect(api.calls.filter(c=>c.method==='POST')).toHaveLength(0);
});

test('continue as guest closes the account panel without changing identity or dining input',async({page})=>{
 const api=await setup(page);await page.locator('[name=craving]').fill('Keep my guest lunch');await open(page);await page.locator('#account-guest').click();
 await expect(page.locator('#account-panel')).toBeHidden();await expect(page.locator('[name=craving]')).toHaveValue('Keep my guest lunch');expect(api.calls.filter(c=>c.method!=='GET')).toHaveLength(0);
});

test('a 128-character password is submitted intact rather than shortened by the presentation',async({page})=>{
 const api=await setup(page);api.fail=401;await open(page);await page.locator('#account-email').fill('sample@example.test');const password='x'.repeat(128);await page.locator('#account-password').fill(password);page.on('dialog',d=>d.accept());await page.locator('#account-submit').click();await expect(page.locator('#account-message')).toContainText('Sign-in failed');expect(api.calls.find(c=>c.p==='/api/auth/login').body.password).toBe(password);
});

for(const width of [320,390,768,1440])test(`sign-in and registration keep aligned single-column controls at ${width}px`,async({page})=>{
 await page.setViewportSize({width,height:950});const api=await setup(page);await open(page);
 for(const mode of ['login','register']){
  await page.locator(`#account-${mode}-mode`).click();
  const geometry=await page.evaluate(()=>{const rect=id=>{const r=document.getElementById(id).getBoundingClientRect();return {x:r.x,y:r.y,right:r.right,bottom:r.bottom,width:r.width,height:r.height};};const header=document.querySelector('#account-panel .section-heading').getBoundingClientRect();return {panel:rect('account-panel'),email:rect('account-email'),password:rect('account-password'),toggle:rect('account-password-toggle'),submit:rect('account-submit'),title:rect('account-title'),close:rect('account-close'),headerHeight:header.height,overflow:document.documentElement.scrollWidth>innerWidth};});
  expect(geometry.overflow).toBe(false);expect(geometry.panel.width).toBeLessThanOrEqual(561);expect(Math.abs(geometry.email.x-geometry.password.x)).toBeLessThan(1);expect(Math.abs(geometry.email.width-geometry.password.width)).toBeLessThan(1);expect(geometry.password.y).toBeGreaterThan(geometry.email.bottom);expect(geometry.toggle.x).toBeGreaterThan(geometry.password.x);expect(geometry.toggle.right).toBeLessThanOrEqual(geometry.password.right);expect(geometry.toggle.height).toBeGreaterThanOrEqual(44);expect(geometry.close.width).toBeGreaterThanOrEqual(44);expect(geometry.headerHeight).toBeLessThanOrEqual(Math.max(geometry.title.height,geometry.close.height)+1);expect(geometry.submit.right).toBeLessThan(geometry.panel.right);expect(geometry.submit.y).toBeGreaterThan(geometry.password.bottom);
 }
 expect(api.calls.filter(c=>c.method==='POST')).toHaveLength(0);
});
test('authenticated menu, personalization and import recovery GETs carry workspace identity',async({page})=>{
 const api=await setup(page,{account:{id:'a',email:'sample@example.test',email_verified:false}});
 await expect.poll(()=>api.calls.filter(c=>['/api/menu','/api/personalization','/api/menu/import-jobs/active'].includes(c.p)).length).toBeGreaterThanOrEqual(3);
 for(const call of api.calls.filter(c=>c.p!=='/api/health'&&c.p!=='/api/auth/session'))expect(call.headers['x-forkcast-workspace'],call.p).toBe('account-a');
});
test('expired menu session requires explicit reload, never AI retry or silent guest write',async({page})=>{
 await setup(page,{account:{id:'a',email:'sample@example.test',email_verified:false}});let reads=0;
 await page.route('**/api/menu',r=>{reads++;return r.fulfill({status:401,json:{detail:'expired'}});});
 await page.evaluate(()=>document.getElementById('retry-menu').click());
 await expect(page.locator('#workflow-message')).toContainText('Session expired');
 await expect(page.locator('#workflow-message')).toContainText('Reload');
 await expect.poll(()=>page.evaluate(()=>window.ForkCastApp.ready)).toBe(false);
 await page.waitForTimeout(900);expect(reads).toBe(1);
});
test('BFCache restore reboots identity before old editor can be used',async({page})=>{
 const api=await setup(page,{account:{id:'a',email:'sample@example.test',email_verified:false}});await page.locator('[name=craving]').fill('Old account draft');const before=api.calls.filter(c=>c.p==='/api/auth/session').length;
 api.account=null;api.nonce='guest-after-logout';
 await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})));
 await expect.poll(()=>api.calls.filter(c=>c.p==='/api/auth/session').length).toBeGreaterThan(before);
 await expect(page.locator('[name=craving]')).toHaveValue('');expect(api.calls.filter(c=>c.method!=='GET')).toEqual([]);
});
test('cross-tab identity signal locks old drafts and discards unrelated pending menu and history reads',async({page})=>{
 const api=await setup(page,{account:{id:'a',email:'sample@example.test',email_verified:false}});await page.locator('[name=craving]').fill('Keep my old draft');const held=[];
 await page.route('**/api/menu',r=>{held.push(r);});await page.route('**/api/personalization',r=>{held.push(r);});
 await page.evaluate(()=>{document.getElementById('retry-menu').click();window.dispatchEvent(new Event('forkcast:saved'));});await expect.poll(()=>held.length).toBeGreaterThanOrEqual(2);
 await page.evaluate(()=>{const sender=new BroadcastChannel('forkcast-identity');sender.postMessage('changed');setTimeout(()=>sender.close(),100);});
 await expect.poll(()=>page.evaluate(()=>window.ForkCastApp.ready)).toBe(false);
 for(const r of held){const p=new URL(r.request().url()).pathname;await r.fulfill({json:p==='/api/menu'?{menu:{restaurant_name:'Stale secret menu',currency:null,source:'manual',reviewed:true,items:[],warnings:[]},menu_revision:0,state_revision:2,recommendations:null,context_changed:false}:{state_revision:2,personalization_revision:0,reviews:[{id:'old',dish:'Stale secret review',notes:'Old account note',rating:4,restaurant_name:'Old',origin:'manual',created_at:1,updated_at:1}],preferences:[]}}).catch(()=>{});}
 await expect(page.locator('[name=craving]')).toHaveValue('Keep my old draft');await expect(page.locator('#restaurant-name')).not.toHaveValue('Stale secret menu');await expect(page.locator('#feedback-list')).not.toContainText('Stale secret review');await expect(page.locator('#mood-form button[type=submit]')).toBeDisabled();expect(api.calls.filter(c=>c.method!=='GET')).toEqual([]);
});
test('sign-in fully reloads into account-owned workspace with honest storage copy and no guest merge',async({page})=>{
 const api=await setup(page);await page.locator('[name=craving]').fill('Unsaved guest craving');await open(page);await credentials(page);await expect(page.locator('#account-transfer-label')).toBeHidden();let warning='';page.on('dialog',d=>{warning=d.message();return d.accept();});const before=api.calls.filter(c=>c.p==='/api/auth/session').length;await page.locator('#account-submit').click();
 await expect.poll(()=>api.calls.filter(c=>c.p==='/api/auth/session').length).toBeGreaterThan(before);await expect(page.locator('[name=craving]')).toHaveValue('');expect(warning).toContain('Unsaved dining edits');expect(api.calls.find(c=>c.p==='/api/auth/login').body).toEqual({email:'sample@example.test',password:'sample-password-12345'});
 await page.goto('http://forkcast.test/#system');await expect(page.locator('#guest-storage-description')).toContainText('account');await expect(page.locator('#guest-storage-description')).not.toContainText('There are no accounts');await expect(page.getByRole('heading',{name:'Your account workspace',exact:true})).toBeVisible();await open(page);await expect(page.locator('#account-status')).toHaveText('Signed in as sample@example.test');await expect(page.locator('#account-title')).toHaveText('Your account');await expect(page.locator('#account-form')).toBeHidden();await expect(page.locator('#account-guest')).toBeHidden();await page.locator('#account-info > summary').click();await expect(page.locator('#account-info')).toContainText('Email verification and password recovery aren’t available.');
});
test('account panel stays keyboard-usable at 320px with a compact transfer checkbox',async({page},testInfo)=>{
 await page.setViewportSize({width:320,height:850});await setup(page);await open(page);await expect(page.locator('#account-close')).toBeFocused();await page.locator('#account-register-mode').click();
 expect(await page.locator('#account-transfer').evaluate(e=>e.getBoundingClientRect().width)).toBeLessThanOrEqual(26);
 for(const route of ['overview','profile','mood','menu','picks','feedback','preferences','system']){await page.evaluate(route=>location.hash=route,route);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),route).toBe(true);}
 await page.screenshot({path:testInfo.outputPath('account-320.png'),fullPage:true});await page.locator('#account-email').focus();await page.keyboard.press('Escape');await expect(page.locator('#account-panel')).toBeHidden();await expect(page.locator('#account-toggle')).toBeFocused();
});
test('account actions stay disabled throughout meal photo preparation and release on completion',async({page})=>{
 await page.addInitScript(()=>{const decode=HTMLImageElement.prototype.decode;HTMLImageElement.prototype.decode=async function(){await decode.call(this);await new Promise(r=>window.releaseAuthPhoto=r);};});
 const api=await setup(page);await page.evaluate(()=>location.hash='feedback');await open(page);await credentials(page);
 await page.locator('#meal-gallery').setInputFiles({name:'sample.png',mimeType:'image/png',buffer:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=','base64')});
 await expect.poll(()=>page.evaluate(()=>window.ForkCastApp.mealPhotoProcessing)).toBe(true);await expect(page.locator('#account-submit')).toBeDisabled();await page.locator('#account-form').evaluate(f=>f.dispatchEvent(new Event('submit',{cancelable:true})));expect(api.calls.filter(c=>c.p==='/api/auth/login')).toHaveLength(0);
 await expect.poll(()=>page.evaluate(()=>typeof window.releaseAuthPhoto)).toBe('function');await page.evaluate(()=>window.releaseAuthPhoto());await expect(page.locator('#account-submit')).toBeEnabled();
});
test('delayed first session never loads state with the wrong identity',async({page})=>{
 const api=await setup(page,{holdSession:true,account:{id:'a',email:'sample@example.test',email_verified:false}});await expect.poll(()=>!!api.sessionRoute).toBe(true);expect(api.calls.filter(c=>c.p==='/api/state')).toHaveLength(0);await api.sessionRoute.fulfill({json:api.session()});await expect.poll(()=>page.evaluate(()=>window.ForkCastApp.ready)).toBe(true);expect(api.calls.find(c=>c.p==='/api/state').headers['x-forkcast-workspace']).toBe('account-a');
});
for(const failure of ['network','malformed'])test(`auth bootstrap ${failure} fails closed without browser draft fallback`,async({page})=>{
 await page.addInitScript(()=>localStorage.setItem('forkcast.draft.v1',JSON.stringify({profile:{name:'Do not restore'},craving:'Private browser draft',mood:'',feedback:[],menuUrl:''})));
 const api=await setup(page,{holdSession:true});await expect.poll(()=>!!api.sessionRoute).toBe(true);if(failure==='network')await api.sessionRoute.abort();else await api.sessionRoute.fulfill({json:{account:null,workspace_nonce:null}});
 await expect.poll(()=>page.evaluate(()=>window.ForkCastApp.mode)).toBe('offline');expect(api.calls.filter(c=>c.p==='/api/state')).toHaveLength(0);await expect(page.locator('[name=craving]')).toHaveValue('');await open(page);await expect(page.locator('#account-submit')).toBeDisabled();
});
test('static preview disables accounts without attempting session bootstrap',async({page})=>{
 const api=await setup(page,{preview:true});await open(page);await expect(page.locator('#account-status')).toContainText('Browser-only preview');await expect(page.locator('#account-submit')).toBeDisabled();expect(api.calls.filter(c=>c.p.startsWith('/api/auth/'))).toHaveLength(0);await page.locator('[name=craving]').fill('Preview soup');
});
for(const status of [401,422,429,503])test(`rejected sign-in ${status} retains dining edits and unlocks without leaking server detail`,async({page})=>{
 const api=await setup(page);api.fail=status;await page.locator('[name=craving]').fill('Retain noodles');await open(page);await credentials(page);page.on('dialog',d=>d.accept());await page.locator('#account-submit').click();await expect(page.locator('#account-message')).not.toBeEmpty();await expect(page.locator('#account-message')).not.toContainText('Do not expose server detail');await expect(page.locator('#account-submit')).toBeEnabled();await expect(page.locator('[name=craving]')).toHaveValue('Retain noodles');await expect(page.locator('#account-password')).toHaveValue('');expect(api.calls.filter(c=>c.p==='/api/auth/session')).toHaveLength(1);
});
test('registration transfer is explicit, preserves password spaces and full reload follows success',async({page})=>{
 const api=await setup(page);await open(page);await page.locator('#account-register-mode').click();await credentials(page);await page.locator('#account-password').fill('  sample-password-12345  ');await page.locator('#account-transfer').check();page.on('dialog',d=>d.accept());await page.locator('#account-submit').click();await expect.poll(()=>api.calls.filter(c=>c.p==='/api/auth/session').length).toBe(2);expect(api.calls.find(c=>c.p==='/api/auth/register').body).toEqual({email:'sample@example.test',password:'  sample-password-12345  ',transfer_guest:true,state_revision:2});await expect(page.locator('#account-toggle')).toContainText('Signed in');
});
test('canceled workspace confirmation sends nothing and retains all inputs',async({page})=>{
 const api=await setup(page);await open(page);await credentials(page);page.on('dialog',d=>d.dismiss());await page.locator('#account-submit').click();expect(api.calls.filter(c=>c.p==='/api/auth/login')).toHaveLength(0);await expect(page.locator('#account-password')).toHaveValue('sample-password-12345');await expect(page.locator('#account-submit')).toBeEnabled();
});
test('logout posts empty JSON and reloads a guest without deleting the account',async({page})=>{
 const api=await setup(page,{account:{id:'a',email:'sample@example.test',email_verified:false}});await open(page);await expect(page.locator('#account-modes')).toBeHidden();page.on('dialog',d=>d.accept());await page.locator('#account-logout').click();await expect.poll(()=>api.calls.filter(c=>c.p==='/api/auth/session').length).toBe(2);const logout=api.calls.find(c=>c.p==='/api/auth/logout');expect(logout.body).toEqual({});expect(logout.headers['x-forkcast-workspace']).toBe('account-a');await expect(page.locator('#account-toggle')).toContainText('Guest');expect(api.calls.filter(c=>c.method==='DELETE')).toHaveLength(0);
});
test('clearing account dining data is not an account-delete operation',async({page})=>{
 const api=await setup(page,{account:{id:'a',email:'sample@example.test',email_verified:false}});let warning='';page.on('dialog',d=>{warning=d.message();return d.accept();});await page.locator('#clear-data').click();await expect.poll(()=>api.calls.filter(c=>c.method==='DELETE').length).toBe(1);expect(api.calls.find(c=>c.method==='DELETE').p).toBe('/api/state');expect(warning).toContain('does not delete your account');await expect(page.locator('#account-toggle')).toContainText('Signed in');
});
test('pending shared save blocks authentication and duplicate auth submits',async({page})=>{
 const api=await setup(page);await open(page);await credentials(page);let release;await page.route('**/api/state',r=>{if(r.request().method()==='PUT'){release=()=>r.fulfill({json:{state:api.state,revision:3}});return;}return r.fallback();});await page.locator('[name=craving]').fill('Soup');await page.locator('#mood-form button[type=submit]').click();await expect.poll(()=>!!release).toBe(true);await expect(page.locator('#account-submit')).toBeDisabled();await page.locator('#account-form').evaluate(f=>f.dispatchEvent(new Event('submit',{cancelable:true})));expect(api.calls.filter(c=>c.p==='/api/auth/login')).toHaveLength(0);await release();await expect(page.locator('#account-submit')).toBeEnabled();
});
test('authenticated import start, cancel and polling share identity and keep account actions locked',async({page})=>{
 await setup(page,{account:{id:'a',email:'sample@example.test',email_verified:false}});const calls=[];let started=false,job={id:'synthetic-job',status:'running',phase:'extracting',total_batches:2,completed_batches:0,failed_batches:0,total_pages:2,processed_pages:0,item_count:0,errors:[],cancel_requested:false,committed:false};
 await page.route('**/api/menu/import-jobs**',r=>{const p=new URL(r.request().url()).pathname;calls.push({p,method:r.request().method(),headers:r.request().headers()});if(r.request().method()==='POST'){started=true;if(p.endsWith('/cancel'))job={...job,status:'cancelled',cancel_requested:true};}return r.fulfill({json:{job:started?job:null}});});
 await page.evaluate(()=>location.hash='menu');await page.locator('#menu-url').fill('https://synthetic.example/menu');await expect(page.locator('#import-menu')).toBeEnabled();await open(page);await page.locator('#import-menu').click();await expect(page.locator('#cancel-import')).toBeEnabled();await expect(page.locator('#account-logout')).toBeDisabled();await expect.poll(()=>calls.filter(c=>c.method==='GET'&&!c.p.endsWith('active')).length).toBeGreaterThan(0);await page.locator('#cancel-import').click();await expect(page.locator('#account-logout')).toBeEnabled();
 for(const c of calls){expect(c.headers['x-forkcast-workspace'],c.p).toBe('account-a');if(c.method==='POST'){expect(c.headers['x-forkcast-request']).toBe('1');expect(c.headers['content-type']).toBe('application/json');}}
});
test('stale-tab import poll conflict stops reconnecting and requires explicit reload',async({page})=>{
 await setup(page,{account:{id:'a',email:'sample@example.test',email_verified:false}});let reads=0;const job={id:'synthetic-job',status:'running',phase:'extracting',total_batches:2,completed_batches:0,failed_batches:0,total_pages:2,processed_pages:0,item_count:0,errors:[],cancel_requested:false,committed:false};await page.route('**/api/menu/import-jobs**',r=>{const p=new URL(r.request().url()).pathname;if(p.endsWith('active'))return r.fulfill({json:{job:null}});if(r.request().method()==='POST')return r.fulfill({json:{job}});reads++;return r.fulfill({status:409,json:{detail:'identity changed'}});});await page.evaluate(()=>location.hash='menu');await page.locator('#menu-url').fill('https://synthetic.example/menu');await expect(page.locator('#import-menu')).toBeEnabled();await page.locator('#import-menu').click();await expect(page.locator('#menu-import-status')).toContainText('Reload');await expect.poll(()=>page.evaluate(()=>window.ForkCastApp.ready)).toBe(false);await page.waitForTimeout(2300);expect(reads).toBe(1);
});
for(const width of [390,768,1440])test(`account panel and long email wrap at ${width}px`,async({page},testInfo)=>{
 await page.setViewportSize({width,height:900});await setup(page,{account:{id:'a',email:'verylong'.repeat(25)+'@example.test',email_verified:false}});await open(page);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);await page.screenshot({path:testInfo.outputPath(`account-${width}.png`),fullPage:true});
});
test('successful auth still discards old context when cross-tab notification is unavailable',async({page})=>{
 await page.addInitScript(()=>{const Channel=BroadcastChannel;window.BroadcastChannel=class extends Channel {postMessage(){throw new Error('Synthetic channel failure');}};});const api=await setup(page);await page.locator('[name=craving]').fill('Discard on success');await open(page);await credentials(page);page.on('dialog',d=>d.accept());await page.locator('#account-submit').click();await expect.poll(()=>api.calls.filter(c=>c.p==='/api/auth/session').length).toBe(2);await expect(page.locator('[name=craving]')).toHaveValue('');
});
test('older server accounts=false retains guest saves and never bootstraps auth',async({page})=>{
 const api=await setup(page,{accounts:false});await open(page);await expect(page.locator('#account-submit')).toBeDisabled();await page.locator('[name=craving]').fill('Legacy guest soup');await page.locator('#mood-form button[type=submit]').click();await expect(page.locator('#view-menu')).toBeVisible();expect(api.calls.filter(c=>c.p.startsWith('/api/auth/'))).toHaveLength(0);expect(api.state.craving).toBe('Legacy guest soup');
});
for(const transfer of [false,true])test(`new-account registration transfer=${transfer} reloads only the selected saved guest work`,async({page})=>{
 const api=await setup(page);await page.locator('[name=craving]').fill('Saved guest tomato soup');await page.locator('#mood-form button[type=submit]').click();await expect(page.locator('#view-menu')).toBeVisible();await open(page);await page.locator('#account-register-mode').click();await credentials(page);if(transfer)await page.locator('#account-transfer').check();page.on('dialog',d=>d.accept());await page.locator('#account-submit').click();await expect.poll(()=>api.calls.filter(c=>c.p==='/api/auth/session').length).toBe(2);await page.evaluate(()=>location.hash='mood');await expect(page.locator('[name=craving]')).toHaveValue(transfer?'Saved guest tomato soup':'');expect(api.calls.find(c=>c.p==='/api/auth/register').body.state_revision).toBe(3);
});
test('returning sign-in loads account data, not previously saved guest work',async({page})=>{
 const api=await setup(page);api.accountState={...api.state,craving:'Returning account noodles'};await page.locator('[name=craving]').fill('Saved guest soup');await page.locator('#mood-form button[type=submit]').click();await expect(page.locator('#view-menu')).toBeVisible();await open(page);await credentials(page);page.on('dialog',d=>d.accept());await page.locator('#account-submit').click();await expect.poll(()=>api.calls.filter(c=>c.p==='/api/auth/session').length).toBe(2);await page.evaluate(()=>location.hash='mood');await expect(page.locator('[name=craving]')).toHaveValue('Returning account noodles');expect(api.calls.find(c=>c.p==='/api/auth/login').body).not.toHaveProperty('transfer_guest');
});
test('authenticated canonical feedback mutation carries the workspace header',async({page})=>{
 const api=await setup(page,{account:{id:'a',email:'sample@example.test',email_verified:false}});let call;await page.route('**/api/feedback',r=>{call={headers:r.request().headers(),body:r.request().postDataJSON()};const review={id:'review-a',dish:'Sample soup',rating:4,notes:'Smoky tomato',restaurant_name:'Sample Diner',origin:'manual',created_at:1,updated_at:1};return r.fulfill({json:{state:{...api.state,feedback:[{dish:review.dish,rating:review.rating,notes:review.notes}]},revision:3,personalization:{state_revision:3,personalization_revision:1,reviews:[review],preferences:[]}}});});await page.evaluate(()=>location.hash='feedback');await page.getByLabel('Dish name').fill('Sample soup');await page.getByLabel('Your rating').selectOption('4');await page.getByLabel('Your notes').fill('Smoky tomato');await page.locator('#feedback-form button[type=submit]').click();await expect(page.locator('#feedback-list')).toContainText('Sample soup');expect(call.headers['x-forkcast-workspace']).toBe('account-a');expect(call.headers['x-forkcast-request']).toBe('1');expect(call.body.state_revision).toBe(2);
});
test('malformed successful auth response preserves drafts and requires explicit session reload',async({page})=>{
 await setup(page);await page.locator('[name=craving]').fill('Keep uncertain draft');await open(page);await credentials(page);await page.route('**/api/auth/login',r=>r.fulfill({status:200,contentType:'application/json',body:'not JSON'}));page.on('dialog',d=>d.accept());await page.locator('#account-submit').click();await expect(page.locator('#account-message')).toContainText('Reload');await expect(page.locator('[name=craving]')).toHaveValue('Keep uncertain draft');await expect(page.locator('#account-submit')).toBeEnabled();
});
test('browser Back after sign-out never restores previous account editors',async({page})=>{
 const api=await setup(page,{account:{id:'a',email:'sample@example.test',email_verified:false}});await page.locator('[name=craving]').fill('Previous account unsaved editor');await page.goto('http://forkcast.test/?second-document=1#mood');await expect.poll(()=>page.evaluate(()=>window.ForkCastApp.ready&&!window.ForkCastApp.busy)).toBe(true);await open(page);page.on('dialog',d=>d.accept());await page.locator('#account-logout').click();await expect(page.locator('#account-toggle')).toContainText('Guest');await page.goBack();await expect(page.locator('#account-toggle')).toContainText('Guest');await expect(page.locator('[name=craving]')).toHaveValue('');expect(api.calls.filter(c=>c.method==='PUT')).toHaveLength(0);
});
test('pending authentication holds the global lock and ignores duplicate submits',async({page})=>{
 await setup(page);await page.locator('[name=craving]').fill('Keep dinner');await open(page);await credentials(page);let pending,calls=0;await page.route('**/api/auth/login',r=>{calls++;pending=r;});page.on('dialog',d=>d.accept());await page.locator('#account-form').evaluate(f=>{f.requestSubmit();f.dispatchEvent(new Event('submit',{cancelable:true}));});await expect.poll(()=>!!pending).toBe(true);await expect(page.locator('[name=craving]')).toBeDisabled();expect(calls).toBe(1);await pending.fulfill({status:401,json:{detail:'invalid'}});await expect(page.locator('[name=craving]')).toBeEnabled();await expect(page.locator('[name=craving]')).toHaveValue('Keep dinner');
});
for(const status of [401,409])test(`stale sign-out ${status} keeps dining input and explicitly asks for reload`,async({page})=>{
 const api=await setup(page,{account:{id:'a',email:'sample@example.test',email_verified:false}});api.fail=status;await page.locator('[name=craving]').fill('Keep stale account input');await open(page);page.on('dialog',d=>d.accept());await page.locator('#account-logout').click();await expect(page.locator('#account-message')).toContainText('Reload');await expect(page.locator('#account-logout')).toBeEnabled();await expect(page.locator('[name=craving]')).toHaveValue('Keep stale account input');expect(api.calls.filter(c=>c.p==='/api/auth/session')).toHaveLength(1);
});
test('failed registration preserves dining input, uses explicit transfer default and unlocks',async({page})=>{
 const api=await setup(page);await page.locator('[name=craving]').fill('Smoky tomato soup');await open(page);await page.locator('#account-register-mode').click();await expect(page.locator('#account-transfer')).not.toBeChecked();await credentials(page);api.fail=409;page.on('dialog',d=>d.accept());await page.locator('#account-submit').click();await expect(page.locator('#account-message')).toContainText('could not be created');await expect(page.locator('[name=craving]')).toHaveValue('Smoky tomato soup');await expect(page.locator('#account-submit')).toBeEnabled();const request=api.calls.find(c=>c.p==='/api/auth/register');expect(request.body).toEqual({email:'sample@example.test',password:'sample-password-12345',transfer_guest:false,state_revision:2});expect(request.headers['x-forkcast-workspace']).toBe('guest-a');expect(request.headers['x-forkcast-request']).toBe('1');expect(request.headers['content-type']).toBe('application/json');expect(await page.evaluate(()=>JSON.stringify(localStorage))).not.toContain('sample-password');
});
