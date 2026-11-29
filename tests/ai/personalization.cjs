// Explicit opt-in: one sample review, actual class text service, no private notes.
const {test,expect}=require('@playwright/test');
const H={'X-ForkCast-Request':'1'};
test('real review → suggested tastes → confirmation → another menu recommendations',async({page})=>{
 const calls={analyze:0,ranking:0};
 page.on('request',r=>{if(r.method()==='POST'&&new URL(r.url()).pathname==='/api/personalization/analyze')calls.analyze++;if(r.method()==='POST'&&new URL(r.url()).pathname==='/api/recommendations')calls.ranking++;});
 const api=async(path)=>(await page.request.get(path)).json();
 try{
  let state=await api('/api/state');let workflow=await api('/api/menu');
  const saved=await page.request.put('/api/menu',{headers:H,data:{state_revision:state.revision,menu_revision:workflow.menu_revision,menu:{restaurant_name:'Synthetic first diner',currency:'USD',items:[{name:'Lime garlic lentils',description:'Lentils with lime, garlic, and herbs',price:12},{name:'Sweet soup',description:'Sweet tomato soup',price:9}]}}});expect(saved.ok()).toBe(true);
  const firstMenu=(await saved.json()).menu;
  await page.goto('/#feedback');await expect(page.getByLabel('Review source')).toBeVisible();
  await page.getByLabel('Review source').selectOption('menu');await page.getByLabel('Saved menu dish').selectOption(firstMenu.items[0].id);
  await expect(page.getByLabel('Dish name',{exact:true})).toHaveValue('Lime garlic lentils');
  await page.getByLabel('Your rating').selectOption('5');await page.getByLabel('Your notes').fill('I loved lime and garlic. I disliked sweet sauce.');
  await page.getByRole('button',{name:'Save meal feedback'}).click();await expect(page.locator('#personalization-status')).toContainText('Saved');
  let personal=await api('/api/personalization');expect(personal.reviews).toHaveLength(1);expect(personal.reviews[0].origin).toBe('menu');expect(personal.preferences).toEqual([]);expect(calls).toEqual({analyze:0,ranking:0});
  await page.goto('/#preferences');await page.getByRole('button',{name:'Suggest preferences from my reviews',exact:true}).click();
  await expect(page.locator('#suggested-preferences .preference-entry')).not.toHaveCount(0,{timeout:110000});
  personal=await api('/api/personalization');expect(personal.preferences.every(p=>p.status==='suggested')).toBe(true);
  expect(await page.evaluate(()=>window.ForkCastApp.context.learned_preferences)).toEqual([]);
  for(const p of personal.preferences)for(const e of p.evidence){const review=personal.reviews.find(r=>r.id===e.review_id);expect(review.notes.includes(e.quote)).toBe(true);expect(e.quote.includes(p.term)).toBe(true);}
  const choice=personal.preferences.find(p=>p.polarity==='like'&&/lime|garlic/i.test(p.term));expect(choice).toBeTruthy();
  const card=page.locator('#suggested-preferences .preference-entry').filter({has:page.getByRole('heading',{name:`Like · ${choice.term}`,exact:true})});
  await card.getByRole('button',{name:'Confirm preference',exact:true}).click();await expect(page.locator('#confirmed-preferences')).toContainText(choice.term);
  await page.reload();await expect(page.locator('#confirmed-preferences')).toContainText(choice.term);
  if(process.env.FORKCAST_SCREENSHOT_DIR){
   const fs=require('node:fs'),path=require('node:path');fs.mkdirSync(process.env.FORKCAST_SCREENSHOT_DIR,{recursive:true});
   for(const [label,width,height] of [['desktop',1440,1000],['mobile',320,900]]){
    await page.setViewportSize({width,height});
    for(const view of ['preferences','feedback']){
     await page.goto('/#'+view);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
     await page.screenshot({path:path.join(process.env.FORKCAST_SCREENSHOT_DIR,`step4-${view}-${label}.png`),fullPage:true});
    }
   }
  }

  state=await api('/api/state');workflow=await api('/api/menu');
  const next=await page.request.put('/api/menu',{headers:H,data:{state_revision:state.revision,menu_revision:workflow.menu_revision,manual_replacement:true,menu:{restaurant_name:'Synthetic second diner',currency:'USD',items:[{name:'Lime garlic bean bowl',description:'Beans with lime and garlic',price:13},{name:'Sweet glazed vegetables',description:'Sweet sauce and vegetables',price:11}]}}});expect(next.ok()).toBe(true);
  await page.goto('/?step4=second-menu#picks');
  await expect(page.locator('#recommendation-context')).toContainText('Synthetic second diner');
  await expect.poll(()=>page.evaluate(()=>window.ForkCastPersonalization.enabled)).toBe(true);
  const rankingResponse=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/recommendations'&&r.request().method()==='POST');
  await page.getByRole('button',{name:'Generate recommendations',exact:true}).click();
  const rankedResponse=await rankingResponse;const rankedBody=await rankedResponse.json();
  console.log(JSON.stringify({ranking_status:rankedResponse.status(),detail:rankedBody.detail,returned_items:rankedBody.recommendations?.items?.length}));
  expect(rankedResponse.ok(),JSON.stringify(rankedBody)).toBe(true);
  await expect(page.locator('.recommendation-card')).not.toHaveCount(0,{timeout:110000});
  const ranked=await api('/api/menu');const allowed=new Map(ranked.menu.items.map(i=>[i.id,i]));for(const item of ranked.recommendations.items){expect(item.name).toBe(allowed.get(item.item_id).name);expect(item.price).toBe(allowed.get(item.item_id).price);}
  personal=await api('/api/personalization');expect(personal.reviews[0].menu_snapshot.restaurant_name).toBe('Synthetic first diner');expect(personal.preferences.filter(p=>p.status==='confirmed')).toHaveLength(1);
  expect(calls).toEqual({analyze:1,ranking:1});
  console.log(JSON.stringify({saved_review:personal.reviews[0].dish,suggested:personal.preferences.length,confirmed_term:choice.term,recommendations:ranked.recommendations.items.map(i=>i.name),calls}));
 }finally{const state=await api('/api/state');await page.request.delete('/api/state',{headers:H,data:{revision:state.revision}});}
});
