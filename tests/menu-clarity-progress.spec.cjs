const {test,expect}=require('@playwright/test');
const fs=require('node:fs/promises');const path=require('node:path');

// Synthetic guests and API responses only; never contact a model or user database.
async function setup(page,options={}){
 await page.addInitScript(()=>{window.menuScrolls=[];const original=Element.prototype.scrollIntoView;Element.prototype.scrollIntoView=function(options){window.menuScrolls.push({id:this.id,block:options?.block});return original.call(this,options);};});
 const state={profile:{budget:'15',currency:'USD'},mood:'Comforting',craving:'',feedback:[],menuUrl:'',menuUrls:[]};
 const menu={restaurant_name:'Sample cafe',source:'website',reviewed:true,currency:'USD',source_url:'https://sample.example/menu',source_requested_url:'https://sample.example/',source_type:'html',source_discovered:true,warnings:['Partial import: some source pages or batches were unreadable, unfinished, or exceeded a safe limit. Recommendations use only the successfully imported saved dishes; check the source for missing sections.'],items:Array.from({length:37},(_,i)=>({id:`dish-${i}`,name:`Sample dish ${i+1}`,description:'Tomato and herbs',price:12,price_note:''})),import_summary:{status:'partial',completed_batches:30,total_batches:30,failed_batches:0,processed_pages:0,total_pages:0,limits_reached:true},...options.menu};
 const api={calls:[],errors:[],envelope:{menu,menu_revision:1,state_revision:1,recommendations:null,context_changed:false}};
 page.on('pageerror',e=>api.errors.push(e.message));
 const assets=new Set(['/','/index.html','/styles.css','/app.js','/state.js','/server-state.js','/auth.js','/menu-flow.js','/personalization.js']);
 await page.route('**/*',async route=>{
  const request=route.request(),url=new URL(request.url()),p=url.pathname;
  if(url.origin!=='http://menu-ux.forkcast.test')throw new Error('Unexpected external request');
  if(!p.startsWith('/api/')){
   if(!assets.has(p)&&!/^\/assets\/[a-zA-Z0-9._-]+\.(svg|png|webp)$/.test(p))return route.fulfill({status:404,body:''});
   return route.fulfill({body:await fs.readFile(path.join(__dirname,'..',p==='/'?'index.html':p)),contentType:p.endsWith('.js')?'text/javascript':p.endsWith('.css')?'text/css':p.endsWith('.svg')?'image/svg+xml':'text/html'});
  }
  api.calls.push({path:p,method:request.method()});
  if(p==='/api/health')return route.fulfill({json:{ok:true,database:{ok:true,schema_version:5},services:{},features:{recommendations:true}}});
  if(p==='/api/state')return route.fulfill({json:{state,revision:1}});
  if(p==='/api/menu/import-jobs/active')return route.fulfill({json:{job:null}});
  if(p==='/api/menu'){
   if(request.method()==='PUT'){api.envelope.menu={...api.envelope.menu,...request.postDataJSON().menu,reviewed:true};api.envelope.menu_revision++;}
   return route.fulfill({json:api.envelope});
  }
  return route.fulfill({status:404,json:{}});
 });
 await page.goto('http://menu-ux.forkcast.test/#menu');
 await expect(page.locator('#manual-menu')).toBeEnabled();
 return api;
}

test('menu instructions are short plain language with essential safety guidance',async({page})=>{
 await setup(page);
 await expect(page.locator('#import-menu')).toHaveText('Upload menu');
 await expect(page.locator('#menu-file')).toBeVisible();
 await expect(page.locator('#menu-url')).toBeVisible();
 await expect(page.locator('#menu-review-help')).toHaveText('Check the dishes and prices. Edit anything that needs fixing.');
 await expect(page.locator('#menu-review-safety')).toHaveText('For allergies, confirm ingredients and cross-contact with restaurant staff.');
});

test('partial menu has one plain warning with optional import details',async({page})=>{
 const api=await setup(page);
 await expect(page.locator('#review-status')).toHaveText('Reviewed menu saved');
 const source=page.locator('#menu-source');
 await expect(source.getByText('Some dishes may be missing. Compare with the original menu.',{exact:true})).toBeVisible();
 await expect(source.getByRole('link',{name:'View original menu'})).toHaveAttribute('href','https://sample.example/menu');
 await expect(source).toContainText('37 dishes in your menu');
 const details=source.locator('details');await expect(details).not.toHaveAttribute('open');
 await expect(details.getByText(/30\/30 batches completed/)).not.toBeVisible();
 expect(await page.locator('#menu-editor').innerText()).not.toContain('unreadable, unfinished');
 await details.locator('summary').click();
 await expect(details.getByText(/30\/30 batches completed/)).toBeVisible();
 await expect(details).toContainText('Import limit reached');
 expect(await source.innerText()).not.toContain('0/0 pages');
 expect(api.errors).toEqual([]);
});

