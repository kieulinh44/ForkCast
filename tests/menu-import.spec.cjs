const { test, expect } = require('@playwright/test');
const website = () => ({restaurant_name:'Sample <img src=x onerror=alert(1)> Diner',currency:null,items:[{id:'web-1',name:'Soup <script>alert(1)</script>',description:'Warm tomato soup',price:null,price_note:''}],reviewed:false,source:'website',warnings:[],source_url:'https://diner.example/menus/lunch.pdf',source_requested_url:'https://diner.example/',source_type:'pdf',source_discovered:true});
async function setup(page, menu = null) {
  const api = {state:{profile:{},mood:'Comforting',craving:'soup',feedback:[],menuUrl:''},revision:0,menu_revision:menu?1:0,menu,recommendations:null,calls:[],status:0,hold:null,invalid:null};
  const envelope = () => ({menu_revision:api.menu_revision,state_revision:api.revision,menu:api.menu,recommendations:api.recommendations,context_changed:false});
  await page.route('**/api/health', r=>r.fulfill({json:{ok:true,database:{ok:true,schema_version:2},services:{},features:{menu_extraction:true,menu_import:true,recommendations:true}}}));
  await page.route('**/api/state', async r=>{const m=r.request().method();if(m==='PUT'){api.state=r.request().postDataJSON().state;api.revision++;}if(m==='DELETE'){api.state={profile:{},mood:'',craving:'',feedback:[],menuUrl:''};api.menu=null;api.recommendations=null;api.revision++;api.menu_revision++;}await r.fulfill({json:{state:api.state,revision:api.revision}});});
  await page.route(/\/api\/(menu(?:\/import)?|recommendations)$/,async r=>{
    const method=r.request().method(),path=new URL(r.request().url()).pathname;
    if(method!=='GET')api.calls.push({path,body:r.request().postDataJSON(),headers:r.request().headers()});
    if(method!=='GET'&&api.hold)await api.hold;
    if(method!=='GET'&&api.status)return r.fulfill({status:api.status,json:{detail:'Cannot read this sample menu <b>try a photo</b>'}});
    if(path.endsWith('/import')){api.menu=api.importMenu||website();api.menu_revision++;api.recommendations=null;}
    if(method==='PUT'){const b=r.request().postDataJSON();const previous=b.manual_replacement?{source:'manual',warnings:[]}:api.menu;api.menu={...previous,...b.menu,warnings:(previous?.warnings||[]).filter(w=>w.startsWith('Partial menu:')),items:b.menu.items.map((x,i)=>({...x,id:x.id||`manual-${i}`})),reviewed:true};api.menu_revision++;api.recommendations=null;}
    if(path==='/api/recommendations'){const x=api.menu.items[0];api.recommendations={items:[{item_id:x.id,name:x.name,description:x.description,price:x.price,currency:api.menu.currency,reason:'Saved craving match.',evidence:x.description,budget_status:'unknown',cautions:[]}],message:'',warnings:(api.menu.warnings||[]).filter(w=>w.startsWith('Partial menu:')),excluded:[]};api.menu_revision++;}
    if(method==='DELETE'){api.menu=null;api.recommendations=null;api.menu_revision++;}
    await r.fulfill({json:api.invalid||envelope()});
  });
  // Start/lookup are explicit stubs; committed jobs refresh the menu via GET.
  // HTTP error/timeout regressions deliberately retain the older-backend path.
  await page.route(/\/api\/menu\/import-jobs(?:\/[^/]+)?$/, async r => {
    const method = r.request().method();
    if (method === 'GET') return r.fulfill({json:{job:null}});
    if (api.legacy) return r.fulfill({status:404,json:{detail:'Older backend'}});
    api.calls.push({path:'/api/menu/import-jobs',body:r.request().postDataJSON(),headers:r.request().headers()});
    if (api.hold) await api.hold;
    if (api.status) return r.fulfill({status:api.status,json:{detail:'Synthetic conflict'}});
    api.menu = api.importMenu || website(); api.menu_revision++; api.recommendations = null;
    await r.fulfill({status:202,json:{job:{id:'sample-job',status:'complete',phase:'complete',total_batches:1,completed_batches:1,failed_batches:0,total_pages:1,processed_pages:1,item_count:api.menu.items.length,errors:[],cancel_requested:false,committed:true,menu_revision:api.menu_revision}}});
  });
  await page.goto('/#menu');
  await expect(page.locator('#manual-menu')).toBeEnabled();
  return api;
}
async function read(page,url='https://diner.example/'){await page.locator('#menu-url').fill(url);await page.locator('#import-menu').click();}
test('explicit current URL import requires saved review and retains website provenance after reload',async({page})=>{
 const api=await setup(page);
 await page.locator('#menu-url').fill('https://old.example/menu');await page.getByRole('button',{name:'Save menu link',exact:true}).click();
 await page.locator('#menu-url').fill('https://diner.example/');expect(api.calls).toHaveLength(0);
 await read(page);await expect(page.locator('#menu-editor')).toBeVisible();
 expect(api.calls[0]).toMatchObject({path:'/api/menu/import-jobs',body:{url:'https://diner.example/',menu_revision:0,state_revision:1},headers:{'x-forkcast-request':'1'}});
 await expect(page.locator('#restaurant-name')).toHaveValue(website().restaurant_name);
 await expect(page.locator('#menu-editor img, #menu-editor script')).toHaveCount(0);
 await expect(page.locator('#menu-source a')).toHaveAttribute('href',website().source_url);
 await expect(page.locator('#menu-source a')).toHaveAttribute('rel','noopener noreferrer');
 await expect(page.locator('#continue-menu')).toBeDisabled();
 await page.getByRole('button',{name:'Save reviewed menu',exact:true}).click();await expect(page.locator('#continue-menu')).toBeEnabled();
 expect(Object.keys(api.calls[1].body.menu).sort()).toEqual(['currency','items','restaurant_name']);
 await page.reload();await expect(page.locator('#menu-source a')).toHaveAttribute('href',website().source_url);
 await page.locator('#continue-menu').click();await expect(page.locator('#recommendation-source a')).toHaveAttribute('href',website().source_url);
 await page.locator('#generate-recommendations').click();await expect(page.locator('.recommendation-card')).toHaveCount(1);
});

