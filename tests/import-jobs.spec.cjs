const {test,expect}=require('@playwright/test');
const fs=require('node:fs/promises');const path=require('node:path');
// Synthetic API responses only; no real restaurant, model, or server.
async function setup(page,count=500){
 await page.addInitScript(()=>{window.menuScrolls=[];const original=Element.prototype.scrollIntoView;Element.prototype.scrollIntoView=function(options){window.menuScrolls.push({id:this.id,block:options?.block});return original.call(this,options);};});
 const api={revision:1,menu_revision:1,status:0,saves:[],menu:{restaurant_name:'Synthetic catalog',currency:null,source:'manual',reviewed:true,warnings:[],items:Array.from({length:count},(_,i)=>({id:`dish-${i}`,name:`Dish ${i}`,description:`Description ${i}`,price:i%2?null:i,price_note:'',...(i%3?{category:'Mains'}:{})}))}};
 const envelope=()=>({menu:api.menu,menu_revision:api.menu_revision,state_revision:api.revision,recommendations:null,context_changed:false});
 await page.route('http://forkcast.test/**',async r=>{const p=new URL(r.request().url()).pathname;if(p==='/api/health')return r.fulfill({json:{ok:true,database:{ok:true,schema_version:3},services:{}}});if(p==='/api/state')return r.fulfill({json:{state:{profile:{},mood:'',craving:'',feedback:[],menuUrl:api.links?.at(-1) || '',menuUrls:api.links || []},revision:1}});if(p==='/api/menu'){if(r.request().method()==='PUT'){api.saves.push(r.request().postDataJSON());if(api.status)return r.fulfill({status:api.status,json:{detail:'Synthetic failure'}});api.menu={...api.menu,...api.saves.at(-1).menu,reviewed:true};api.menu_revision++;}return r.fulfill({json:envelope()});}if(p.startsWith('/api/'))return r.fulfill({status:404,json:{}});const file=path.join(__dirname,'..',p==='/'?'index.html':p);return r.fulfill({body:await fs.readFile(file),contentType:p.endsWith('.js')?'text/javascript':p.endsWith('.css')?'text/css':p.endsWith('.svg')?'image/svg+xml':'text/html'});});const startupCheck=page.waitForResponse(response=>new URL(response.url()).pathname==='/api/menu/import-jobs/active');await page.goto('http://forkcast.test/#menu');await startupCheck;await expect.poll(()=>page.evaluate(()=>window.ForkCastApp?.ready&&!window.ForkCastApp.busy)).toBe(true);return api;
}

for(const [code,expected] of [['source_unreadable','No readable dishes were found'],['website_unavailable','restaurant website could not be accessed'],['menu_service_busy','menu-reading AI service is busy'],['menu_service_timeout','took too long to respond'],['toString','This menu could not be read']])test(`failed import ${code} shows a safe specific message without changing the saved menu`,async({page})=>{
 const api=await setup(page,40);let posts=0;
 await page.route('**/api/menu/import-jobs**',r=>{if(r.request().method()==='POST'){posts++;return r.fulfill({status:202,json:{job:{...summary('failed'),failure_code:code,failed_batches:1,errors:[{batch_id:'synthetic',detail:'Sanitized import failure.'}]}}});}return r.fulfill({json:{job:null}});});
 page.on('dialog',d=>d.accept());await page.locator('#menu-url').fill('https://synthetic.example/menu');await page.locator('#import-menu').click();
 await expect(page.locator('#menu-import-status')).toContainText(expected);await expect(page.locator('#save-reviewed')).toBeEnabled();await expect(page.locator('#menu-url')).toHaveValue('https://synthetic.example/menu');expect(api.menu.restaurant_name).toBe('Synthetic catalog');expect(posts).toBe(1);
});

