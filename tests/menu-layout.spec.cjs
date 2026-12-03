const {test,expect}=require('@playwright/test');
const fs=require('node:fs/promises'),path=require('node:path');
async function setup(page,{reviewed=false,count=30}={}){
 const state={profile:{},mood:'Comforting',craving:'',feedback:[],menuUrl:'https://saved.example/menu',menuUrls:['https://saved.example/menu']};
 const api={calls:[],errors:[],status:0,revision:1,menu_revision:1,menu:{restaurant_name:'Sample diner',currency:'USD',source:'website',source_url:'https://source.example/menu',source_requested_url:'https://source.example/menu',source_type:'html',source_discovered:false,reviewed,warnings:[],items:Array.from({length:count},(_,i)=>({id:`dish-${i}`,name:`Dish ${i}`,description:'Full menu description with ingredients and preparation details. '.repeat(8),price:12,price_note:'',source_url:'https://source.example/menu',source_page:1,source_section:'Lunch'}))}};
 const envelope=()=>({state_revision:api.revision,menu_revision:api.menu_revision,menu:api.menu,recommendations:null,context_changed:false});
 page.on('pageerror',error=>api.errors.push(error.message));
 await page.route('http://menu-layout.test/**',async route=>{
  const r=route.request(),p=new URL(r.url()).pathname,m=r.method();
  if(!p.startsWith('/api/')){if(!['/','/index.html','/app.js','/menu-flow.js','/state.js','/auth.js','/server-state.js','/personalization.js','/styles.css'].includes(p)&&!/^\/assets\/[\w.-]+\.(svg|png|webp)$/.test(p))return route.fulfill({status:404,body:''});return route.fulfill({body:await fs.readFile(path.join(__dirname,'..',p==='/'?'index.html':p)),contentType:p.endsWith('.js')?'text/javascript':p.endsWith('.css')?'text/css':p.endsWith('.svg')?'image/svg+xml':'text/html'});}
  api.calls.push({p,m,body:m==='GET'?null:r.postDataJSON()});
  if(p==='/api/health')return route.fulfill({json:{ok:true,database:{ok:true,schema_version:5},services:{},features:{recommendations:true}}});
  if(p==='/api/state')return route.fulfill({json:{revision:api.revision,state}});
  if(p==='/api/menu/import-jobs/active')return route.fulfill({json:{job:null}});
  if(p==='/api/menu'){
   if(m==='PUT'){if(api.status)return route.fulfill({status:api.status,json:{detail:'private server message'}});const b=r.postDataJSON();api.menu={...api.menu,...b.menu,reviewed:true};api.menu_revision++;}
   return route.fulfill({json:envelope()});
  }
  return route.fulfill({status:404,json:{}});
 });
 await page.goto('http://menu-layout.test/#menu');await expect(page.locator('#save-reviewed')).toBeEnabled();return api;
}
test('saved restaurants are a separate collapsed section after menu review, not between input and dishes',async({page})=>{
 await setup(page);const library=page.locator('#saved-restaurants');await expect(library).toHaveJSProperty('open',false);
 expect(await library.evaluate(e=>!e.closest('#menu-link-form')&&!e.closest('#menu-editor')&&!!(document.getElementById('menu-editor').compareDocumentPosition(e)&Node.DOCUMENT_POSITION_FOLLOWING))).toBe(true);
 await library.locator('summary').click();await expect(page.locator('[data-read-menu-url]')).toBeVisible();
 expect(await page.locator('#saved-menu-title').evaluate(e=>parseFloat(getComputedStyle(e).fontSize))).toBeLessThanOrEqual(18);
});
test('review actions precede dishes; explicit save gates Continue and navigation does not submit again',async({page})=>{
 const api=await setup(page);await expect(page.locator('#continue-menu')).toBeDisabled();
 expect(await page.locator('#save-reviewed').evaluate(e=>!!(e.compareDocumentPosition(document.querySelector('.catalog-row'))&Node.DOCUMENT_POSITION_FOLLOWING))).toBe(true);
 await page.locator('#save-reviewed').click();await expect(page.locator('#continue-menu')).toBeEnabled();
 await page.locator('#continue-menu').click();await expect(page).toHaveURL(/#picks$/);expect(api.calls.filter(c=>c.m==='PUT'&&c.p==='/api/menu')).toHaveLength(1);
 await expect(page.locator('#continue-menu')).toBeHidden();expect(api.errors).toEqual([]);
});
for(const width of [320,390,768,1440])test(`menu action bar stays reachable and compact at ${width}px`,async({page},info)=>{
 await page.setViewportSize({width,height:900});await setup(page,{reviewed:true});
 await page.locator('.catalog-row').nth(5).scrollIntoViewIfNeeded();
 const bounds=await page.locator('.review-save-bar').evaluate(e=>{const r=e.getBoundingClientRect();return{position:getComputedStyle(e).position,top:r.top,bottom:r.bottom,right:r.right,width:r.width};});
 expect(bounds.position).toBe('sticky');expect(bounds.top).toBeGreaterThanOrEqual(0);expect(bounds.top).toBeLessThan(45);expect(bounds.bottom).toBeLessThan(900);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 await expect(page.locator('#save-reviewed')).toBeInViewport();await expect(page.locator('#continue-menu')).toBeInViewport();
 await page.screenshot({path:info.outputPath(`menu-review-${width}.png`)});
});
test('save failure remains next to visible review actions and preserves edits',async({page})=>{
 const api=await setup(page);await page.locator('[data-edit-item]').first().click();await page.locator('[data-field=name]').fill('Unsaved diner dish');api.status=503;
 await page.locator('#save-reviewed').click();await expect(page.locator('#menu-action-status')).toContainText(/failed|unavailable/i);await expect(page.locator('#continue-menu')).toBeDisabled();
 await expect(page.locator('[data-field=name]')).toHaveValue('Unsaved diner dish');expect(api.errors).toEqual([]);
});
test('explicit photo reading reveals progress in the phone viewport without a separate scroll',async({page})=>{
 await page.setViewportSize({width:320,height:900});const api=await setup(page);page.on('dialog',dialog=>dialog.accept());let held;
 await page.route('**/api/menu/extract',route=>{held=route;});
 await page.locator('#menu-file').setInputFiles(path.join(__dirname,'fixtures/sample-menu.png'));await page.locator('#import-menu').click();await expect.poll(()=>!!held).toBe(true);
 await expect(page.locator('#menu-progress')).toBeInViewport({ratio:1});
 await held.fulfill({status:504,json:{detail:'private provider details'}});await expect(page.locator('#menu-progress')).toBeHidden();expect(api.errors).toEqual([]);
});

test('menu uploads retain JPEG PNG and WebP, without a PDF upload option',async({page})=>{
 await setup(page);await expect(page.locator('#menu-file')).toHaveAttribute('accept','image/jpeg,image/png,image/webp');
 await expect(page.getByText('Upload a PDF instead',{exact:true})).toHaveCount(0);
 await expect(page.locator('#pdf-file')).toBeHidden();
 await expect(page.locator('.menu-input-panel')).toContainText('WebP');
 await expect(page.locator('#menu-url')).toBeVisible();await expect(page.locator('#manual-menu')).toBeEnabled();
});

test('upload controls have one primary action and the progress area is beside it',async({page})=>{
 await setup(page);expect(await page.locator('.menu-input-panel .primary:visible').count()).toBe(1);
 expect(await page.locator('#menu-progress').evaluate(e=>e.parentElement===document.getElementById('import-menu').parentElement)).toBe(true);
 await expect(page.locator('#menu-file')).toBeVisible();await expect(page.locator('#menu-url')).toBeVisible();await expect(page.locator('#manual-menu')).toBeVisible();
 await expect(page.locator('#view-menu')).not.toContainText('Next: check your menu');
 await expect(page.locator('#view-menu')).not.toContainText('Save your menu to continue. Choose your recommendations');
});

test('menu input ends cleanly without the removed sample-menu notice',async({page})=>{
 await setup(page);
 await expect(page.locator('#view-menu')).not.toContainText('Use sample menus and preferences only. AI services use unencrypted HTTP.');
 await expect(page.locator('#view-menu .menu-privacy')).toHaveCount(0);
 expect(await page.locator('.menu-input-panel').evaluate(panel=>panel.lastElementChild.tagName)).toBe('DIV');
});