for(const [status,word] of [[422,'readable'],[413,'large'],[504,'timed out'],[502,'unavailable'],[503,'unavailable'],[429,'busy']])test(`older-backend import ${status} explains fallback while preserving dirty work and URL`,async({page})=>{
 const api=await setup(page,website());await page.locator('#restaurant-name').fill('My unsaved diner');api.legacy=true;api.status=status;
 page.on('dialog',d=>d.accept());await read(page);await expect(page.locator('#workflow-message')).toContainText(word);
 await expect(page.locator('#workflow-message')).toContainText('photo');
 await expect(page.locator('#restaurant-name')).toHaveValue('My unsaved diner');await expect(page.locator('#menu-url')).toHaveValue('https://diner.example/');
 await expect(page.locator('#continue-menu')).toBeDisabled();await expect(page.locator('#workflow-message b')).toHaveCount(0);
});

test('older-backend fallback holds shared lock, uses 125 second timeout, and ignores rapid clicks',async({page})=>{
 await page.addInitScript(()=>{const original=window.setTimeout;window.importTimers=[];window.setTimeout=(fn,delay,...args)=>{window.importTimers.push(delay);return original(fn,delay,...args);};});
 const api=await setup(page,website());api.legacy=true;let release;api.hold=new Promise(r=>release=r);page.on('dialog',d=>d.accept());
 await page.locator('#menu-url').fill('https://diner.example/');await page.locator('#import-menu').evaluate(b=>{b.click();b.click();});
 await expect.poll(()=>api.calls.length).toBe(1);
 for(const selector of ['#menu-url','#import-menu','#menu-link-form button[type=submit]','#clear-menu','#clear-data','#menu-file','#manual-menu','#analyze-menu','#save-reviewed','#restaurant-name','#feedback-form button[type=submit]'])await expect(page.locator(selector)).toBeDisabled();
 expect(await page.evaluate(()=>window.importTimers.includes(125000))).toBe(true);
 release();await expect(page.locator('#import-menu')).toBeEnabled();await expect(page.locator('#workflow-message')).toContainText('Menu read from link');expect(api.calls).toHaveLength(1);
});
test('cancel replacement preserves saved menu, dirty edits, and current input',async({page})=>{
 const api=await setup(page,website());await page.locator('#restaurant-name').fill('Unsaved restaurant');page.once('dialog',d=>d.dismiss());await read(page);
 expect(api.calls).toHaveLength(0);await expect(page.locator('#restaurant-name')).toHaveValue('Unsaved restaurant');await expect(page.locator('#menu-url')).toHaveValue('https://diner.example/');
});
test('cancel replacement also protects a dirty manual editor with no saved menu',async({page})=>{
 const api=await setup(page);await page.locator('#manual-menu').click();await page.locator('[data-field=name]').fill('My dish');page.once('dialog',d=>d.dismiss());await read(page);expect(api.calls).toHaveLength(0);await expect(page.locator('[data-field=name]')).toHaveValue('My dish');
});
test('409 retains dirty base revision and input for retry',async({page})=>{
 const api=await setup(page,website());await page.locator('#restaurant-name').fill('Unsaved restaurant');api.status=409;page.on('dialog',d=>d.accept());await read(page);await expect(page.locator('#workflow-message')).toContainText('another tab');await expect(page.locator('#restaurant-name')).toHaveValue('Unsaved restaurant');
 api.status=0;await page.locator('#save-reviewed').click();await expect.poll(()=>api.calls.length).toBe(2);expect(api.calls[1].body.menu_revision).toBe(1);expect(api.calls[1].body.menu.restaurant_name).toBe('Unsaved restaurant');
});
test('manual replacement removes website metadata and clear all resets current link',async({page})=>{
 const api=await setup(page,website());page.on('dialog',d=>d.accept());await page.locator('#manual-menu').click();await expect(page.locator('#menu-source')).toBeHidden();await page.locator('[data-field=name]').fill('Manual soup');await page.locator('#save-reviewed').click();await expect(page.locator('#continue-menu')).toBeEnabled();expect(api.calls[0].body.manual_replacement).toBe(true);expect(api.menu.source).toBe('manual');expect(api.menu.source_url).toBeUndefined();
 await page.locator('#menu-url').fill('https://unsaved.example/menu');await page.locator('#clear-data').click();await expect(page.locator('#menu-url')).toHaveValue('');await expect(page.locator('#menu-editor')).toBeHidden();
});
for(const [name,override] of [
 ['javascript URL',{source_url:'javascript:alert(1)'}],['credential URL',{source_url:'https://user:password@diner.example/menu'}],['control URL',{source_requested_url:'https://diner.example/\nmenu'}],['missing metadata',{source_type:undefined}],['invalid type',{source_type:'video'}],['nonboolean discovery',{source_discovered:'true'}]
])test(`rejects unsafe or incomplete website envelope: ${name}`,async({page})=>{
 const api=await setup(page,website());await page.locator('#restaurant-name').fill('Keep dirty');api.invalid={menu_revision:2,state_revision:0,menu:{...website(),...override},recommendations:null,context_changed:false};page.on('dialog',d=>d.accept());await read(page);await expect(page.locator('#workflow-message')).toContainText(/invalid imported menu|invalid menu response/i);await expect(page.locator('#restaurant-name')).toHaveValue('Keep dirty');await expect(page.locator('#menu-source a')).toHaveAttribute('href',website().source_url);
});
test('browser-only preview keeps link saving and opening without claiming import',async({page})=>{
 // Multi-link UI replaces the legacy singleton Open/Remove controls with per-entry actions.
 await page.goto('/#menu');await expect(page.locator('#import-menu')).toBeDisabled();await expect(page.locator('#workflow-message')).toContainText('browser-only preview');await page.locator('#menu-url').fill('https://diner.example/menu');await page.getByRole('button',{name:'Save menu link',exact:true}).click();await expect(page.locator('#saved-menu-list a')).toHaveAttribute('href','https://diner.example/menu');await page.reload();await expect(page.locator('#saved-menu-list a')).toHaveAttribute('href','https://diner.example/menu');await page.locator('#saved-restaurants > summary').click();await page.locator('[data-remove-menu-url]').click();await expect(page.locator('#saved-menu-list a')).toHaveCount(0);await expect(page.locator('#menu-url')).toHaveValue('https://diner.example/menu');await page.reload();await expect(page.locator('#menu-url')).toHaveValue('');
});
test('website source URL and editor stay inside 320px geometry',async({page},testInfo)=>{
 await page.setViewportSize({width:320,height:900});const menu=website();menu.source_url='https://diner.example/'+ 'long-menu-name'.repeat(45)+'.pdf';await setup(page,menu);
 const geometry=await page.locator('#menu-source a').evaluate(el=>({left:el.getBoundingClientRect().left,right:el.getBoundingClientRect().right,width:document.documentElement.scrollWidth}));expect(geometry.left).toBeGreaterThanOrEqual(0);expect(geometry.right).toBeLessThanOrEqual(320);expect(geometry.width).toBeLessThanOrEqual(320);
 await page.screenshot({path:testInfo.outputPath('menu-import-320.png'),fullPage:true});
});