test('synthetic reload reconnects with GET only and committed completion refreshes current menu',async({page})=>{
 const api=await setup(page,40);const calls=[];let job=summary();await page.route('**/api/menu/import-jobs**',async r=>{calls.push(r.request().method());return r.fulfill({json:{job}});});await page.reload();await expect(page.locator('#cancel-import')).toBeEnabled();expect(await page.evaluate(()=>window.menuScrolls)).toEqual([]);await expect(page.locator('#save-reviewed')).toBeDisabled();job={...job,status:'complete',committed:true};api.menu={...api.menu,restaurant_name:'Current committed menu',reviewed:false,source:'website',source_url:'https://synthetic.example/menu',source_requested_url:'https://synthetic.example/menu',source_type:'html',source_discovered:false};api.menu_revision++;
 await expect(page.locator('#restaurant-name')).toHaveValue('Current committed menu');await expect(page.locator('#save-reviewed')).toBeEnabled();expect(calls.every(method=>method==='GET')).toBe(true);await expect(page.locator('#continue-menu')).toBeDisabled();
});
test('synthetic saved Read preserves typed URL, blocks duplicate writes, and clearing resets retry',async({page})=>{
 const api=await setup(page,40);api.links=['https://synthetic.example/saved'];let job=null;const posts=[];await page.route('**/api/menu/import-jobs**',async r=>{const pathname=new URL(r.request().url()).pathname;if(r.request().method()==='POST'){posts.push(r.request().postDataJSON());job=summary();}return r.fulfill({json:{job}});});await page.reload();await page.locator('#saved-restaurants > summary').click();await expect(page.locator('[data-read-menu-url]')).toBeEnabled();await page.locator('#menu-url').fill('https://synthetic.example/typed');page.on('dialog',d=>d.accept());await page.locator('[data-read-menu-url]').evaluate(b=>{b.click();b.click();});await expect(page.locator('#cancel-import')).toBeEnabled();await expect(page.locator('[data-remove-menu-url]')).toBeDisabled();await expect(page.locator('[data-read-menu-url]')).toBeDisabled();await page.locator('#manual-menu').dispatchEvent('click');await expect(page.locator('.catalog-row')).toHaveCount(10);expect(posts).toEqual([{url:'https://synthetic.example/saved',menu_revision:1,state_revision:1}]);await expect(page.locator('#menu-url')).toHaveValue('https://synthetic.example/typed');job={...job,status:'failed'};await expect(page.locator('#retry-import')).toBeEnabled();await page.evaluate(()=>window.dispatchEvent(new Event('forkcast:cleared')));await expect(page.locator('#retry-import')).toBeHidden();await expect(page.locator('#menu-import-status')).toHaveText('');
});
test('synthetic lost start response reconnects through latest GET without another model POST',async({page})=>{
 await setup(page,40);let posts=0,latestGets=0;let created=false;let job=summary();await page.route('**/api/menu/import-jobs**',async r=>{const p=new URL(r.request().url()).pathname;if(r.request().method()==='POST'){posts++;created=true;return r.abort('failed');}if(p.endsWith('/latest')){latestGets++;return r.fulfill({json:{job:created?job:null}});}return r.fulfill({json:{job}});});await expect(page.locator('#import-menu')).toBeDisabled();page.on('dialog',d=>d.accept());await page.locator('#menu-url').fill('https://synthetic.example/menu');await page.locator('#import-menu').click();await expect(page.locator('#cancel-import')).toBeEnabled();await expect(page.locator('#save-reviewed')).toBeDisabled();expect(posts).toBe(1);expect(latestGets).toBeGreaterThan(0);job={...job,status:'failed'};await expect(page.locator('#save-reviewed')).toBeEnabled();
});
test('synthetic poll failure keeps writes locked until a GET-only status check succeeds',async({page})=>{
 await setup(page,40);let fail=true,posts=0;let job=summary();await page.route('**/api/menu/import-jobs**',async r=>{const p=new URL(r.request().url()).pathname;if(r.request().method()==='POST'){posts++;return r.fulfill({status:202,json:{job}});}if(p.endsWith('/active'))return r.fulfill({json:{job:null}});if(fail)return r.abort('failed');return r.fulfill({json:{job}});});page.on('dialog',d=>d.accept());await page.locator('#menu-url').fill('https://synthetic.example/menu');await page.locator('#import-menu').click();await expect(page.locator('#check-import')).toBeEnabled();await expect(page.locator('#save-reviewed')).toBeDisabled();await expect(page.locator('#manual-menu')).toBeDisabled();await expect(page.locator('#import-menu')).toBeDisabled();await expect(page.locator('#cancel-import')).toBeEnabled();fail=false;job={...job,status:'interrupted'};await page.locator('#check-import').click();await expect(page.locator('#retry-import')).toBeEnabled();expect(posts).toBe(1);
});
test('synthetic clearing aborts a pending status GET and releases the shared lock',async({page})=>{
 await setup(page,40);let pending,gets=0;await page.route('**/api/menu/import-jobs**',async r=>{const p=new URL(r.request().url()).pathname;if(p.endsWith('/active'))return r.fulfill({json:{job:null}});if(r.request().method()==='POST')return r.fulfill({json:{job:summary()}});gets++;pending=r;});page.on('dialog',d=>d.accept());await page.locator('#menu-url').fill('https://synthetic.example/menu');await page.locator('#import-menu').click();await expect.poll(()=>gets).toBe(1);await page.evaluate(()=>window.dispatchEvent(new Event('forkcast:cleared')));await expect(page.locator('#import-menu')).toBeEnabled({timeout:1500});await expect(page.locator('#cancel-import')).toBeHidden();await page.waitForTimeout(900);expect(gets).toBe(1);await pending.abort().catch(()=>{});
});
test('synthetic missing cancel target explains that the vanished job cannot be retried',async({page})=>{
 await setup(page,40);await page.route('**/api/menu/import-jobs**',async r=>{const p=new URL(r.request().url()).pathname;if(p.endsWith('/active'))return r.fulfill({json:{job:null}});if(p.endsWith('/cancel'))return r.fulfill({status:404,json:{detail:'Synthetic missing job'}});return r.fulfill({json:{job:summary()}});});page.on('dialog',d=>d.accept());await page.locator('#menu-url').fill('https://synthetic.example/menu');await page.locator('#import-menu').click();await expect(page.locator('#cancel-import')).toBeEnabled();await page.locator('#cancel-import').click();await expect(page.locator('#menu-import-status')).toContainText('cannot be retried');await expect(page.locator('#save-reviewed')).toBeEnabled();await expect(page.locator('#retry-import')).toBeHidden();
});
test('synthetic resumed completion does not discard editor changes that predate job reattachment',async({page})=>{
 const api=await setup(page,40);let active;await page.route('**/api/menu/import-jobs/active',r=>{active=r;});await page.reload();await expect.poll(()=>Boolean(active)).toBe(true);await page.locator('#restaurant-name').evaluate(input=>{input.value='Local unsaved name';input.dispatchEvent(new Event('input',{bubbles:true}));});api.menu={...api.menu,restaurant_name:'Committed remote name',source:'website',source_url:'https://synthetic.example/menu',source_requested_url:'https://synthetic.example/menu',source_type:'html',source_discovered:false,reviewed:false};api.menu_revision=2;await active.fulfill({json:{job:{...summary('complete'),committed:true}}});await expect(page.locator('#save-reviewed')).toBeEnabled();await expect(page.locator('#restaurant-name')).toHaveValue('Local unsaved name');await expect(page.locator('#menu-import-status')).toContainText('Unsaved editor changes were kept');api.status=409;await page.locator('#save-reviewed').click();await expect.poll(()=>api.saves.length).toBe(1);expect(api.saves[0].menu_revision).toBe(1);
});
test('synthetic rejected starts retain their error and never probe for a possibly created job',async({page})=>{
 await setup(page,40);let activeGets=0;await page.route('**/api/menu/import-jobs**',async r=>{if(r.request().method()==='GET'){activeGets++;return r.fulfill({json:{job:null}});}return r.fulfill({status:422,json:{detail:'Synthetic invalid URL'}});});await expect(page.locator('#import-menu')).toBeDisabled();const before=activeGets;page.on('dialog',d=>d.accept());await page.locator('#menu-url').fill('https://synthetic.example/menu');await page.locator('#import-menu').click();await expect(page.locator('#menu-import-status')).toContainText('This does not look like a readable menu.');await expect(page.locator('#restaurant-name')).toHaveValue('Synthetic catalog');await expect(page.locator('#menu-url')).toHaveValue('https://synthetic.example/menu');await expect(page.locator('#save-reviewed')).toBeEnabled();expect(activeGets).toBe(before);
});
test('synthetic unusable start summaries recover the existing job instead of unlocking writes',async({page})=>{
 await setup(page,40);let started=false,posts=0;let job=summary();await page.route('**/api/menu/import-jobs**',async r=>{if(r.request().method()==='POST'){started=true;posts++;return r.fulfill({status:202,json:{job:{id:'synthetic-job'}}});}return r.fulfill({json:{job:started?job:null}});});page.on('dialog',d=>d.accept());await page.locator('#menu-url').fill('https://synthetic.example/menu');await page.locator('#import-menu').click();await expect(page.locator('#cancel-import')).toBeEnabled();await expect(page.locator('#save-reviewed')).toBeDisabled();expect(posts).toBe(1);job={...job,status:'failed'};await expect(page.locator('#save-reviewed')).toBeEnabled();
});
test('synthetic malformed poll counts are not presented as progress and do not release the lock',async({page})=>{
 await setup(page,40);let bad=true;await page.route('**/api/menu/import-jobs**',async r=>{const p=new URL(r.request().url()).pathname;if(p.endsWith('/active'))return r.fulfill({json:{job:null}});return r.fulfill({json:{job:r.request().method()==='POST'?summary():bad?{...summary(),completed_batches:'made-up',errors:'bad'}:summary('failed')}});});page.on('dialog',d=>d.accept());await page.locator('#menu-url').fill('https://synthetic.example/menu');await page.locator('#import-menu').click();await expect(page.locator('#check-import')).toBeEnabled();await expect(page.locator('#save-reviewed')).toBeDisabled();await expect(page.locator('#menu-import-status')).not.toContainText('made-up');bad=false;await page.locator('#check-import').click();await expect(page.locator('#retry-import')).toBeEnabled();
});
test('synthetic older backend fallback preserves the explicit legacy import error without fake progress',async({page})=>{
 await setup(page,40);let legacyPosts=0;await page.route('**/api/menu/import-jobs**',r=>r.fulfill({status:404,json:{}}));await page.route('**/api/menu/import',r=>{legacyPosts++;return r.fulfill({status:503,json:{detail:'Synthetic legacy unavailable'}});});page.on('dialog',d=>d.accept());await page.locator('#menu-url').fill('https://synthetic.example/menu');await page.locator('#import-menu').click();await expect(page.locator('#menu-import-status')).toContainText('temporarily unavailable');await expect(page.locator('#menu-import-status')).not.toContainText('batches completed');await expect(page.locator('#save-reviewed')).toBeEnabled();expect(legacyPosts).toBe(1);await expect(page.locator('.catalog-row')).toHaveCount(10);
});
test('synthetic imports remain locked beyond the old 125-second total timeout',async({page})=>{
 await page.clock.install();await setup(page,40);let job=summary(),posts=0;await page.route('**/api/menu/import-jobs**',async r=>{if(r.request().method()==='POST'){posts++;return r.fulfill({json:{job}});}return r.fulfill({json:{job:new URL(r.request().url()).pathname.endsWith('/active')?null:job}});});page.on('dialog',d=>d.accept());await page.locator('#menu-url').fill('https://synthetic.example/menu');await page.locator('#import-menu').click();await expect(page.locator('#cancel-import')).toBeEnabled();await page.clock.fastForward(130000);await expect(page.locator('#save-reviewed')).toBeDisabled();await expect(page.locator('#cancel-import')).toBeEnabled();expect(posts).toBe(1);job={...job,status:'failed'};await page.clock.runFor(1000);await expect(page.locator('#save-reviewed')).toBeEnabled();
});
test('synthetic stalled status GET times out after ten seconds but retains the import lock',async({page})=>{
 await page.clock.install();await setup(page,40);let pending,gets=0;await page.route('**/api/menu/import-jobs**',async r=>{if(new URL(r.request().url()).pathname.endsWith('/active'))return r.fulfill({json:{job:null}});if(r.request().method()==='POST')return r.fulfill({json:{job:summary()}});pending=r;gets++;});page.on('dialog',d=>d.accept());await page.locator('#menu-url').fill('https://synthetic.example/menu');await page.locator('#import-menu').click();await expect(page.locator('#cancel-import')).toBeEnabled();await page.clock.runFor(750);await expect.poll(()=>gets).toBe(1);await page.clock.runFor(10001);await expect(page.locator('#check-import')).toBeEnabled();await expect(page.locator('#save-reviewed')).toBeDisabled();await page.evaluate(()=>window.dispatchEvent(new Event('forkcast:cleared')));await expect(page.locator('#import-menu')).toBeEnabled();await pending.abort().catch(()=>{});
});
test('synthetic clearing also aborts a pending post-commit menu refresh without applying stale results',async({page})=>{
 await setup(page,40);let begun=false,pending;await page.route('**/api/menu',r=>{if(begun && !pending){pending=r;return;}return r.fallback();});await page.route('**/api/menu/import-jobs**',r=>{if(r.request().method()==='POST'){begun=true;return r.fulfill({json:{job:{...summary('complete'),committed:true}}});}return r.fulfill({json:{job:null}});});page.on('dialog',d=>d.accept());await page.locator('#menu-url').fill('https://synthetic.example/menu');await page.locator('#import-menu').click();await expect.poll(()=>Boolean(pending)).toBe(true);await page.evaluate(()=>window.dispatchEvent(new Event('forkcast:cleared')));await expect(page.locator('#import-menu')).toBeEnabled({timeout:1500});await expect(page.locator('#menu-import-status')).toHaveText('');await pending.abort().catch(()=>{});
});
test('synthetic terminal failure receipt is not restored as a launch error',async({page})=>{
 await setup(page,40);let job=summary('failed'),newStarts=0;await page.route('**/api/menu/import-jobs**',r=>{if(r.request().method()==='POST')newStarts++;return r.fulfill({json:{job}});});await page.reload();await expect(page.locator('#retry-import')).toBeHidden();await expect(page.locator('#menu-import-status')).toHaveText('');expect(newStarts).toBe(0);
});