test('recommendation bar fills by completed steps without creeping while AI waits',async({page})=>{
 await page.clock.install();const api=await setup(page);let held;
 await page.route('**/api/recommendations',route=>{api.calls.push({path:'/api/recommendations',method:'POST'});held=route;});
 await page.evaluate(()=>{location.hash='picks';});
 await page.locator('#generate-recommendations').click();
 const bar=page.locator('#recommendation-progress');
 await expect(bar).toHaveAttribute('max','3');await expect(bar).toHaveAttribute('value','1');
 await expect(page.locator('#recommendation-progress-count')).toHaveText('Step 2 of 3');
 await expect(page.locator('#menu-progress')).toBeHidden();
 await page.clock.runFor(3000);await expect(bar).toHaveAttribute('value','1');
 expect(api.calls.filter(c=>c.method==='POST')).toHaveLength(1);
 api.envelope.menu_revision++;
 api.envelope.recommendations={items:[],excluded:[],warnings:[],message:'No matching dishes.'};
 await held.fulfill({json:api.envelope});
 await expect(bar).toHaveAttribute('value','3');await expect(page.locator('#recommendation-loading')).toHaveAttribute('data-state','complete');
 await expect(page.locator('#recommendation-progress-note')).toHaveText('Your recommendations are ready.');
 const elapsed=await page.locator('#recommendation-elapsed').textContent();await page.clock.runFor(3000);
 await expect(page.locator('#recommendation-elapsed')).toHaveText(elapsed);
 await expect(page.locator('#generate-recommendations')).toBeEnabled();
 expect(api.errors).toEqual([]);
});

test('photo upload uses the same filled bar and completes only after review is ready',async({page})=>{
 await page.clock.install();const api=await setup(page);let held;
 page.on('dialog',d=>d.accept());
 await page.route('**/api/menu/extract',route=>{api.calls.push({path:'/api/menu/extract',method:'POST'});held=route;});
 await page.locator('#menu-file').setInputFiles(path.join(__dirname,'fixtures/sample-menu.png'));
 await expect(page.locator('#menu-preview')).toBeVisible();
 await expect(page.locator('#menu-progress')).toBeHidden();
 expect(api.calls.filter(c=>c.method==='POST')).toHaveLength(0);
 expect(await page.evaluate(()=>window.menuScrolls)).toEqual([]);
 await page.locator('#import-menu').click();
 await expect.poll(()=>page.evaluate(()=>window.menuScrolls.filter(s=>s.id==='menu-progress'))).toEqual([{id:'menu-progress',block:'nearest'}]);
 await expect.poll(()=>!!held).toBe(true);
 const bar=page.locator('#menu-progress-bar');
 await expect(bar).toHaveAttribute('max','3');await expect(bar).toHaveAttribute('value','1');
 await expect(page.locator('#menu-progress-percent')).toHaveText('Step 2 of 3');
 await expect(page.locator('#menu-progress')).toHaveClass(/workflow-progress/);
 await page.clock.runFor(4000);await expect(bar).toHaveAttribute('value','1');
 await expect(page.locator('#save-reviewed')).toBeDisabled();
 api.envelope.menu={restaurant_name:'Sample photo',source:'photo',reviewed:false,currency:'USD',warnings:[],items:[api.envelope.menu.items[0]]};api.envelope.menu_revision++;
 await held.fulfill({json:api.envelope});
 await expect(bar).toHaveAttribute('value','3');await expect(page.locator('#menu-progress')).toHaveAttribute('data-state','complete');
 await expect(page.locator('#catalog-dirty')).toHaveText('1 dish · Review, then save');
 await expect(page.locator('#menu-progress-note')).toHaveText('Check the dishes, then save your menu.');
 await expect(page.locator('#generate-recommendations')).toBeDisabled();
 expect(api.calls.filter(c=>c.method==='POST')).toHaveLength(1);expect(api.errors).toEqual([]);
});

