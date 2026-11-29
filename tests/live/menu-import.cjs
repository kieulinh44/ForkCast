const { test, expect } = require('@playwright/test');
const headers = { 'X-ForkCast-Request':'1' };
test.afterEach(async ({ page }) => {
  const r=await page.request.get('/api/state');
  if(r.ok()) await page.request.delete('/api/state',{headers,data:{revision:(await r.json()).revision}});
});

test('real import refuses private targets and preserves the reviewed menu',async({page})=>{
  const s=await (await page.request.get('/api/state')).json();
  const w=await (await page.request.get('/api/menu')).json();
  const saved=await page.request.put('/api/menu',{headers,data:{state_revision:s.revision,menu_revision:w.menu_revision,menu:{restaurant_name:'Sample protected cafe',currency:'USD',items:[{name:'Sample rice bowl',price:12}]}}});
  expect(saved.ok()).toBe(true);const before=await saved.json();
  for(const url of ['http://127.0.0.1/','http://169.254.169.254/latest/meta-data/','file:///etc/passwd']){
    const r=await page.request.post('/api/menu/import',{headers,data:{url,menu_revision:before.menu_revision,state_revision:s.revision}});
    expect(r.status()).toBe(422);
    expect(await (await page.request.get('/api/menu')).json()).toEqual(before);
  }
  await page.goto('/#menu');
  await expect(page.locator('#import-menu')).toBeEnabled();
  await page.locator('#menu-url').fill('http://127.0.0.1/');
  page.once('dialog',d=>d.accept());
  await page.locator('#import-menu').click();
  await expect(page.locator('#menu-import-status')).toContainText(/failed/i);
  await page.locator('[data-edit-item]').first().click();
  await expect(page.locator('[data-field=name]')).toHaveValue('Sample rice bowl');
});

test('real import guards reject unsupported client provenance and stale revisions',async({page})=>{
  const s=await (await page.request.get('/api/state')).json();
  const before=await (await page.request.get('/api/menu')).json();
  const r=await page.request.post('/api/menu/import',{headers,data:{state_revision:s.revision,menu_revision:before.menu_revision,url:'https://restaurant.example/menu',source_url:'https://forged.example/'}});
  expect(r.status()).toBe(422);
  const state={...s.state,craving:'New sample craving'};
  expect((await page.request.put('/api/state',{headers,data:{state,revision:s.revision}})).ok()).toBe(true);
  const stale=await page.request.post('/api/menu/import',{headers,data:{state_revision:s.revision,menu_revision:before.menu_revision,url:'https://restaurant.example/menu'}});
  expect(stale.status()).toBe(409);
  expect((await (await page.request.get('/api/menu')).json()).menu).toBeNull();
});
