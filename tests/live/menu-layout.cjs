// Real local backend; disposable synthetic guest, no model requests.
const {test,expect}=require('@playwright/test');
test('menu layout retains manual save, continue, reload and saved-restaurant actions',async({page},info)=>{
 const H={'X-ForkCast-Request':'1'};let aiCalls=0;const errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 page.on('request',r=>{if(r.method()==='POST'&&/^\/api\/(?:recommendations|personalization\/analyze|menu\/(?:extract|import|import-upload|import-jobs)(?:\/|$))/.test(new URL(r.url()).pathname))aiCalls++;});
 const api=async p=>{const r=await page.request.get(p);expect(r.ok()).toBe(true);return r.json();};
 try{
  await page.goto('/#menu');await expect(page.locator('#manual-menu')).toBeEnabled();
  await page.locator('#manual-menu').click();await page.locator('[data-field=name]').fill('Synthetic herb bowl');await page.locator('[data-field=description]').fill('Beans and herbs');await page.locator('[data-field=price]').fill('12');
  await page.locator('#restaurant-name').fill('Sample layout cafe');await page.locator('#menu-currency').selectOption('USD');
  await expect(page.locator('#continue-menu')).toBeDisabled();await page.locator('#save-reviewed').click();await expect(page.locator('#continue-menu')).toBeEnabled();
  let menu=await api('/api/menu');expect(menu.menu.reviewed).toBe(true);expect(menu.menu.items[0].name).toBe('Synthetic herb bowl');expect(menu.menu.items[0].price).toBe(12);
  await page.locator('#continue-menu').click();await expect(page).toHaveURL(/#picks$/);await expect(page.locator('#generate-recommendations')).toBeEnabled();await expect(page.locator('#continue-menu')).toBeHidden();
  await page.goto('/#menu');await page.reload();await expect(page.locator('.catalog-row')).toContainText('Synthetic herb bowl');
  await page.locator('#menu-url').fill('https://sample.example/menu');await page.getByRole('button',{name:'Save menu link',exact:true}).click();
  await expect.poll(async()=>((await api('/api/state')).state.menuUrls||[]).length).toBe(1);
  await expect(page.locator('#menu-link-message')).toHaveText('Link saved.');
  const library=page.locator('#saved-restaurants');await expect(library).toHaveJSProperty('open',true);
  await expect(page.locator('[data-read-menu-url]')).toBeEnabled();await expect(page.getByRole('link',{name:'Visit website (new tab)',exact:true})).toHaveAttribute('href','https://sample.example/menu');
  await page.getByRole('button',{name:'Remove saved link',exact:true}).click();await expect.poll(async()=>((await api('/api/state')).state.menuUrls||[]).length).toBe(0);
  for(const width of [320,1440]){await page.setViewportSize({width,height:900});expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);await page.screenshot({path:info.outputPath(`real-menu-layout-${width}.png`),fullPage:true});}
  expect(aiCalls).toBe(0);expect(errors).toEqual([]);console.log(JSON.stringify({manual_save_continue_reload_verified:true,bookmark_save_visit_remove_verified:true,model_requests:aiCalls,page_errors:errors.length}));
 }finally{const state=await api('/api/state');const clear=await page.request.delete('/api/state',{headers:H,data:{revision:state.revision}});expect(clear.ok()).toBe(true);expect((await api('/api/menu')).menu).toBe(null);console.log(JSON.stringify({disposable_workspace_cleared:true}));}
});
