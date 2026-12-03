const {test,expect}=require('@playwright/test');
const fs=require('node:fs/promises');const path=require('node:path');
// Synthetic API responses only; no real restaurant, model, or server.
async function setup(page,count=500){
 const api={revision:1,menu_revision:1,status:0,saves:[],menu:{restaurant_name:'Synthetic catalog',currency:null,source:'manual',reviewed:true,warnings:[],items:Array.from({length:count},(_,i)=>({id:`dish-${i}`,name:`Dish ${i}`,description:`Description ${i}`,price:i%2?null:i,price_note:'',...(i%3?{category:'Mains'}:{})}))}};
 const envelope=()=>({menu:api.menu,menu_revision:api.menu_revision,state_revision:api.revision,recommendations:api.recommendations || null,context_changed:false});
 await page.route('http://forkcast.test/**',async r=>{const p=new URL(r.request().url()).pathname;if(p==='/api/health')return r.fulfill({json:{ok:true,database:{ok:true,schema_version:3},services:{}}});if(p==='/api/state')return r.fulfill({json:{state:{profile:{},mood:'',craving:'',feedback:[],menuUrl:'',menuUrls:[]},revision:1}});if(p==='/api/menu'){if(r.request().method()==='DELETE'){api.menu=null;api.menu_revision++;}if(r.request().method()==='PUT'){api.saves.push(r.request().postDataJSON());if(api.status)return r.fulfill({status:api.status,json:{detail:'Synthetic failure'}});api.menu={source:'manual',warnings:[],...api.menu,...api.saves.at(-1).menu,reviewed:true};api.menu_revision++;}return r.fulfill({json:envelope()});}if(p.startsWith('/api/'))return r.fulfill({status:404,json:{}});const file=path.join(__dirname,'..',p==='/'?'index.html':p);return r.fulfill({body:await fs.readFile(file),contentType:p.endsWith('.js')?'text/javascript':p.endsWith('.css')?'text/css':p.endsWith('.svg')?'image/svg+xml':'text/html'});});await page.goto('http://forkcast.test/#menu');return api;
}
test('synthetic 500-item catalog retains off-page edits and saves the full whitelist',async({page})=>{
 const api=await setup(page);await expect(page.locator('.catalog-row')).toHaveCount(10);await expect(page.locator('[data-field]')).toHaveCount(0);
 await page.locator('[data-edit-item]').first().click();await page.locator('[data-field=name]').fill('Edited first');await page.locator('#catalog-next').click();await page.locator('[data-edit-item]').first().click();await page.locator('[data-field=description]').fill('Off-page edit');await page.locator('#catalog-search').fill('Description 499');await expect(page.locator('.catalog-row')).toHaveCount(1);await expect(page.locator('.catalog-row')).toContainText('Dish 499');await page.locator('#save-reviewed').click();await expect.poll(()=>api.saves.length).toBe(1);expect(api.saves[0].menu.items).toHaveLength(500);expect(api.saves[0].menu.items[0].name).toBe('Edited first');expect(api.saves[0].menu.items[10].description).toBe('Off-page edit');expect(Object.keys(api.saves[0].menu.items[0]).sort()).toEqual(['description','id','name','price','price_note']);
});
test('synthetic filters search the entire catalog, preserve failed saves, and add/remove clamps pages',async({page})=>{
 const api=await setup(page,40);await expect(page.locator('.catalog-row')).toHaveCount(10);await page.locator('#catalog-search').fill('Description 39');await expect(page.locator('.catalog-row')).toHaveCount(1);await page.locator('[data-edit-item]').click();await page.locator('[data-field=name]').fill('Changed last');await page.locator('[data-field=category]').fill('Specials');await page.keyboard.press('Escape');await expect(page.locator('[data-edit-item]')).toBeFocused();await page.locator('#catalog-search').fill('');await page.locator('#catalog-category').selectOption('Specials');await expect(page.locator('.catalog-row')).toContainText('Changed last');await page.locator('#catalog-unknown').check();await expect(page.locator('.catalog-row')).toHaveCount(1);
 api.status=503;await page.locator('#save-reviewed').click();await expect(page.locator('#workflow-message')).toContainText('failed');await page.locator('#catalog-category').selectOption('Uncategorized');await expect(page.locator('#catalog-count')).toContainText('6 matching');await page.locator('#add-dish').click();await expect(page.locator('[data-field=name]')).toBeFocused();await page.locator('[data-field=name]').fill('Added');await expect(page.locator('#catalog-count')).toContainText('41 total');await page.locator('.catalog-row').getByRole('button',{name:'Remove new dish'}).click();await expect(page.locator('#catalog-count')).toContainText('Page 4 of 4');api.status=0;await page.locator('#save-reviewed').click();await expect.poll(()=>api.saves.length).toBe(2);expect(api.saves[1].menu.items.at(-1).name).toBe('Changed last');
});
test('synthetic partial import shows its source and server-owned receipt without serializing it',async({page})=>{
 const api=await setup(page,40);api.menu={...api.menu,source:'website',source_url:'https://synthetic.example/menu',source_requested_url:'https://synthetic.example/',source_type:'pdf',source_discovered:true,import_summary:{status:'partial',total_batches:5,completed_batches:3,failed_batches:2,total_pages:10,processed_pages:6,limits_reached:true}};await page.reload();await expect(page.locator('#menu-source')).toContainText('Partial import');await expect(page.locator('#menu-source')).toContainText('3/5 batches');await expect(page.locator('#menu-source')).toContainText('Some dishes may be missing. Compare with the original menu.');await expect(page.locator('#menu-source a')).toHaveAttribute('href','https://synthetic.example/menu');await page.locator('#save-reviewed').click();await expect.poll(()=>api.saves.length).toBe(1);expect(api.saves[0].menu.import_summary).toBeUndefined();
});
test('synthetic compact review fits 320px with a sticky save bar and one expanded editor',async({page},testInfo)=>{
 await page.setViewportSize({width:320,height:900});await setup(page,40);await expect(page.locator('.catalog-row')).toHaveCount(10);await page.locator('[data-edit-item]').first().click();await page.locator('[data-edit-item]').nth(1).click();await expect(page.locator('.dish-editor')).toHaveCount(1);await expect(page.locator('[aria-expanded=true][data-edit-item]')).toHaveCount(1);expect(await page.locator('.review-save-bar').evaluate(el=>getComputedStyle(el).position)).toBe('sticky');expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);await page.screenshot({path:testInfo.outputPath('compact-review-320.png'),fullPage:true});
});
test('synthetic recommendation receipt distinguishes full-catalog screening from the AI shortlist',async({page})=>{
 const api=await setup(page);api.recommendations={items:[],excluded:[],warnings:[],message:'Synthetic no-match response',catalog_counts:{total:500,eligible:120,shortlisted:25}};await page.reload();await page.goto('http://forkcast.test/#picks');await expect(page.locator('#recommendation-results')).toContainText('500 dishes screened');await expect(page.locator('#recommendation-results')).toContainText('120 eligible');await expect(page.locator('#recommendation-results')).toContainText('25 sent to the AI shortlist');
});
test('synthetic dirty off-page edits keep their original revision after a remote refresh',async({page})=>{
 const api=await setup(page,40);await expect(page.locator('.catalog-row')).toHaveCount(10);await page.locator('[data-edit-item]').first().click();await page.locator('[data-field=name]').fill('Local retained');await page.locator('#catalog-next').click();api.menu_revision=2;await page.evaluate(()=>window.dispatchEvent(new Event('forkcast:saved')));await expect(page.locator('#workflow-message')).toContainText('another tab');api.status=409;await page.locator('#save-reviewed').click();await expect.poll(()=>api.saves.length).toBe(1);expect(api.saves[0].menu_revision).toBe(1);expect(api.saves[0].menu.items[0].name).toBe('Local retained');await page.locator('#catalog-prev').click();await page.locator('[data-edit-item]').first().click();await expect(page.locator('[data-field=name]')).toHaveValue('Local retained');
});
test('synthetic clear removes the catalog and manual replacement opens its first editor',async({page})=>{
 await setup(page,40);await expect(page.locator('.catalog-row')).toHaveCount(10);page.on('dialog',d=>d.accept());await page.locator('#clear-menu').click();await expect(page.locator('#menu-editor')).toBeHidden();await expect(page.locator('.catalog-row')).toHaveCount(0);await page.locator('#manual-menu').click();await expect(page.locator('[data-field=name]')).toBeFocused();await page.locator('[data-field=name]').fill('New manual dish');await expect(page.locator('#catalog-dirty')).toHaveText('1 dish · Unsaved changes');await page.locator('#save-reviewed').click();await expect(page.locator('#continue-menu')).toBeEnabled();await expect(page.locator('#catalog-dirty')).toHaveText('1 dish · Saved');
});
test('synthetic source-page evidence stays read-only and is omitted from review writes',async({page})=>{
 const api=await setup(page,40);const description='Full source description '.repeat(60)+'last ingredient';Object.assign(api.menu.items[0],{description,source_page:7,source_url:'https://synthetic.example/catalog.pdf',source_section:'Noodles'});await page.reload();const row=page.locator('.catalog-row').first();await expect(row).toBeVisible();await expect(row.getByRole('link')).toHaveCount(0);const details=row.locator('details');await expect(details.locator('summary')).toHaveText('Description');await expect(details).not.toHaveAttribute('open');await expect(row.locator('.catalog-description')).not.toBeVisible();await details.locator('summary').click();await expect(row.locator('.catalog-description')).toBeVisible();await expect(row.locator('.catalog-description')).toHaveText(description);await expect(details).toContainText('Source page 7');await expect(details).toContainText('Noodles');await row.getByRole('button',{name:'Edit',exact:true}).click();await expect(page.locator('[data-field=description]')).toHaveValue(description);await page.locator('#save-reviewed').click();await expect.poll(()=>api.saves.length).toBe(1);expect(api.saves[0].menu.items[0].description).toBe(description);expect(api.saves[0].menu.items[0].source_page).toBeUndefined();expect(api.saves[0].menu.items[0].source_url).toBeUndefined();expect(api.saves[0].menu.items[0].source_section).toBeUndefined();
});
test('synthetic catalog always shows dollar prices and honors backend text bounds, accepting uncategorized null',async({page})=>{
 const api=await setup(page,40);api.menu.currency='CAD';api.menu.items[0].category=null;await page.reload();await expect(page.locator('.catalog-row').first()).toContainText('$0.00');await page.locator('[data-edit-item]').first().click();await expect(page.locator('[data-field=name]')).toHaveAttribute('maxlength','200');await expect(page.locator('[data-field=category]')).toHaveAttribute('maxlength','120');await page.locator('#save-reviewed').click();await expect.poll(()=>api.saves.length).toBe(1);expect(api.saves[0].menu.items[0].category).toBeUndefined();
});
test('review toolbar reports saving and failed saves without approving or losing edits',async({page})=>{
 const api=await setup(page,40);await expect(page.locator('.catalog-row')).toHaveCount(10);
 await expect.poll(()=>page.evaluate(()=>window.ForkCastApp.ready&&!window.ForkCastApp.busy)).toBe(true);
 await page.locator('[data-edit-item]').first().click();await page.locator('[data-field=name]').fill('Keep this edit');
 let held;const intercept=route=>{if(route.request().method()==='PUT'){held=route;return;}return route.fallback();};
 await page.route('**/api/menu',intercept);await page.locator('#save-reviewed').click();await expect.poll(()=>!!held).toBe(true);
 await expect(page.locator('#menu-action-status')).toHaveText('Saving reviewed menu…');
 await expect(page.locator('#continue-menu')).toBeDisabled();
 await held.fulfill({status:503,json:{detail:'Synthetic failure'}});
 await expect(page.locator('#menu-action-status')).toContainText('failed');
 await expect(page.locator('#menu-action-status')).toHaveText(await page.locator('#workflow-message').textContent());
 await expect(page.locator('[data-field=name]')).toHaveValue('Keep this edit');await expect(page.locator('#continue-menu')).toBeDisabled();
 await page.unroute('**/api/menu',intercept);await page.locator('#save-reviewed').click();
 await expect(page.locator('#menu-action-status')).toHaveText('Reviewed menu saved.');await expect(page.locator('#continue-menu')).toBeEnabled();
 expect(api.saves).toHaveLength(1);expect(api.saves[0].menu.items[0].name).toBe('Keep this edit');
 await page.locator('#continue-menu').click();expect(api.saves).toHaveLength(1);
});

module.exports={setup};


test('same-revision background refresh preserves clean search, paging and expanded editor',async({page})=>{
 await setup(page);await expect(page.locator('.catalog-row')).toHaveCount(10);
 await page.locator('#catalog-search').fill('Dish 499');await expect(page.locator('.catalog-row')).toHaveCount(1);
 await page.locator('[data-edit-item]').click();
 const refreshed=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/menu');
 await page.evaluate(()=>window.dispatchEvent(new Event('forkcast:saved')));await refreshed;
 await page.waitForTimeout(80);
 await expect(page.locator('#catalog-search')).toHaveValue('Dish 499');
 await expect(page.locator('.catalog-row')).toHaveCount(1);
 await expect(page.locator('[data-field=name]')).toHaveValue('Dish 499');
});
