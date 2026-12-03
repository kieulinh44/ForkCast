const {test,expect}=require('@playwright/test');
const H={'X-ForkCast-Request':'1'};
test('real meal history groups restaurants, pages, uploads one photo, edits and clears only its reviews',async({page})=>{
 const ai=[];page.on('request',r=>{if(r.method()==='POST'&&/recommendations|\/analyze|\/extract/.test(new URL(r.url()).pathname))ai.push(r.url());});
 const api=async path=>{const r=await page.request.get(path);expect(r.ok()).toBe(true);return r.json();};
 try{
  await api('/api/state'); // Establish this disposable guest before canonical history reads.
  let p=await api('/api/personalization');
  for(let i=0;i<12;i++){
   const r=await page.request.post('/api/feedback',{headers:H,data:{state_revision:p.state_revision,personalization_revision:p.personalization_revision,dish:`Sample lunch ${i}`,restaurant_name:i%2?'Sample Cafe':'Sample Diner',rating:4,notes:''}});expect(r.ok()).toBe(true);p=(await r.json()).personalization;
  }
  let w=await api('/api/menu');const menu=await page.request.put('/api/menu',{headers:H,data:{state_revision:p.state_revision,menu_revision:w.menu_revision,menu:{restaurant_name:'Current sample restaurant',currency:'USD',items:[{name:'Lime bowl',description:'Beans and lime',price:12}]}}});expect(menu.ok()).toBe(true);
  await page.goto('/#feedback');await expect(page.locator('#feedback-list .feedback-entry')).toHaveCount(5);await page.getByRole('button',{name:'Next meals',exact:true}).click();await expect(page.locator('#history-page')).toHaveText('6–10 of 12');
  await page.getByLabel('Filter meals by restaurant',{exact:true}).selectOption(JSON.stringify('Sample Cafe'));await expect(page.locator('#history-count')).toHaveText('6 meals');
  await page.getByLabel('Review source').selectOption('menu');await page.getByLabel('Choose restaurant',{exact:true}).selectOption('history:Sample Cafe');
  const prior=p.reviews.find(r=>r.dish==='Sample lunch 1');await page.getByLabel('Saved menu dish').selectOption(`history:${prior.id}`);await page.getByLabel('Your rating').selectOption('5');
  await page.getByLabel('Upload meal photo',{exact:true}).setInputFiles({name:'sample-meal.png',mimeType:'image/png',buffer:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=','base64')});
  await expect(page.getByRole('button',{name:'Save meal feedback'})).toBeEnabled();await page.getByRole('button',{name:'Save meal feedback'}).click();await expect(page.locator('#personalization-status')).toContainText('Review saved');
  const saved=await api('/api/personalization');expect(saved.reviews).toHaveLength(13);const ids=new Set(p.reviews.map(r=>r.id));const added=saved.reviews.find(r=>!ids.has(r.id));expect(added.origin).toBe('manual');expect(added.restaurant_name).toBe('Sample Cafe');expect(added.dish).toBe(prior.dish);expect(added.photo).toMatch(/^data:image\/jpeg;base64,/);
  await page.getByLabel('Search meal history',{exact:true}).fill('Sample lunch 1');await page.locator(`#review-${added.id}`).getByRole('button',{name:'Edit review'}).click();await page.getByLabel('Your rating').selectOption('3');await page.getByRole('button',{name:'Save changes',exact:true}).click();await expect(page.locator('#personalization-status')).toContainText('Review saved');
  const edited=await api('/api/personalization');expect(edited.reviews.find(r=>r.id===added.id).photo).toBe(added.photo);expect(edited.reviews.find(r=>r.id===added.id).rating).toBe(3);
  await page.reload();await expect(page.locator('#feedback-list .feedback-entry')).toHaveCount(5);
  for(const width of [320,390,768,1440]){await page.setViewportSize({width,height:1000});expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);await page.screenshot({path:require('node:path').join(process.env.HOME,'.hermes/cache/scratch',`forkcast-meal-history-live-${width}.png`),fullPage:true});}
  await page.locator('#history-options > summary').click();page.once('dialog',d=>d.accept());await page.getByRole('button',{name:'Clear meal history',exact:true}).click();await expect(page.locator('#feedback-list')).toContainText('No meal notes yet');
  p=await api('/api/personalization');expect(p.reviews).toEqual([]);expect((await api('/api/menu')).menu.restaurant_name).toBe('Current sample restaurant');expect(ai).toEqual([]);
  console.log(JSON.stringify({restaurantGroupingVerified:true,paginationVerified:true,singlePhotoUploadAndRetentionVerified:true,editAndReloadVerified:true,historyClearPreservesMenu:true,aiCalls:0}));
 }finally{const s=await api('/api/state');expect((await page.request.delete('/api/state',{headers:H,data:{revision:s.revision}})).ok()).toBe(true);expect((await api('/api/personalization')).reviews).toEqual([]);expect((await api('/api/menu')).menu).toBeNull();console.log(JSON.stringify({disposableWorkspaceCleared:true}));}
});
