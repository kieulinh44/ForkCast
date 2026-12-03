// Explicit opt-in: synthetic review → automatic active tastes → real menu ranking.
const {test,expect}=require('@playwright/test');
const H={'X-ForkCast-Request':'1'};
test('real review automatically updates active tastes and future recommendations',async({page})=>{
 const calls={feedback:0,analyze:0,ranking:0};const timings=[];
 page.on('request',request=>{if(request.method()!=='POST')return;const p=new URL(request.url()).pathname;if(p==='/api/feedback')calls.feedback++;if(p==='/api/personalization/analyze')calls.analyze++;if(p==='/api/recommendations')calls.ranking++;});
 page.on('response',response=>{if(new URL(response.url()).pathname==='/api/personalization/analyze')timings.push({status:response.status(),milliseconds:Math.round(response.request().timing().responseStart)});});
 const api=async p=>{const response=await page.request.get(p);expect(response.ok()).toBe(true);return response.json();};
 let cleaned=false;
 try{
  let state=await api('/api/state');let workflow=await api('/api/menu');
  const profile={name:'Sample diner',budget:'20',currency:'USD'};
  const savedState=await page.request.put('/api/state',{headers:H,data:{state:{...state.state,profile,mood:'Light',craving:'Lime lunch'},revision:state.revision}});expect(savedState.ok()).toBe(true);state=await savedState.json();
  const savedMenu=await page.request.put('/api/menu',{headers:H,data:{state_revision:state.revision,menu_revision:workflow.menu_revision,menu:{restaurant_name:'Synthetic first diner',currency:'USD',items:[{name:'Lime lentils',description:'Lentils with lime and herbs',price:12},{name:'Sweet soup',description:'Tomato soup with sweet sauce',price:9}]}}});expect(savedMenu.ok()).toBe(true);const firstMenu=(await savedMenu.json()).menu;
  await page.goto('/#feedback');await expect(page.getByLabel('Review source')).toBeVisible();
  await page.getByLabel('Review source').selectOption('menu');await page.getByLabel('Saved menu dish').selectOption(firstMenu.items[0].id);
  await page.getByLabel('Your rating').selectOption('5');await page.getByLabel('Your notes').fill('I love lime. I dislike sweet sauce.');
  const automaticResponse=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/personalization/analyze'&&r.request().method()==='POST',{timeout:110000});
  await page.getByRole('button',{name:'Save meal feedback'}).click();const learnedResponse=await automaticResponse;expect(learnedResponse.ok(),`Learning status ${learnedResponse.status()}`).toBe(true);
  await expect(page.locator('#personalization-status')).toContainText('Review saved and preferences updated');
  let personal=await api('/api/personalization');expect(personal.reviews).toHaveLength(1);expect(personal.reviews[0].origin).toBe('menu');expect(personal.preferences.length).toBeGreaterThan(0);expect(personal.preferences.every(p=>p.status==='confirmed')).toBe(true);
  expect(calls).toEqual({feedback:1,analyze:1,ranking:0});
  for(const p of personal.preferences)for(const e of p.evidence){const review=personal.reviews.find(r=>r.id===e.review_id);expect(review.notes.includes(e.quote)).toBe(true);expect(e.quote.includes(p.term)).toBe(true);}
  const choice=personal.preferences.find(p=>p.polarity==='like'&&/^lime$/i.test(p.term));expect(choice).toBeTruthy();
  expect((await page.evaluate(()=>ForkCastApp.context.learned_preferences)).some(p=>p.id===choice.id)).toBe(true);
  expect((await api('/api/state')).state.profile).toEqual(profile);
  await page.goto('/#preferences');await expect(page.locator('#confirmed-preferences')).toContainText(choice.term);
  await expect(page.getByRole('button',{name:/Update preferences from my reviews|Suggest preferences from my reviews/})).toHaveCount(0);
  await page.goto('/#feedback');await expect(page.getByLabel('Review source')).toBeVisible();
  await page.getByLabel('Dish name',{exact:true}).fill('Synthetic dumplings');await page.getByLabel('Your rating').selectOption('4');await page.getByLabel('Your notes').fill('Filling was flavorful. The wrapper was the perfect thickness.');
  const descriptiveResponse=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/personalization/analyze'&&r.request().method()==='POST',{timeout:110000});
  await page.getByRole('button',{name:'Save meal feedback'}).click();expect((await descriptiveResponse).ok()).toBe(true);await expect(page.locator('#personalization-status')).toContainText('Review saved and preferences updated');
  personal=await api('/api/personalization');expect(personal.reviews).toHaveLength(2);const descriptiveReview=personal.reviews.find(r=>r.dish==='Synthetic dumplings');expect(personal.preferences.some(p=>p.status==='confirmed'&&p.evidence.some(e=>e.review_id===descriptiveReview.id))).toBe(true);
  await page.goto('/#preferences');await page.reload();await expect(page.locator('#confirmed-preferences')).toContainText(choice.term);expect(calls).toEqual({feedback:2,analyze:2,ranking:0});
  if(process.env.FORKCAST_SCREENSHOT_DIR){const fs=require('node:fs'),path=require('node:path');fs.mkdirSync(process.env.FORKCAST_SCREENSHOT_DIR,{recursive:true});for(const [label,width,height]of[['desktop',1440,1000],['mobile',320,1000]]){await page.setViewportSize({width,height});for(const view of['preferences','feedback']){await page.goto('/#'+view);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);await page.screenshot({path:path.join(process.env.FORKCAST_SCREENSHOT_DIR,`auto-learning-${view}-${label}.png`),fullPage:true});}}}
  state=await api('/api/state');workflow=await api('/api/menu');
  const next=await page.request.put('/api/menu',{headers:H,data:{state_revision:state.revision,menu_revision:workflow.menu_revision,manual_replacement:true,menu:{restaurant_name:'Synthetic second diner',currency:'USD',items:[{name:'Lime bean bowl',description:'Beans with lime and herbs',price:13},{name:'Sweet glazed vegetables',description:'Vegetables with sweet sauce',price:11}]}}});expect(next.ok()).toBe(true);
  await page.goto('/?auto-learning=second-menu#picks');await expect(page.locator('#recommendation-context')).toContainText('Synthetic second diner');await expect.poll(()=>page.evaluate(()=>ForkCastPersonalization.enabled)).toBe(true);
  await expect(page.locator('#recommendation-context')).toContainText(choice.term);
  const rankingResponse=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/recommendations'&&r.request().method()==='POST',{timeout:110000});await page.getByRole('button',{name:'Generate recommendations',exact:true}).click();expect((await rankingResponse).ok()).toBe(true);
  await expect(page.locator('.recommendation-card')).not.toHaveCount(0);const ranked=await api('/api/menu');const allowed=new Map(ranked.menu.items.map(i=>[i.id,i]));for(const item of ranked.recommendations.items){expect(item.name).toBe(allowed.get(item.item_id).name);expect(item.price).toBe(allowed.get(item.item_id).price);}expect(ranked.recommendations.items.some(i=>i.name==='Lime bean bowl')).toBe(true);
  personal=await api('/api/personalization');expect(personal.reviews[0].menu_snapshot.restaurant_name).toBe('Synthetic first diner');expect(personal.preferences.every(p=>p.status==='confirmed')).toBe(true);expect((await api('/api/state')).state.profile).toEqual(profile);expect(calls).toEqual({feedback:2,analyze:2,ranking:1});
  console.log(JSON.stringify({automatic_active_preferences_verified:true,descriptive_review_verified:true,persistence_and_next_menu_verified:true,preferences:personal.preferences.length,recommendations:ranked.recommendations.items.length,calls,timings}));
 }finally{const state=await api('/api/state');const result=await page.request.delete('/api/state',{headers:H,data:{revision:state.revision}});expect(result.ok()).toBe(true);const personal=await api('/api/personalization');expect(personal.reviews).toEqual([]);expect(personal.preferences).toEqual([]);cleaned=true;console.log(JSON.stringify({disposable_workspace_cleared:cleaned}));}
});