for(const [name,menu] of [['missing menu',null],['already reviewed',{...website(),reviewed:true}],['wrong source',{...website(),source:'manual'}]])test(`import rejects unexpected success: ${name}`,async({page})=>{
 const api=await setup(page,website());api.invalid={menu_revision:2,state_revision:0,menu,recommendations:null,context_changed:false};await page.locator('#restaurant-name').fill('Keep my work');page.on('dialog',d=>d.accept());await read(page);await expect(page.locator('#workflow-message')).toContainText(/invalid imported menu|invalid menu response/i);await expect(page.locator('#restaurant-name')).toHaveValue('Keep my work');
});

test('source anchor has a concise label rather than a wall of URL text',async({page})=>{
 await setup(page,website());await expect(page.locator('#menu-source a')).toHaveText('View original menu');await expect(page.locator('#menu-source a')).toHaveAttribute('title',website().source_url);
});

test('source URL rejects C1 control characters before rendering a link',async({page})=>{
 const api=await setup(page,website());api.invalid={menu_revision:2,state_revision:0,menu:{...website(),source_url:'https://diner.example/\u0085menu'},recommendations:null,context_changed:false};page.on('dialog',d=>d.accept());await read(page);await expect(page.locator('#workflow-message')).toContainText(/invalid imported menu|invalid menu response/i);await expect(page.locator('#menu-source a')).toHaveAttribute('href',website().source_url);
});

