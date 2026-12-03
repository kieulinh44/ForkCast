// Explicit opt-in: one synthetic review-learning call and one real ranking call.
const {test,expect}=require('@playwright/test');
const H={'X-ForkCast-Request':'1'};
test('real ranking with learned tastes keeps per-dish evidence and persists results',async({page})=>{
 const calls={learning:0,ranking:0};const errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 page.on('request',r=>{if(r.method()==='POST'){const p=new URL(r.url()).pathname;if(p==='/api/personalization/analyze')calls.learning++;if(p==='/api/recommendations')calls.ranking++;}});
 const api=async p=>{const r=await page.request.get(p);expect(r.ok()).toBe(true);return r.json();};
 try{
  let s=await api('/api/state');let w=await api('/api/menu');
  const saved=await page.request.put('/api/state',{headers:H,data:{revision:s.revision,state:{...s.state,profile:{name:'Synthetic ranking tester',budget:'20',currency:'USD'},mood:'Light',craving:'Lime lunch'}}});expect(saved.ok()).toBe(true);s=await saved.json();
  const reviewed=await page.request.put('/api/menu',{headers:H,data:{state_revision:s.revision,menu_revision:w.menu_revision,menu:{restaurant_name:'Synthetic tag-check diner',currency:'USD',items:[{name:'Lime lentils',description:'Lentils with lime and herbs',price:12},{name:'Herb rice',description:'Rice with herbs',price:10},{name:'Premium platter',description:'Rice and herbs',price:30}]}}});expect(reviewed.ok()).toBe(true);
  await page.goto('/#feedback');await page.getByLabel('Dish name',{exact:true}).fill('Synthetic previous lunch');await page.getByLabel('Your rating').selectOption('5');await page.getByLabel('Your notes').fill('I love lime.');
  const learning=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/personalization/analyze'&&r.request().method()==='POST',{timeout:45000});await page.getByRole('button',{name:'Save meal feedback'}).click();expect((await learning).ok()).toBe(true);await expect(page.locator('#personalization-status')).toContainText('Review saved and preferences updated');
  const personal=await api('/api/personalization');expect(personal.preferences.some(p=>p.status==='confirmed'&&p.polarity==='like'&&/^lime$/i.test(p.term))).toBe(true);
  await page.goto('/#picks');await expect(page.locator('#recommendation-context')).toContainText('Synthetic tag-check diner');await expect(page.getByRole('button',{name:'Generate recommendations',exact:true})).toBeEnabled();expect(calls).toEqual({learning:1,ranking:0});
  const ranking=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/recommendations'&&r.request().method()==='POST',{timeout:45000});await page.getByRole('button',{name:'Generate recommendations',exact:true}).click();const response=await ranking;expect(response.status()).toBe(200);
  await expect(page.locator('.recommendation-card').first()).toBeVisible();w=await api('/api/menu');expect(w.recommendations.items.some(i=>i.name==='Lime lentils')).toBe(true);
  for(const rec of w.recommendations.items){const item=w.menu.items.find(i=>i.id===rec.item_id);expect(item).toBeTruthy();expect(rec.name).toBe(item.name);expect(rec.price).toBe(item.price);expect(item.price).toBeLessThanOrEqual(20);expect(item.name.includes(rec.evidence)||item.description.includes(rec.evidence)).toBe(true);if(rec.name==='Herb rice')expect(rec.reason).not.toContain('learned');}
  const before=JSON.stringify(w.recommendations);await page.reload();await expect(page.locator('.recommendation-card')).toHaveCount(w.recommendations.items.length);expect(JSON.stringify((await api('/api/menu')).recommendations)).toBe(before);expect(calls).toEqual({learning:1,ranking:1});expect(errors).toEqual([]);
  console.log(JSON.stringify({browser_backend_model_ranking_verified:true,active_tastes_verified:true,source_evidence_and_budget_verified:true,reload_persistence_verified:true,recommendations:w.recommendations.items.length,calls}));
 }finally{
  const s=await api('/api/state');expect((await page.request.delete('/api/state',{headers:H,data:{revision:s.revision}})).ok()).toBe(true);const personal=await api('/api/personalization');expect(personal.reviews).toEqual([]);expect(personal.preferences).toEqual([]);expect((await api('/api/menu')).menu).toBeNull();console.log(JSON.stringify({disposable_workspace_cleared:true}));
 }
});