test('link progress uses real completed parts and retains partial coverage below full',async({page})=>{
 await page.clock.install();const api=await setup(page);page.on('dialog',d=>d.accept());
 let job={id:'test-job',status:'running',phase:'fetching',committed:false,cancel_requested:false,total_batches:0,completed_batches:0,failed_batches:0,total_pages:0,processed_pages:0,item_count:0,errors:[]};
 await page.route('**/api/menu/import-jobs',route=>{api.calls.push({path:'/api/menu/import-jobs',method:'POST'});return route.fulfill({json:{job}});});
 await page.route('**/api/menu/import-jobs/test-job',route=>route.fulfill({json:{job}}));
 await page.locator('#menu-url').fill('https://sample.example/menu');await page.locator('#import-menu').click();
 await expect(page.locator('#cancel-import')).toBeEnabled();
 expect(await page.evaluate(()=>window.menuScrolls.filter(s=>s.id==='menu-progress'))).toEqual([{id:'menu-progress',block:'nearest'}]);
 await expect(page.locator('#menu-progress-percent')).toHaveText('Step 1 of 3');
 await expect(page.locator('#menu-progress-bar')).toHaveAttribute('value','0');
 job={...job,phase:'extracting',total_batches:4,completed_batches:1,item_count:10};await page.clock.runFor(800);
 await expect(page.locator('#menu-progress-bar')).toHaveAttribute('max','4');await expect(page.locator('#menu-progress-bar')).toHaveAttribute('value','1');
 await expect(page.locator('#menu-progress-percent')).toHaveText('25% of parts read');
 job={...job,completed_batches:3,item_count:37};await page.clock.runFor(800);
 await expect(page.locator('#menu-progress-bar')).toHaveAttribute('value','3');await expect(page.locator('#menu-progress-percent')).toHaveText('75% of parts read');
 job={...job,status:'partial',phase:'finished',committed:true,failed_batches:1,errors:[{batch_id:'part-4',detail:'This page could not be read'}]};
 api.envelope.menu.reviewed=false;api.envelope.menu_revision++;api.envelope.menu.import_summary={...api.envelope.menu.import_summary,total_batches:4,completed_batches:3,failed_batches:1};
 await page.clock.runFor(800);await expect(page.locator('#save-reviewed')).toBeEnabled();
 await expect(page.locator('#menu-progress')).toHaveAttribute('data-state','partial');await expect(page.locator('#menu-progress-bar')).toHaveAttribute('value','3');
 await expect(page.locator('#menu-progress-bar')).toHaveAttribute('max','4');
 expect(await page.locator('#workflow-message').innerText()).not.toContain('batches');
 await expect(page.locator('#menu-job-details summary')).toHaveText('Import details');
 expect(api.calls.filter(c=>c.method==='POST')).toHaveLength(1);expect(api.errors).toEqual([]);
});

test('uploaded PDF gets staged progress without automatically uploading on selection',async({page})=>{
 const api=await setup(page);let held;page.on('dialog',d=>d.accept());
 await page.route('**/api/menu/import-upload',route=>{api.calls.push({path:'/api/menu/import-upload',method:'POST'});held=route;});
 await page.locator('#pdf-file').setInputFiles({name:'sample.pdf',mimeType:'application/pdf',buffer:Buffer.from('%PDF-1.4 synthetic UI fixture')});
 await expect(page.locator('#menu-progress')).toBeHidden();expect(api.calls.filter(c=>c.method==='POST')).toHaveLength(0);
 await page.locator('#import-menu').click();await expect.poll(()=>!!held).toBe(true);
 expect(await page.evaluate(()=>window.menuScrolls.filter(s=>s.id==='menu-progress'))).toEqual([{id:'menu-progress',block:'nearest'}]);
 await expect(page.locator('#menu-progress-bar')).toHaveAttribute('value','1');await expect(page.locator('#menu-progress')).toBeVisible();
 await held.fulfill({status:504,json:{detail:'private provider text'}});
 await expect(page.locator('#menu-progress')).toBeHidden();await expect(page.locator('#save-reviewed')).toBeEnabled();
 expect(api.envelope.menu.items).toHaveLength(37);expect(await page.locator('#workflow-message').innerText()).not.toContain('private provider');
 expect(api.errors).toEqual([]);
});