test('synthetic unconfigured job start explains service setup without creating batch progress',async({page})=>{
 await setup(page,40);await page.route('**/api/menu/import-jobs',r=>r.fulfill({status:503,json:{detail:'Menu-reading AI service is not configured'}}));await page.locator('#menu-url').fill('https://synthetic.example/menu');page.on('dialog',d=>d.accept());await page.locator('#import-menu').click();await expect(page.locator('#menu-import-status')).toContainText('temporarily unavailable');await expect(page.locator('#menu-import-status')).not.toContainText('batches completed');await expect(page.locator('#retry-import')).toBeHidden();
});
const summary=(status='running')=>({id:'synthetic-job',status,phase:'extracting',total_batches:4,completed_batches:1,failed_batches:0,total_pages:8,processed_pages:2,item_count:10,errors:[],cancel_requested:false,committed:false});
test('synthetic job start polls under a shared lock, cancel stays enabled and retry is explicit',async({page})=>{
 const api=await setup(page,40);const calls=[];let job=summary();
 await page.route('**/api/menu/import-jobs**',async r=>{const p=new URL(r.request().url()).pathname;calls.push({path:p,method:r.request().method(),body:r.request().postDataJSON()});if(p.endsWith('/active'))return r.fulfill({json:{job:null}});if(p.endsWith('/cancel'))job={...job,status:'cancelled',cancel_requested:true};if(p.endsWith('/retry'))job={...job,status:'failed',errors:['Synthetic batch unavailable']};return r.fulfill({status:r.request().method()==='POST'?202:200,json:{job}});});
 await page.locator('#menu-url').fill('https://synthetic.example/menu');page.on('dialog',d=>d.accept());await page.locator('#import-menu').evaluate(b=>{b.click();b.click();});await expect(page.locator('#cancel-import')).toBeEnabled();await expect(page.locator('#save-reviewed')).toBeDisabled();await expect(page.locator('#menu-progress-note')).toContainText('1 of 4');await expect(page.locator('#menu-job-details')).toContainText('1/4 batches');await page.locator('#cancel-import').click();await expect(page.locator('#retry-import')).toBeEnabled();expect(calls.filter(c=>c.path==='/api/menu/import-jobs'&&c.method==='POST')).toHaveLength(1);await expect(page.locator('.catalog-row')).toHaveCount(10);await page.locator('#retry-import').click();await expect(page.locator('#menu-import-status')).toContainText('could not be read');expect(calls.find(c=>c.path.endsWith('/retry')).body).toEqual({menu_revision:1,state_revision:1});
});