test('mobile long editor keeps import progress and failure next to the action, then clears local status',async({page})=>{
 await page.setViewportSize({width:320,height:800});
 const menu=website();menu.items=Array.from({length:12},(_,i)=>({...menu.items[0],id:`long-${i}`}));
 const api=await setup(page,menu);await page.locator('#restaurant-name').fill('Unsaved long menu');
 let release;api.hold=new Promise(r=>release=r);api.legacy=true;api.status=502;page.on('dialog',d=>d.accept());await read(page);
 await expect(page.locator('#menu-import-status')).toContainText('Starting menu reading');
 await expect(page.locator('#menu-import-status')).toHaveAttribute('aria-hidden','true');
 await expect(page.locator('#menu-import-status')).toBeInViewport();
 release();await expect(page.locator('#menu-import-status')).toContainText('unavailable');
 await expect(page.locator('#menu-import-status')).toBeInViewport();
 await expect(page.locator('#workflow-message')).toContainText('unavailable');
 await expect(page.locator('#restaurant-name')).toHaveValue('Unsaved long menu');
 await expect(page.locator('#menu-url')).toHaveValue('https://diner.example/');
 await page.locator('#clear-data').click();await expect(page.locator('#menu-import-status')).toBeEmpty();
});

for(const reducedMotion of ['reduce','no-preference'])test(`successful long import brings mobile review into view with ${reducedMotion} motion`,async({page})=>{
 await page.setViewportSize({width:320,height:800});await page.emulateMedia({reducedMotion});
 await page.addInitScript(()=>{const scroll=Element.prototype.scrollIntoView;window.reviewScrolls=[];Element.prototype.scrollIntoView=function(options){if(this.id==='menu-editor')window.reviewScrolls.push(options);return scroll.call(this,options);};});
 const api=await setup(page);const menu=website();menu.items=Array.from({length:12},(_,i)=>({...menu.items[0],id:`import-${i}`}));api.invalid={menu_revision:1,state_revision:0,menu,recommendations:null,context_changed:false};
 await read(page);await expect(page.locator('#restaurant-name')).toBeFocused();await expect(page.locator('#menu-editor h2')).toBeInViewport();
 await expect(page.locator('#menu-import-status')).toContainText('Menu read from link');
 expect(await page.evaluate(()=>window.reviewScrolls)).toEqual([{behavior:reducedMotion==='reduce'?'auto':'smooth',block:'start'}]);
 await expect(page.locator('.catalog-row')).toHaveCount(10);await expect(page.locator('#catalog-count')).toContainText('12 total');await page.locator('#catalog-next').click();await expect(page.locator('.catalog-row')).toHaveCount(2);
});