test('clear immediately resets upload progress without waiting for a background read',async({page})=>{
 const api=await setup(page);let held,refresh;page.on('dialog',d=>d.accept());
 await page.route('**/api/menu/import-upload',route=>{held=route;});
 await page.locator('#pdf-file').setInputFiles({name:'sample.pdf',mimeType:'application/pdf',buffer:Buffer.from('%PDF synthetic')});
 await page.locator('#import-menu').click();await expect.poll(()=>!!held).toBe(true);
 expect(await page.evaluate(()=>window.menuScrolls.filter(s=>s.id==='menu-progress'))).toEqual([{id:'menu-progress',block:'nearest'}]);
 await expect(page.locator('#menu-progress')).toBeVisible();
 await page.route('**/api/menu',route=>{refresh=route;});
 const cleared=await page.evaluate(()=>{window.dispatchEvent(new Event('forkcast:cleared'));return document.getElementById('menu-progress').hidden;});
 expect(cleared).toBe(true);await expect(page.locator('#menu-progress-bar')).toHaveAttribute('value','0');
 api.envelope.menu=null;api.envelope.menu_revision++;
 await expect.poll(()=>!!refresh).toBe(true);await refresh.fulfill({json:api.envelope});await held.fulfill({status:504,json:{}});
 await expect(page.locator('#menu-progress')).toBeHidden();await expect(page.locator('#menu-editor')).toBeHidden();
 await expect(page.locator('#workflow-message')).not.toContainText('timed out');
 expect(api.errors).toEqual([]);
});

test('editing the menu clears a completed recommendation indicator',async({page})=>{
 const api=await setup(page);
 await page.route('**/api/recommendations',route=>{api.envelope.menu_revision++;api.envelope.recommendations={items:[],excluded:[],warnings:[],message:'No matching dishes.'};return route.fulfill({json:api.envelope});});
 await page.evaluate(()=>{location.hash='picks';});await page.locator('#generate-recommendations').click();
 await expect(page.locator('#recommendation-loading')).toHaveAttribute('data-state','complete');
 await page.evaluate(()=>{location.hash='menu';});await page.locator('[data-edit-item]').first().click();
 await page.locator('[data-field=name]').fill('Edited dish');
 await page.evaluate(()=>{location.hash='picks';});
 await expect(page.locator('#recommendation-loading')).toBeHidden();await expect(page.locator('#generate-recommendations')).toBeDisabled();
});

for(const width of [320,390,1440])test(`both progress bars match and fit at ${width}px`,async({page},testInfo)=>{
 await page.setViewportSize({width,height:1000});await page.emulateMedia({reducedMotion:'reduce'});
 const api=await setup(page);let upload,ranking;page.on('dialog',d=>d.accept());
 await page.route('**/api/menu/import-upload',r=>{upload=r;});await page.route('**/api/recommendations',r=>{ranking=r;});
 await page.locator('#pdf-file').setInputFiles({name:'sample.pdf',mimeType:'application/pdf',buffer:Buffer.from('%PDF synthetic')});
 await page.locator('#import-menu').click();await expect.poll(()=>!!upload).toBe(true);
 async function geometry(id){return page.locator(id).evaluate(bar=>{const b=bar.getBoundingClientRect(),s=getComputedStyle(bar),p=getComputedStyle(bar.parentElement);return {width:b.width,right:b.right,available:bar.parentElement.clientWidth-parseFloat(p.paddingLeft)-parseFloat(p.paddingRight),height:s.height,radius:s.borderRadius,accent:s.accentColor,animation:s.animationName,overflow:document.documentElement.scrollWidth>innerWidth};});}
 const menu=await geometry('#menu-progress-bar');
 expect(menu.overflow).toBe(false);
 expect(menu.right).toBeLessThanOrEqual(width);expect(menu.width).toBeCloseTo(menu.available,0);
 await page.locator('#menu-progress').scrollIntoViewIfNeeded();await page.screenshot({path:testInfo.outputPath(`menu-progress-${width}.png`),fullPage:true});
 await upload.fulfill({status:504,json:{}});await expect(page.locator('#save-reviewed')).toBeEnabled();
 await page.evaluate(()=>{location.hash='picks';});await page.locator('#generate-recommendations').click();await expect.poll(()=>!!ranking).toBe(true);
 const recommendation=await geometry('#recommendation-progress');
 expect(recommendation.right).toBeLessThanOrEqual(width);expect(recommendation.width).toBeCloseTo(recommendation.available,0);
 for(const key of ['height','radius','accent','animation'])expect(recommendation[key]).toBe(menu[key]);
 expect(recommendation.animation).toBe('none');
 await page.locator('#recommendation-loading').scrollIntoViewIfNeeded();await page.screenshot({path:testInfo.outputPath(`recommendation-progress-${width}.png`),fullPage:true});
 await ranking.fulfill({status:504,json:{}});expect(api.errors).toEqual([]);
});