test('backend-shaped failed batch receipt is ignored during startup',async({page})=>{
 const api=await setup(page,40);
 const job={...summary('failed'),failed_batches:1,errors:[{batch_id:'batch-2',page:3,detail:'This PDF page could not be read. Retry or use a photo.'}]};
 await page.route('**/api/menu/import-jobs**',r=>r.fulfill({json:{job}}));
 await page.reload();
 await expect(page.locator('#retry-import')).toBeHidden();
 await expect(page.locator('#menu-import-status')).toHaveText('');
 await expect(page.locator('#check-import')).toBeHidden();
 await expect(page.locator('#save-reviewed')).toBeEnabled();
 expect(api.menu.restaurant_name).toBe('Synthetic catalog');
});


test('published job receipt does not invalidate a subsequently reviewed menu on reload',async({page})=>{
 const api=await setup(page,40);
 api.menu={...api.menu,reviewed:true,source:'website',source_url:'https://synthetic.example/menu',source_requested_url:'https://synthetic.example/menu',source_type:'html',source_discovered:false};
 api.menu_revision=3;
 const job={...summary('complete'),committed:true,menu_revision:2};
 await page.route('**/api/menu/import-jobs**',r=>r.fulfill({json:{job}}));
 await page.reload();
 await expect(page.locator('#save-reviewed')).toBeEnabled();
 await expect(page.locator('#review-status')).toContainText('Reviewed menu saved');
 await expect(page.locator('#menu-import-status')).not.toContainText('Invalid imported menu');
 await expect(page.locator('#continue-menu')).toBeEnabled();
});


test('partial commit keeps its failed-page explanation visible after loading review',async({page})=>{
 const api=await setup(page,40);let job=null;
 await page.route('**/api/menu/import-jobs**',r=>{
  if(r.request().method()==='POST'){
   api.menu={...api.menu,reviewed:false,source:'website',source_url:'https://synthetic.example/menu.pdf',source_requested_url:'https://synthetic.example/menu.pdf',source_type:'pdf',source_discovered:false};api.menu_revision=2;
   job={...summary('partial'),committed:true,menu_revision:2,failed_batches:1,errors:[{batch_id:'page-3',page:3,detail:'This PDF page could not be read. Retry or use a photo.'}]};
  }
  return r.fulfill({json:{job}});
 });
 page.on('dialog',d=>d.accept());await page.locator('#menu-url').fill('https://synthetic.example/menu.pdf');await page.locator('#import-menu').click();
 await expect(page.locator('#save-reviewed')).toBeEnabled();
 await expect(page.locator('#menu-import-status')).toContainText('Menu read from link');
 await page.locator('#menu-job-details summary').click();
 await expect(page.locator('#menu-job-details')).toContainText('This PDF page could not be read');
 await expect(page.locator('#menu-job-details')).toContainText('page 3');
});