for(const outcome of ['failed','canceled'])test(`${outcome} mobile import never redirects focus or scroll to the long editor`,async({page})=>{
 await page.setViewportSize({width:320,height:800});
 await page.addInitScript(()=>{
  const scroll=Element.prototype.scrollIntoView,focus=HTMLElement.prototype.focus;window.reviewMoves=[];
  Element.prototype.scrollIntoView=function(options){if(this.id==='menu-editor')window.reviewMoves.push('scroll');return scroll.call(this,options);};
  HTMLElement.prototype.focus=function(options){if(this.id==='restaurant-name')window.reviewMoves.push('focus');return focus.call(this,options);};
 });
 const menu=website();menu.items=Array.from({length:12},(_,i)=>({...menu.items[0],id:`keep-${i}`}));const api=await setup(page,menu);
 await page.locator('#restaurant-name').fill('Keep unsaved restaurant');await page.locator('#menu-url').fill('https://diner.example/');await page.evaluate(()=>{window.reviewMoves=[];});
 api.legacy=true;api.status=502;page.once('dialog',d=>outcome==='canceled'?d.dismiss():d.accept());await page.locator('#import-menu').click();
 if(outcome==='failed')await expect(page.locator('#menu-import-status')).toContainText('unavailable');
 else {expect(api.calls).toHaveLength(0);await expect(page.locator('#import-menu')).toBeFocused();}
 expect(await page.evaluate(()=>window.reviewMoves)).toEqual([]);
 await expect(page.locator('#import-menu')).toBeInViewport();await expect(page.locator('#restaurant-name')).not.toBeFocused();
 await expect(page.locator('#restaurant-name')).toHaveValue('Keep unsaved restaurant');await expect(page.locator('#menu-url')).toHaveValue('https://diner.example/');
});

test('partial website menu notice stays visible through save reload and recommendations with 40 dishes',async({page},testInfo)=>{
 const notice='Partial menu: only the first 40 of 41 verified extracted dishes are available. This is not guaranteed to be the total number of dishes on the website. Recommendations use only the saved dishes; check the source menu for others.';
 async function coverage(selector){const source=page.locator(selector);await expect(source.locator('.menu-coverage-note')).toBeVisible();await expect(source.locator('.menu-coverage-note')).toHaveText('Some dishes may be missing. Compare with the original menu.');const details=source.locator('details');if(!await details.evaluate(el=>el.open))await details.locator('summary').click();await expect(details.getByText(notice,{exact:true})).toBeVisible();await expect(details).toContainText('40 of 41 extracted dishes retained');}
 const api=await setup(page);const menu=website();
 menu.items=Array.from({length:40},(_,i)=>({...menu.items[0],id:`partial-${i}`,name:`Dish ${i}`}));
 menu.extracted_item_count=41;menu.warnings=[notice,'Imported menu may be incomplete, outdated, or incorrect.'];api.importMenu=menu;
 await read(page);await expect(page.locator('.catalog-row')).toHaveCount(10);await expect(page.locator('#catalog-count')).toContainText('40 total');
 await coverage('#menu-source');
 await expect(page.locator('#add-dish')).toBeEnabled();
 await page.locator('#save-reviewed').click();await expect(page.locator('#continue-menu')).toBeEnabled();
 expect(Object.keys(api.calls[1].body.menu).sort()).toEqual(['currency','items','restaurant_name']);
 expect(api.calls[1].body.menu.items).toHaveLength(40);
 await coverage('#menu-source');
 await page.reload();await coverage('#menu-source');
 await expect(page.locator('.catalog-row')).toHaveCount(10);await expect(page.locator('#catalog-count')).toContainText('40 total');
 await page.locator('#continue-menu').click();await page.locator('#generate-recommendations').click();
 await coverage('#recommendation-source');
 await page.reload();await coverage('#recommendation-source');
 await page.screenshot({path:testInfo.outputPath('partial-menu-results.png'),fullPage:true});
});

test('main journey and menu introduction describe explicit public link reading honestly',async({page})=>{
 await setup(page);
 await expect(page.locator('#view-menu > .lede')).toHaveText('Add a menu, check the dishes, then choose what to eat.');
 await expect(page.locator('#menu-link-help')).toContainText('Save menu link only bookmarks it.');
 await expect(page.locator('#view-menu > .lede')).not.toContainText('save-only');
 await page.goto('/#overview');
 await expect(page.locator('#view-overview')).not.toContainText('Website links save only');
});
