const { test, expect } = require('@playwright/test');
// Synthetic network fixture: exercises the real browser UI, never a live website/model.
const urls = ['https://first.example/menu', 'https://second.example/menu', 'https://third.example/menu'];
const website = url => ({restaurant_name:'Synthetic diner',currency:null,items:[{id:'web-1',name:'Soup',description:'Tomato soup',price:null,price_note:''}],reviewed:false,source:'website',warnings:[],source_requested_url:url,source_url:'https://second.example/final.pdf',source_type:'pdf',source_discovered:true});
async function setup(page, {links=[], menu=null, menuStatus=0, collapsed=false}={}) {
  const api={state:{profile:{},mood:'Comforting',craving:'soup',feedback:[],menuUrl:links.at(-1)||'',menuUrls:links},revision:0,menu_revision:menu?1:0,menu,calls:[],saves:[],status:0,hold:null,saveHold:null,menuHold:null,menuStatus};
  const envelope=()=>({menu_revision:api.menu_revision,state_revision:api.revision,menu:api.menu,recommendations:null,context_changed:false});
  await page.route('**/api/health',r=>r.fulfill({json:{ok:true,database:{ok:true,schema_version:2},services:{},features:{menu_import:true}}}));
  await page.route('**/api/state',async r=>{
    const method=r.request().method();
    if(method==='PUT'){api.saves.push(r.request().postDataJSON());if(api.saveHold)await api.saveHold;api.state=r.request().postDataJSON().state;api.revision++;}
    if(method==='DELETE'){api.state={profile:{},mood:'',craving:'',feedback:[],menuUrl:'',menuUrls:[]};api.revision++;api.menu_revision++;api.menu=null;}
    await r.fulfill({json:{state:api.state,revision:api.revision}});
  });
  await page.route(/\/api\/menu(?:\/import)?$/,async r=>{
    const method=r.request().method(),path=new URL(r.request().url()).pathname;
    if(method==='GET'){if(api.menuHold)await api.menuHold;if(api.menuStatus)return r.fulfill({status:api.menuStatus,json:{detail:'Synthetic failure'}});}
    else {api.calls.push({path,body:r.request().postDataJSON()});if(api.hold)await api.hold;if(api.status)return r.fulfill({status:api.status,json:{detail:'Synthetic failure'}});
      const body=r.request().postDataJSON();
      if(path.endsWith('/import'))api.menu=website(body.url);
      if(method==='PUT')api.menu={...api.menu,...body.menu,reviewed:true};
      api.menu_revision++;
    }
    await r.fulfill({json:envelope()});
  });
  await page.route(/\/api\/menu\/import-jobs(?:\/[^/]+)?$/, async r => {
    if (r.request().method() === 'GET') return r.fulfill({json:{job:null}});
    // The 502 regression explicitly exercises older-backend compatibility.
    if (api.legacy) return r.fulfill({status:404,json:{detail:'Older backend'}});
    api.calls.push({path:'/api/menu/import-jobs',body:r.request().postDataJSON()});
    if (api.hold) await api.hold;
    if (api.status) return r.fulfill({status:api.status,json:{detail:'Synthetic failure'}});
    api.menu=website(r.request().postDataJSON().url);api.menu_revision++;
    return r.fulfill({status:202,json:{job:{id:'saved-link-job',status:'complete',phase:'complete',total_batches:1,completed_batches:1,failed_batches:0,total_pages:1,processed_pages:1,item_count:1,errors:[],cancel_requested:false,committed:true,menu_revision:api.menu_revision}}});
  });
  await page.goto('/#menu');
  await expect(page.locator('#menu-url')).toBeEnabled();
  if(!collapsed)await page.locator('#saved-restaurants > summary').click();
  return api;
}
const savedRead = (page,index=1)=>page.locator('[data-read-menu-url]').nth(index);
async function saveLink(page,url){await page.locator('#menu-url').fill(url);await page.getByRole('button',{name:'Save menu link',exact:true}).click();await expect(page.locator('#menu-url')).toHaveValue('');}
test('saved second URL imports explicitly after save, requires review, and preserves bookmarks on reload',async({page})=>{
  const api=await setup(page);
  for(const url of urls)await saveLink(page,url);
  expect(api.calls).toEqual([]);
  await expect(page.getByRole('button',{name:'Read saved menu',exact:true})).toHaveCount(3);
  await expect(savedRead(page)).toBeEnabled();await savedRead(page).click();
  await expect(page.locator('#menu-import-status')).toContainText('Menu read from link');
  expect(api.calls).toEqual([{path:'/api/menu/import-jobs',body:{url:urls[1],menu_revision:0,state_revision:3}}]);
  await expect(page.locator('#menu-url')).toHaveValue('');
  await expect(page.locator('#continue-menu')).toBeDisabled();
  await expect(page.locator('#menu-source a')).toHaveAttribute('href','https://second.example/final.pdf');
  await expect(page.locator('#menu-source')).toContainText('PDF');
  await page.locator('#save-reviewed').click();await expect(page.locator('#continue-menu')).toBeEnabled();
  expect(Object.keys(api.calls[1].body.menu).sort()).toEqual(['currency','items','restaurant_name']);
  expect(api.state.menuUrls).toEqual(urls);expect(api.saves).toHaveLength(3);
  await page.reload();await expect(savedRead(page)).toBeEnabled();
  expect(await page.locator('#saved-menu-list a').evaluateAll(a=>a.map(x=>({href:x.href,rel:x.rel,target:x.target})))).toEqual(urls.map(href=>({href,rel:'noopener noreferrer',target:'_blank'})));
  await expect(page.locator('#menu-source a')).toHaveAttribute('href','https://second.example/final.pdf');
});
test('restored website menu bookmark status describes saving, not whether analysis has ever run',async({page})=>{
  const api=await setup(page,{links:urls,menu:{...website(urls[1]),reviewed:true},collapsed:true});
  await expect(savedRead(page)).toBeEnabled();
  await expect(page.locator('#menu-link-message')).toHaveText('');
  await expect(page.locator('#saved-restaurants')).not.toHaveAttribute('open');
  await expect(page.locator('#saved-menu-title')).toHaveText('Saved restaurants (3)');
  await expect(page.locator('#saved-menu-status')).toHaveText('3 saved');
  expect(api.calls).toHaveLength(0);
});

test('saved read shares exclusive locks and blocks removal visibly and in handler',async({page})=>{
  const api=await setup(page,{links:urls});await expect(savedRead(page)).toBeEnabled();
  let release;api.hold=new Promise(r=>release=r);
  await savedRead(page).evaluate(b=>{b.click();b.click();});
  await expect.poll(()=>api.calls.length).toBe(1);
  for(const selector of ['[data-read-menu-url]','[data-remove-menu-url]'])for(const button of await page.locator(selector).all())await expect(button).toBeDisabled();
  for(const selector of ['#menu-url','#import-menu','#clear-menu','#clear-data','#manual-menu','#menu-file','#save-reviewed','#restaurant-name','#feedback-form button[type=submit]'])await expect(page.locator(selector)).toBeDisabled();
  // Native dispatch probes handler protection without bypassing disabled state.
  await page.locator('[data-remove-menu-url]').first().dispatchEvent('click');
  expect(api.saves).toHaveLength(0);expect(api.state.menuUrls).toEqual(urls);
  release();await expect(savedRead(page)).toBeEnabled();expect(api.calls).toHaveLength(1);
});
for(const outcome of ['cancel','502','409'])test(`saved read ${outcome} retains dirty editor, typed URL, bookmarks, and revision`,async({page})=>{
  const api=await setup(page,{links:urls,menu:website(urls[0])});await expect(savedRead(page)).toBeEnabled();
  await page.locator('#restaurant-name').fill('Unsaved restaurant');await page.locator('#menu-url').fill('https://typed.example/keep');
  page.once('dialog',d=>outcome==='cancel'?d.dismiss():d.accept());api.legacy=outcome==='502';api.status=Number(outcome)||0;
  await savedRead(page).click();
  if(outcome==='cancel')expect(api.calls).toHaveLength(0);
  else {await expect(page.locator('#menu-import-status')).toContainText(outcome==='409'?'another tab':'unavailable');expect(api.calls[0].body).toEqual({url:urls[1],menu_revision:1,state_revision:0});}
  await expect(page.locator('#restaurant-name')).toHaveValue('Unsaved restaurant');await expect(page.locator('#menu-url')).toHaveValue('https://typed.example/keep');
  await expect(page.locator('#menu-source a')).toHaveAttribute('href','https://second.example/final.pdf');
  expect(api.state.menuUrls).toEqual(urls);expect(api.saves).toHaveLength(0);
  api.status=0;await page.locator('#save-reviewed').click();await expect(page.locator('#continue-menu')).toBeEnabled();
  expect(api.calls.at(-1).body.menu_revision).toBe(1);expect(api.calls.at(-1).body.menu.restaurant_name).toBe('Unsaved restaurant');
});
test('saved read cancellation protects unsaved manual editor without a saved menu',async({page})=>{
  const api=await setup(page,{links:urls});await expect(savedRead(page)).toBeEnabled();await page.locator('#manual-menu').click();await page.locator('[data-field=name]').fill('Keep my dish');
  await page.locator('#menu-url').fill('https://typed.example/keep');page.once('dialog',d=>d.dismiss());await savedRead(page).click();
  expect(api.calls).toHaveLength(0);await expect(page.locator('[data-field=name]')).toHaveValue('Keep my dish');await expect(page.locator('#menu-url')).toHaveValue('https://typed.example/keep');
});
test('fast save rerender inherits readiness, busy locks, and clear reset',async({page})=>{
  const api=await setup(page,{links:urls});await expect(savedRead(page)).toBeEnabled();
  let release;api.saveHold=new Promise(r=>release=r);await page.locator('#menu-url').fill('https://fourth.example/menu');await page.getByRole('button',{name:'Save menu link',exact:true}).click();
  await expect.poll(()=>api.saves.length).toBe(1);for(const button of await page.locator('[data-read-menu-url], [data-remove-menu-url]').all())await expect(button).toBeDisabled();
  release();await expect(page.locator('[data-read-menu-url]')).toHaveCount(4);for(const button of await page.locator('[data-read-menu-url]').all())await expect(button).toBeEnabled();
  expect(api.calls).toHaveLength(0);await expect(page.locator('#menu-url')).toHaveValue('');
  page.once('dialog',d=>d.accept());await page.locator('#clear-data').click();await expect(page.locator('[data-read-menu-url]')).toHaveCount(0);await expect(page.locator('#menu-url')).toHaveValue('');
  api.saveHold=null;await saveLink(page,urls[0]);await expect(savedRead(page,0)).toBeEnabled();expect(api.calls).toHaveLength(0);
});
test('workflow not loaded keeps newly rendered saved read disabled and retry restores it',async({page})=>{
  const api=await setup(page,{links:urls,menuStatus:503});await expect(page.locator('#retry-menu')).toBeVisible();
  for(const button of await page.locator('[data-read-menu-url]').all())await expect(button).toBeDisabled();
  await saveLink(page,'https://fourth.example/menu');await expect(savedRead(page,3)).toBeDisabled();expect(api.calls).toHaveLength(0);
  api.menuStatus=0;await page.locator('#retry-menu').click();await expect(savedRead(page,3)).toBeEnabled();
});
test('browser-only preview disables saved read after save/reload, while Visit and Remove work',async({page})=>{
  await page.goto('/#menu');await expect(page.locator('#menu-url')).toBeEnabled();await saveLink(page,urls[0]);
  await expect(savedRead(page,0)).toBeDisabled();await expect(page.locator('#saved-menu-list a')).toHaveAttribute('href',urls[0]);await expect(page.locator('#saved-menu-list a')).toHaveAttribute('rel','noopener noreferrer');
  await page.reload();await page.locator('#saved-restaurants > summary').click();await expect(savedRead(page,0)).toBeDisabled();await expect(page.locator('[data-remove-menu-url]')).toBeEnabled();await page.locator('[data-remove-menu-url]').click();await expect(page.locator('#saved-menu-list li')).toHaveCount(0);
});
test('saved read and safe Visit fit 320px and support keyboard activation',async({page},testInfo)=>{
  await page.setViewportSize({width:320,height:900});const long='https://first.example/'+ 'long-menu-'.repeat(35);const api=await setup(page,{links:[long,urls[1]]});await expect(savedRead(page)).toBeEnabled();
  expect(await page.locator('#saved-menu-list button, #saved-menu-list a').evaluateAll(nodes=>nodes.every(n=>{const r=n.getBoundingClientRect();return r.left>=0&&r.right<=320;}))).toBe(true);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  await savedRead(page).focus();await expect(savedRead(page)).toBeFocused();await page.screenshot({path:testInfo.outputPath('saved-menu-320.png'),fullPage:true});await page.keyboard.press('Enter');await expect(page.locator('#restaurant-name')).toBeFocused();expect(api.calls[0].body.url).toBe(urls[1]);
});

test('removing a saved bookmark preserves a separately typed URL without importing',async({page})=>{
 const api=await setup(page,{links:[urls[0]]});
 await expect(page.locator('[data-remove-menu-url]')).toBeEnabled();
 await page.locator('#menu-url').fill('https://typed.example/keep');
 await page.locator('[data-remove-menu-url]').click();
 await expect(page.locator('#saved-menu-list li')).toHaveCount(0);
 await expect(page.locator('#menu-url')).toHaveValue('https://typed.example/keep');
 expect(api.calls).toEqual([]);
});
