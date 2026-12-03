const {test,expect}=require('@playwright/test');
const fs=require('node:fs/promises');
const path=require('node:path');
const root=path.resolve(__dirname,'..');
const empty=()=>({profile:{},mood:'',craving:'',menuUrl:'',feedback:[]});
const review=(id='review-1')=>({id,dish:'Tomato soup',rating:4,notes:'Loved the smoky tomato flavor.',restaurant_name:'Sample Diner',origin:'manual',created_at:1795950000,updated_at:1795950000});
const pref=()=>({id:'pref-1',term:'smoky tomato',polarity:'like',status:'suggested',origin:'ai',evidence:[{review_id:'review-1',quote:'smoky tomato flavor'}]});
async function setup(page,{flag=true,reviews=[],preferences=[],initialHold=null,initialFail=0,preview=false}={}){
 const api={revision:2,pr:0,state:empty(),reviews,preferences,calls:[],allCalls:[],fail:0,hold:null,readHold:initialHold,readFail:initialFail,malformed:false,menuRevision:7,recommendations:null};
 api.persona=()=>({state_revision:api.revision,personalization_revision:api.pr,reviews:api.reviews,preferences:api.preferences});
 api.state.feedback=reviews.map(({dish,rating,notes,photo})=>({dish,rating,notes,...(photo?{photo}:{})}));
 api.menu={restaurant_name:'Sample Diner',currency:'USD',source:'manual',reviewed:true,items:Array.from({length:500},(_,i)=>({id:`dish-${i}`,name:`Dish ${i}`,description:'Sample menu description',price:null,price_note:''})),warnings:[]};
 await page.route('http://forkcast.test/**',async r=>{
  const u=new URL(r.request().url()),p=u.pathname,method=r.request().method();
  if(!p.startsWith('/api/')){const file=path.join(root,p==='/'?'index.html':p);try{return await r.fulfill({body:await fs.readFile(file),contentType:p.endsWith('.js')?'text/javascript':p.endsWith('.css')?'text/css':p.endsWith('.svg')?'image/svg+xml':'text/html'});}catch{return r.fulfill({status:404,body:''});}}
  const body=method==='GET'?null:r.request().postDataJSON();api.allCalls.push({p,method,body});
  if(p==='/api/health')return r.fulfill(preview?{status:404,json:{}}:{json:{ok:true,database:{ok:true,schema_version:4},features:{preference_learning:flag,recommendations:true},services:{}}});
  if(p==='/api/state'){
   if(method==='PUT'){
    if(body.revision!==api.revision)return r.fulfill({status:409,json:{detail:'conflict'}});
    api.state=body.state;api.revision++;api.pr++;
    api.reviews=api.state.feedback.map((x,i)=>({...review(`review-${i+1}`),...x,restaurant_name:'',origin:'manual'}));api.preferences=[];
   }
   if(method==='DELETE'){api.state=empty();api.revision++;api.pr++;api.reviews=[];api.preferences=[];api.menu=null;api.menuRevision++;api.recommendations=null;}
   return r.fulfill({json:{state:api.state,revision:api.revision}});
  }
  const menuEnvelope=()=>({state_revision:api.revision,menu_revision:api.menuRevision,menu:api.menu,recommendations:api.recommendations,context_changed:false});
  if(p==='/api/menu')return r.fulfill({json:menuEnvelope()});
  if(p==='/api/recommendations'&&method==='POST'){
   if(api.generationHold)await api.generationHold;
   if(body.state_revision!==api.revision||body.menu_revision!==api.menuRevision)return r.fulfill({status:409,json:{detail:'conflict'}});
   const item=api.menu.items[0];api.menuRevision++;
   api.recommendations={items:[{item_id:item.id,name:item.name,description:item.description,price:item.price,currency:api.menu.currency,reason:'Synthetic reviewed-menu match',evidence:item.description,budget_status:'not_set',cautions:[]}],excluded:[],message:'Suggestions from your reviewed menu.',warnings:[]};
   return r.fulfill({json:menuEnvelope()});
  }
  if(p==='/api/menu/import-jobs/active')return r.fulfill({json:{job:null}});
  if(p.startsWith('/api/personalization')||p.startsWith('/api/feedback')){
   const body=method==='GET'?null:r.request().postDataJSON();api.calls.push({p,method,body,headers:r.request().headers()});
   if(method==='GET'){
    const snapshot=structuredClone(api.persona());if(api.readHold)await api.readHold;
    await r.fulfill(api.readFail?{status:api.readFail,json:{detail:'unavailable'}}:{json:snapshot}).catch(()=>{});
    api.readSettled=(api.readSettled||0)+1;return;
   }
   if(p.endsWith('/analyze')&&api.learningHold)await api.learningHold;
   if(api.hold)await api.hold;
   if(api.fail)return r.fulfill({status:api.fail,json:{detail:'private unsafe error'}});
   if(api.malformed)return r.fulfill({json:{revision:100,state:api.state,personalization:{preferences:[]}}});
   if(body.state_revision!==api.revision||body.personalization_revision!==api.pr)return r.fulfill({status:409,json:{detail:'conflict'}});
   if(p==='/api/feedback'&&method==='POST')api.reviews.unshift({...review(`review-${api.reviews.length+1}`),...body,...(body.item_id?{dish:api.menu.items.find(x=>x.id===body.item_id).name,restaurant_name:api.menu.restaurant_name,origin:'menu',menu_snapshot:{name:api.menu.items.find(x=>x.id===body.item_id).name,restaurant_name:api.menu.restaurant_name,source:'manual'}}:{origin:'manual'})});
   else if(p.startsWith('/api/feedback/')&&method==='PATCH'){const id=p.split('/').at(-1);api.reviews=api.reviews.map(x=>x.id===id?{...x,...body,photo:body.photo}:x);api.preferences=[];}
   else if(p==='/api/feedback'&&method==='DELETE'){api.reviews=[];api.preferences=[];}
   else if(p.startsWith('/api/feedback/')&&method==='DELETE'){api.reviews=api.reviews.filter(x=>x.id!==p.split('/').at(-1));api.preferences=[];}
   else if(p.endsWith('/analyze')){const saved=api.reviews.find(r=>(!body.review_id||r.id===body.review_id)&&r.notes.includes('smoky tomato flavor'));api.preferences=saved?[{...pref(),status:body.apply?'confirmed':'suggested',evidence:[{review_id:saved.id,quote:'smoky tomato flavor'}]}]:[];}
   else if(p==='/api/personalization/preferences'&&method==='DELETE')api.preferences=[];
   else if(p.startsWith('/api/personalization/preferences/')&&method==='DELETE')api.preferences=api.preferences.filter(x=>x.id!==p.split('/').at(-1));
   else if(method==='PATCH')api.preferences=api.preferences.map(x=>x.id===p.split('/').at(-1)?{...x,...body,origin:body.term!==x.term?'user_edited':x.origin}:x);
   api.revision++;api.pr++;api.state.feedback=api.reviews.map(({dish,rating,notes,photo})=>({dish,rating,notes,...(photo?{photo}:{})}));
   return r.fulfill({json:{revision:api.revision,state:api.state,personalization:api.persona()}});
  }
  return r.fulfill({status:404,json:{}});
 });
 await page.goto('http://forkcast.test/#feedback');
 await expect.poll(()=>page.evaluate(()=>window.ForkCastApp?.ready)).toBe(true);
 return api;
}
test('feature gate loads history with GET only; manual save adopts server revision without overwriting profile DOM',async({page})=>{
 const api=await setup(page);
 await expect(page.getByLabel('Review source')).toBeVisible();
 expect(api.calls.filter(x=>x.method!=='GET')).toEqual([]);
 await page.evaluate(()=>location.hash='profile');
 await page.getByLabel('Display name').fill('Unsaved diner');
 await page.evaluate(()=>location.hash='feedback');
 await page.getByLabel('Dish name',{exact:true}).fill('Soup <img src=x onerror=alert(1)>');
 await page.getByLabel('Your rating').selectOption('4');await page.getByLabel('Your notes').fill('Loved it');
 await page.getByRole('button',{name:'Save meal feedback'}).click();
 await expect(page.locator('#feedback-list')).toContainText('Soup <img');
 expect(api.calls.find(x=>x.method==='POST').body).toMatchObject({state_revision:2,personalization_revision:0,dish:'Soup <img src=x onerror=alert(1)>',rating:4,notes:'Loved it'});
 expect(api.calls.find(x=>x.method==='POST').headers['x-forkcast-request']).toBe('1');
 await expect(page.locator('#personalization-status')).toContainText('Review saved');
 expect(await page.evaluate(()=>window.ForkCastApp.revision)).toBe(4);
 expect(await page.locator('#feedback-list img').count()).toBe(0);
 await expect(page.locator('#profile-form [name=name]')).toHaveValue('Unsaved diner');
 expect(api.calls.filter(x=>x.p.endsWith('/analyze'))).toHaveLength(1);
});
test('500-item current-menu selector and ordered event preserve source authority; edit failure retains photo and original revisions',async({page})=>{
 const api=await setup(page,{reviews:[{...review(),photo:'data:image/jpeg;base64,YQ=='}]});
 await expect(page.getByLabel('Review source')).toBeVisible();
 await page.evaluate(()=>window.dispatchEvent(new CustomEvent('forkcast:review-dish',{detail:{item_id:'dish-499',menu_revision:7}})));
 await expect(page.getByLabel('Dish name',{exact:true})).toHaveValue('Dish 499');
 await expect(page.getByLabel('Dish name',{exact:true})).toHaveAttribute('readonly','');
 await expect(page.locator('#feedback-form').getByLabel('Restaurant name',{exact:true})).toHaveValue('Sample Diner');
 await page.getByLabel('Your rating').selectOption('5');await page.getByRole('button',{name:'Save meal feedback'}).click();
 await expect(page.locator('#feedback-list')).toContainText('Dish 499');
 expect(api.calls.find(x=>x.method==='POST').body).toMatchObject({item_id:'dish-499',menu_revision:7,dish:'Dish 499',restaurant_name:'Sample Diner'});
 await page.locator('#review-review-1').getByRole('button',{name:'Edit review'}).click();
 await page.getByLabel('Your notes').fill('Keep my edited notes');
 api.fail=413;await page.getByRole('button',{name:'Save changes',exact:true}).click();
 await expect(page.locator('#personalization-status')).toContainText('photo and input');
 await expect(page.getByLabel('Your notes')).toHaveValue('Keep my edited notes');
 expect(api.calls.filter(x=>x.method==='PATCH').at(-1).body).toMatchObject({state_revision:3,personalization_revision:1,photo:'data:image/jpeg;base64,YQ=='});
 api.revision=4;api.pr=2;
 await page.evaluate(()=>window.dispatchEvent(new Event('forkcast:saved')));
 await page.waitForTimeout(50);api.fail=0;
 await page.getByRole('button',{name:'Save changes',exact:true}).click();
 await expect(page.locator('#personalization-status')).toContainText('another tab');
 expect(api.calls.filter(x=>x.method==='PATCH').at(-1).body).toMatchObject({state_revision:3,personalization_revision:1});
 await page.getByRole('button',{name:'Cancel edit',exact:true}).click();
 await page.evaluate(()=>window.dispatchEvent(new CustomEvent('forkcast:review-dish',{detail:{item_id:'dish-499',menu_revision:6}})));
 await expect(page.locator('#personalization-status')).toContainText('expired');
});
test('earlier suggested tastes still support edit and confirmation; active tastes support update delete and reset',async({page})=>{
 const api=await setup(page,{reviews:[review()],preferences:[pref()]});
 await page.evaluate(()=>location.hash='preferences');
 await expect(page.locator('.personalization-panel')).toBeVisible();
 expect(api.calls.filter(x=>x.method==='POST')).toHaveLength(0);
 await expect(page.locator('#suggested-preferences')).toContainText('smoky tomato');
 expect(await page.evaluate(()=>window.ForkCastApp.context.learned_preferences)).toEqual([]);
 await expect(page.locator('#suggested-preferences blockquote')).toHaveText('smoky tomato flavor');
 await expect(page.locator('#suggested-preferences')).toContainText('Tomato soup');
 await page.locator('#suggested-preferences').getByRole('button',{name:'Edit preference',exact:true}).click();
 await page.getByLabel('Preference term').fill('smoky dishes');await page.getByRole('button',{name:'Save preference',exact:true}).click();
 await expect(page.locator('#suggested-preferences')).toContainText('Edited by you');
 expect(api.calls.filter(x=>x.method==='PATCH').at(-1).body.status).toBe('suggested');
 await page.getByRole('button',{name:'Confirm preference',exact:true}).click();
 await expect(page.locator('#confirmed-preferences')).toContainText('smoky dishes');
 expect(await page.evaluate(()=>window.ForkCastApp.context.learned_preferences)).toEqual([{id:'pref-1',term:'smoky dishes',polarity:'like'}]);
 await page.locator('#confirmed-preferences').getByRole('button',{name:'Edit preference',exact:true}).click();
 await page.getByLabel('Preference term').fill('smoky soups');await page.getByRole('button',{name:'Save preference',exact:true}).click();
 expect(api.calls.filter(x=>x.method==='PATCH').at(-1).body.status).toBe('confirmed');
 await page.getByRole('button',{name:'Delete preference',exact:true}).click();
 await expect(page.locator('#confirmed-preferences')).not.toContainText('smoky soups');
 await page.evaluate(()=>location.hash='feedback');await page.getByLabel('Dish name',{exact:true}).fill('New soup');await page.getByLabel('Your rating').selectOption('4');await page.getByLabel('Your notes').fill('Loved the smoky tomato flavor.');await page.getByRole('button',{name:'Save meal feedback'}).click();await expect(page.locator('#personalization-status')).toContainText('preferences updated');await page.evaluate(()=>location.hash='preferences');
 await expect(page.locator('#confirmed-preferences')).toContainText('smoky tomato');
 page.once('dialog',d=>d.accept());await page.getByRole('button',{name:'Reset learned preferences',exact:true}).click();
 await expect(page.locator('#confirmed-preferences')).not.toContainText('smoky tomato');await expect(page.locator('#suggested-preferences')).not.toContainText('smoky tomato');expect(api.reviews).toHaveLength(2);
 expect(api.calls.filter(x=>x.p.endsWith('/analyze'))).toHaveLength(1);
});
test('canonical review bounds accept 200-character dishes and 5000-character notes',async({page})=>{
 await setup(page,{reviews:[{...review(),dish:'D'.repeat(200),notes:'N'.repeat(5000)}]});
 await expect(page.getByLabel('Review source')).toBeVisible();
 await expect(page.getByLabel('Dish name',{exact:true})).toHaveAttribute('maxlength','200');
 await expect(page.getByLabel('Your notes')).toHaveAttribute('maxlength','5000');
 await expect(page.locator('#feedback-list strong')).toHaveText('D'.repeat(200));
});
for(const [name,changes] of [
 ['invalid identifier',{id:'unsafe/id'}],['blank dish',{dish:'   '}],['string timestamp',{created_at:'2026-11-29'}],['unknown origin',{origin:'photo'}]
])test(`rejects ${name} before enabling mutations`,async({page})=>{
 await setup(page,{reviews:[{...review(),...changes}]});
 await expect(page.locator('#personalization-status')).toContainText('invalid review');
 expect(await page.evaluate(()=>window.ForkCastPersonalization.enabled)).toBe(false);
});
for(const [name,evidence] of [
 ['empty',[]],['blank',[{review_id:'review-1',quote:' '}]],['oversized',[{review_id:'review-1',quote:'x'.repeat(501)}]],['too many',Array.from({length:21},()=>({review_id:'review-1',quote:'smoky'}))],['missing reference',[{review_id:'missing',quote:'smoky'}]]
])test(`rejects ${name} evidence`,async({page})=>{
 await setup(page,{reviews:[{...review(),notes:' '+ 'x'.repeat(501)+' smoky'}],preferences:[{...pref(),evidence}]});
 await expect(page.locator('#personalization-status')).toContainText('invalid preference evidence');
 expect(await page.evaluate(()=>window.ForkCastPersonalization.enabled)).toBe(false);
});
test('clear resets expanded editors, retained photos, linked source and stale GET without resurrection',async({page})=>{
 const api=await setup(page,{reviews:[{...review(),photo:'data:image/jpeg;base64,YQ=='}],preferences:[{...pref(),status:'confirmed'}]});
 await page.getByRole('button',{name:'Edit review',exact:true}).click();
 await page.getByLabel('Your notes').fill('Unsaved review edit');
 await page.evaluate(()=>location.hash='preferences');
 await page.getByRole('button',{name:'Edit preference',exact:true}).click();
 await page.getByLabel('Preference term').fill('Unsaved preference edit');
 let release;api.readHold=new Promise(r=>release=r);
 const count=api.calls.length;await page.evaluate(()=>window.dispatchEvent(new Event('forkcast:saved')));
 await expect.poll(()=>api.calls.length).toBeGreaterThan(count);
 await page.evaluate(()=>window.dispatchEvent(new Event('forkcast:cleared')));
 await expect(page.getByLabel('Preference term')).toHaveCount(0);
 await expect(page.locator('#confirmed-preferences')).not.toContainText('smoky tomato');
 await expect(page.locator('#feedback-form [name=notes]')).toHaveValue('');
 await expect(page.locator('#meal-photo-preview')).toBeHidden();
 await expect(page.locator('#personalization-status')).toHaveText('');
 await expect(page.locator('#learning-status')).toHaveText('');
 release();await page.waitForTimeout(100);
 await expect(page.locator('#feedback-list')).not.toContainText('Tomato soup');
 expect(await page.evaluate(()=>window.ForkCastApp.context.learned_preferences)).toEqual([]);
 await page.evaluate(()=>location.hash='feedback');
 await expect(page.getByLabel('Review source')).toBeEnabled();
 await expect(page.getByRole('button',{name:'Cancel edit',exact:true})).toBeHidden();
});
test('initial confirmed preferences publish refreshed context exactly once without GET loop',async({page})=>{
 await page.addInitScript(()=>{window.savedContexts=[];window.addEventListener('forkcast:saved',()=>window.savedContexts.push(window.ForkCastApp.context.learned_preferences));});
 const api=await setup(page,{reviews:[review()],preferences:[{...pref(),status:'confirmed'}]});
 await expect.poll(()=>page.evaluate(()=>window.savedContexts.some(x=>x?.[0]?.id==='pref-1'))).toBe(true);
 await page.waitForTimeout(100);expect(api.calls.filter(x=>x.method==='GET')).toHaveLength(1);
});
for(const flag of [true,false])test(`feature copy is honest when preference learning is ${flag}`,async({page})=>{
 const api=await setup(page,{flag});
 const footer=page.locator('#feedback-form .form-footer p');
 expect(api.calls.filter(x=>x.method!=='GET')).toHaveLength(0);
 if(flag){
  await expect(footer).toContainText('automatically');
  await expect(page.locator('#features-health')).toContainText('automatically update learned tastes');
  await expect(page.locator('#view-feedback .lede')).toContainText('Reviews personalize future suggestions');
  await expect(page.locator('#view-preferences .lede')).not.toContainText('future');
  await expect(page.locator('#view-preferences .info-row p')).not.toContainText('Future');
 }else{
  await expect(footer).toContainText('without AI analysis');
  await expect(page.locator('#features-health')).toContainText('Preference learning is not connected');
  expect(api.calls).toHaveLength(0);
  await page.evaluate(()=>location.hash='preferences');
  await expect(page.locator('#view-preferences .empty-state')).toBeVisible();
 }
});
test('clear meal history confirms intent and deletes only reviews plus derived preferences',async({page})=>{
 const api=await setup(page,{reviews:[review()],preferences:[{...pref(),status:'confirmed'}]});
 await page.locator('#history-options > summary').click();
 await expect(page.getByRole('button',{name:'Clear meal history',exact:true})).toBeVisible();
 page.once('dialog',d=>d.dismiss());await page.getByRole('button',{name:'Clear meal history',exact:true}).click();
 expect(api.calls.filter(x=>x.method==='DELETE')).toHaveLength(0);
 page.once('dialog',d=>d.accept());await page.getByRole('button',{name:'Clear meal history',exact:true}).click();
 await expect(page.locator('#feedback-list')).not.toContainText('Tomato soup');
 expect(api.calls.find(x=>x.method==='DELETE')).toMatchObject({p:'/api/feedback',body:{state_revision:2,personalization_revision:0}});
 expect(await page.evaluate(()=>window.ForkCastApp.context.learned_preferences)).toEqual([]);
});
test('320px preference editor wraps long terms, retains diner components, and supports keyboard cancel',async({page},testInfo)=>{
 await page.setViewportSize({width:320,height:740});
 await setup(page,{reviews:[{...review(),notes:'x'.repeat(500)}],preferences:[{...pref(),term:'x'.repeat(120),evidence:[{review_id:'review-1',quote:'x'.repeat(500)}]}]});
 await page.evaluate(()=>location.hash='preferences');
 const edit=page.getByRole('button',{name:'Edit preference',exact:true});await edit.focus();await page.keyboard.press('Enter');
 await expect(page.getByLabel('Preference term')).toBeFocused();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=320)).toBe(true);
 await expect(page.locator('.preference-entry')).toHaveCSS('border-left-width','4px');
 await expect(page.locator('.personalization-panel')).toContainText(/medical/i);
 // Fixed offscreen skip links can appear inside scrolled full-page captures.
 expect(await page.locator('.skip-link').evaluate(n=>n.getBoundingClientRect().bottom)).toBeLessThanOrEqual(0);
 await page.evaluate(()=>window.scrollTo(0,0));
 await page.screenshot({path:testInfo.outputPath('preferences-320.png'),fullPage:true});
 await page.getByRole('button',{name:'Cancel preference edit',exact:true}).focus();await page.keyboard.press('Enter');
 await expect(page.getByLabel('Preference term')).toHaveCount(0);
});
test('malformed mutation responses never advance app state or discard unsaved input',async({page})=>{
 const api=await setup(page,{reviews:[review()]});
 await page.getByRole('button',{name:'Edit review',exact:true}).click();
 await page.getByLabel('Your notes').fill('Keep my draft');api.malformed=true;
 await page.getByRole('button',{name:'Save changes',exact:true}).click();
 await expect(page.locator('#personalization-status')).toContainText('invalid personalization');
 expect(await page.evaluate(()=>window.ForkCastApp.revision)).toBe(2);
 await expect(page.getByLabel('Your notes')).toHaveValue('Keep my draft');
 await expect(page.getByLabel('Review source')).toBeDisabled();
 api.malformed=false;await page.getByRole('button',{name:'Save changes',exact:true}).click();
 await expect(page.locator('#feedback-list')).toContainText('Keep my draft');
 expect(api.calls.filter(x=>x.method==='PATCH').at(-1).body).toMatchObject({state_revision:2,personalization_revision:0});
});
test('all personalization controls stay locked through writes and photo reset cannot unlock edit mode',async({page})=>{
 const api=await setup(page,{reviews:[review()],preferences:[pref()]});
 await page.getByRole('button',{name:'Edit review',exact:true}).click();
 let release;api.hold=new Promise(r=>release=r);api.fail=413;
 await page.getByRole('button',{name:'Save changes',exact:true}).click();
 await expect.poll(()=>api.calls.some(x=>x.method==='PATCH')).toBe(true);
 expect(await page.locator('[data-personalization-control]:not(:disabled)').count()).toBe(0);
 await page.evaluate(()=>window.ForkCastApp.resetMealPhoto());
 await expect(page.getByRole('button',{name:'Save changes',exact:true})).toBeDisabled();
 await expect(page.getByLabel('Review source')).toBeDisabled();
 release();await expect(page.locator('#personalization-status')).toContainText('photo and input');
 await expect(page.getByLabel('Review source')).toBeDisabled();
 await expect(page.getByRole('button',{name:'Cancel edit',exact:true})).toBeEnabled();
});
test('late automatic AI completion after clear cannot restore preferences, editor, or statuses',async({page})=>{
 const api=await setup(page,{reviews:[review()]});await expect(page.getByLabel('Review source')).toBeVisible();
 let release;api.learningHold=new Promise(r=>release=r);
 await page.getByLabel('Dish name',{exact:true}).fill('New soup');await page.getByLabel('Your rating').selectOption('4');await page.getByLabel('Your notes').fill('Loved the smoky tomato flavor.');await page.getByRole('button',{name:'Save meal feedback'}).click();
 await expect.poll(()=>api.calls.some(x=>x.p.endsWith('/analyze'))).toBe(true);
 await page.evaluate(()=>window.dispatchEvent(new Event('forkcast:cleared')));
 release();await expect.poll(()=>page.evaluate(()=>window.ForkCastApp.busy)).toBe(false);
 await expect(page.locator('#learning-status')).toHaveText('');
 await expect(page.locator('#personalization-status')).toHaveText('');
 await expect(page.locator('#suggested-preferences')).not.toContainText('smoky tomato');
 expect(await page.evaluate(()=>window.ForkCastApp.revision)).toBe(3);
 expect(api.calls.filter(x=>x.p.endsWith('/analyze'))).toHaveLength(1);
});
test('missing and hostile photo values are not inserted as image sources or markup',async({page})=>{
 await setup(page,{reviews:[review(),{...review('review-2'),photo:'\"><img src=x onerror=alert(1)>'},{...review('review-3'),photo:'javascript:alert(1)'}]});
 await expect(page.locator('#feedback-list article')).toHaveCount(3);
 await expect(page.locator('#feedback-list img')).toHaveCount(0);
 await page.locator('#review-review-2').getByRole('button',{name:'Edit review',exact:true}).click();
 await expect(page.locator('#meal-photo-preview')).toBeHidden();
});
test('learning warns that notes themselves go over unencrypted HTTP and blocks preference writes while a review is dirty',async({page})=>{
 const api=await setup(page,{reviews:[review()],preferences:[pref()]});
 await page.getByLabel('Dish name',{exact:true}).fill('Unsaved meal');
 await page.evaluate(()=>location.hash='preferences');
 await expect(page.locator('.personalization-panel .safety')).toContainText('unencrypted HTTP');
 await expect(page.locator('.personalization-panel .safety')).toContainText('sample notes');
 await expect(page.locator('.personalization-panel .safety')).toContainText('private health');
 await page.getByRole('button',{name:'Confirm preference',exact:true}).click();
 await expect(page.locator('#learning-status')).toContainText('Save or cancel your meal review');
 expect(api.calls.filter(x=>x.method!=='GET')).toHaveLength(0);
 await expect(page.locator('#feedback-form [name=dish]')).toHaveValue('Unsaved meal');
 await page.evaluate(()=>location.hash='feedback');
 await page.getByRole('button',{name:'Cancel edit',exact:true}).click();
 await page.evaluate(()=>location.hash='preferences');
 await page.getByRole('button',{name:'Confirm preference',exact:true}).click();
 await expect(page.locator('#confirmed-preferences')).toContainText('smoky tomato');
 expect(api.calls.filter(x=>x.p.endsWith('/analyze'))).toHaveLength(0);
});
test('startup canonical context blocks legacy review writes until history is ready',async({page})=>{
 let release;const initialHold=new Promise(resolve=>release=resolve);
 const api=await setup(page,{initialHold});
 await expect.poll(()=>api.calls.filter(x=>x.method==='GET').length).toBe(1);
 const save=page.locator('#feedback-form button[type=submit]');
 await expect(save).toBeDisabled();
 await expect(page.locator('#profile-form button[type=submit]')).toBeDisabled();
 await page.evaluate(()=>{
  const form=document.getElementById('feedback-form');form.elements.dish.value='Premature review';form.elements.rating.value='4';
  form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));
 });
 expect(api.allCalls.filter(x=>x.method!=='GET')).toEqual([]);
 release();await expect(page.getByLabel('Review source')).toBeVisible();await expect(save).toBeEnabled();
 await page.evaluate(()=>location.hash='profile');await page.getByLabel('Display name').fill('Unsaved diner');
 await page.evaluate(()=>location.hash='feedback');
 await page.getByLabel('Dish name',{exact:true}).fill('Saved after startup');await page.getByLabel('Your rating').selectOption('4');
 await save.click();await expect(page.locator('#feedback-list')).toContainText('Saved after startup');
 await page.getByLabel('Dish name',{exact:true}).fill('Next saved review');await page.getByLabel('Your rating').selectOption('5');
 await save.click();await expect(page.locator('#feedback-list article')).toHaveCount(2);
 expect(api.calls.filter(x=>x.method==='POST').map(x=>x.body)).toMatchObject([{state_revision:2,personalization_revision:0},{state_revision:3,personalization_revision:1}]);
 expect(api.allCalls.filter(x=>x.p==='/api/state'&&x.method==='PUT')).toEqual([]);
 expect(api.reviews.map(x=>x.dish)).toEqual(['Next saved review','Saved after startup']);
 await expect(page.locator('#profile-form [name=name]')).toHaveValue('Unsaved diner');
 expect(api.calls.filter(x=>x.p.endsWith('/analyze'))).toEqual([]);
});
test('startup canonical context blocks generation then retains the one explicit committed result',async({page})=>{
 let release;const initialHold=new Promise(resolve=>release=resolve);
 const api=await setup(page,{initialHold,reviews:[review()],preferences:[{...pref(),status:'confirmed'}]});
 await page.evaluate(()=>location.hash='picks');
 await expect.poll(()=>api.allCalls.filter(x=>x.p==='/api/menu').length).toBeGreaterThan(0);
 const generate=page.locator('#generate-recommendations');await expect(generate).toBeDisabled();
 await page.evaluate(()=>document.getElementById('generate-recommendations').dispatchEvent(new MouseEvent('click',{bubbles:true})));
 expect(api.allCalls.filter(x=>x.method!=='GET')).toEqual([]);
 release();await expect(generate).toBeEnabled();
 expect(await page.evaluate(()=>ForkCastApp.context.learned_preferences)).toEqual([{id:'pref-1',term:'smoky tomato',polarity:'like'}]);
 // Startup job recovery must wait for the same lock, not silently skip while initialization owns it.
 await expect.poll(()=>api.allCalls.filter(x=>x.p==='/api/menu/import-jobs/active').length).toBe(1);
 let finish;api.generationHold=new Promise(resolve=>finish=resolve);
 await generate.click();await expect.poll(()=>api.allCalls.filter(x=>x.p==='/api/recommendations').length).toBe(1);
 await expect(generate).toBeDisabled();finish();
 await expect(page.locator('.recommendation-card')).toHaveCount(1);await expect(generate).toBeEnabled();
 expect(api.recommendations.items).toHaveLength(1);
 expect(api.allCalls.filter(x=>x.p==='/api/recommendations')).toMatchObject([{method:'POST',body:{state_revision:2,menu_revision:7}}]);
 expect(api.calls.filter(x=>x.p.endsWith('/analyze'))).toEqual([]);
});
for(const phase of ['initial','refresh'])test(`${phase} personalization snapshot cannot replace a newer adopted state`,async({page})=>{
 let release;const held=new Promise(resolve=>release=resolve);
 const api=await setup(page,{reviews:[review()],preferences:[{...pref(),status:'confirmed'}],initialHold:phase==='initial'?held:null});
 if(phase==='refresh'){
  await expect(page.getByLabel('Review source')).toBeVisible();
  await page.getByRole('button',{name:'Edit review',exact:true}).click();await page.getByLabel('Your notes').fill('Keep the original review base');
  api.readHold=held;
  api.reviews=[{...review(),dish:'Stale snapshot dish'}];api.preferences=[{...pref(),status:'confirmed',term:'Stale snapshot taste'}];
 }
 await page.evaluate(state=>ForkCastApp.acceptExternalState({revision:3,state}),empty());
 await expect.poll(()=>api.calls.filter(x=>x.method==='GET').length).toBe(phase==='initial'?1:2);
 const reads=api.calls.filter(x=>x.method==='GET').length;
 const response=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/personalization');
 api.revision=3;api.pr=1;
 release();await response;
 await expect(page.locator('#personalization-status')).toContainText('another tab');
 if(phase==='initial'){
  expect(await page.evaluate(()=>ForkCastPersonalization.enabled)).toBe(false);
  expect(await page.evaluate(()=>ForkCastApp.context.learned_preferences)).toEqual([]);
  await expect(page.locator('#feedback-list')).not.toContainText('Tomato soup');
 }else{
  await expect(page.locator('#feedback-list')).not.toContainText('Stale snapshot dish');
  expect(await page.evaluate(()=>ForkCastApp.context.learned_preferences)).toEqual([{id:'pref-1',term:'smoky tomato',polarity:'like'}]);
  await expect(page.getByLabel('Your notes')).toHaveValue('Keep the original review base');
  await page.getByRole('button',{name:'Save changes',exact:true}).click();
  await expect.poll(()=>api.calls.filter(x=>x.method==='PATCH').length).toBe(1);
  expect(api.calls.find(x=>x.method==='PATCH').body).toMatchObject({state_revision:2,personalization_revision:0});
  await expect(page.getByLabel('Your notes')).toHaveValue('Keep the original review base');
 }
 expect(await page.evaluate(()=>ForkCastApp.revision)).toBe(3);
 expect(api.calls.filter(x=>x.method==='GET')).toHaveLength(reads);
 await expect(page.locator('#feedback-form button[type=submit]')).toBeEnabled();
});
test('failed startup personalization releases writes and still performs GET-only import recovery',async({page})=>{
 let release;const initialHold=new Promise(resolve=>release=resolve);
 const api=await setup(page,{initialHold,initialFail:503,reviews:[review()],preferences:[{...pref(),status:'confirmed'}]});
 await expect.poll(()=>api.calls.length).toBe(1);await expect(page.locator('#clear-data')).toBeDisabled();
 release();await page.evaluate(()=>ForkCastPersonalization.initializationPromise);
 await expect(page.locator('#personalization-status')).toContainText('Request failed');
 await expect(page.locator('#feedback-form button[type=submit]')).toBeEnabled();await expect(page.locator('#clear-data')).toBeEnabled();
 await expect.poll(()=>api.allCalls.filter(x=>x.p==='/api/menu/import-jobs/active').length).toBe(1);
 expect(await page.evaluate(()=>ForkCastPersonalization.enabled)).toBe(false);
 expect(await page.evaluate(()=>ForkCastApp.context.learned_preferences)).toEqual([]);
 expect(api.allCalls.filter(x=>x.method!=='GET')).toEqual([]);
});
test('clear during startup aborts initialization and unlocks without late context resurrection',async({page})=>{
 let release;const initialHold=new Promise(resolve=>release=resolve);
 const api=await setup(page,{initialHold,reviews:[review()],preferences:[{...pref(),status:'confirmed'}]});
 await expect.poll(()=>api.calls.length).toBe(1);
 await page.evaluate(()=>window.dispatchEvent(new Event('forkcast:cleared')));
 await page.evaluate(()=>ForkCastPersonalization.initializationPromise);
 await expect(page.locator('#feedback-form button[type=submit]')).toBeEnabled();await expect(page.locator('#clear-data')).toBeEnabled();
 release();await expect.poll(()=>api.readSettled).toBe(1);
 await expect(page.locator('#feedback-list')).not.toContainText('Tomato soup');
 await expect(page.locator('#personalization-status')).toHaveText('');
 await expect(page.locator('#feedback-form [name=notes]')).toHaveValue('');
 expect(await page.evaluate(()=>ForkCastApp.context.learned_preferences)).toEqual([]);
 expect(await page.evaluate(()=>ForkCastPersonalization.enabled)).toBe(false);
 await expect.poll(()=>api.allCalls.filter(x=>x.p==='/api/menu/import-jobs/active').length).toBe(1);
 expect(api.allCalls.filter(x=>x.method!=='GET')).toEqual([]);
});
test('browser-only preview keeps local review saves without personalization initialization or AI',async({page})=>{
 const api=await setup(page,{preview:true});await page.evaluate(()=>ForkCastPersonalization.initializationPromise);
 await expect(page.locator('#feedback-form button[type=submit]')).toBeEnabled();
 await page.getByLabel('Dish name',{exact:true}).fill('Browser-only soup');await page.getByLabel('Your rating').selectOption('4');
 await page.locator('#feedback-form button[type=submit]').click();await expect(page.locator('#feedback-list')).toContainText('Browser-only soup');
 expect(await page.evaluate(()=>ForkCastApp.mode)).toBe('local');
 expect(await page.evaluate(()=>ForkCastPersonalization.enabled)).toBe(false);
 expect(api.allCalls.map(({p,method})=>({p,method}))).toEqual([{p:'/api/health',method:'GET'}]);
});
module.exports={setup,review,pref};

test('meal history has one upload control and moves destructive clearing into history options',async({page})=>{
 await setup(page,{reviews:[review()]});await expect(page.getByLabel('Upload meal photo',{exact:true})).toHaveCount(1);
 await expect(page.locator('#meal-camera')).toHaveCount(0);
 await expect(page.locator('#history-options')).toHaveJSProperty('open',false);
 await expect(page.getByRole('button',{name:'Clear meal history',exact:true})).toBeHidden();
 await page.locator('#history-options > summary').click();await expect(page.getByRole('button',{name:'Clear meal history',exact:true})).toBeVisible();
 await expect(page.locator('#feedback-form .form-footer p')).not.toContainText('resized meal photo save');
 await expect(page.locator('#feedback-form .form-footer p')).toContainText('unencrypted HTTP');
});

test('meal history pages and filters full reviews without invoking AI',async({page})=>{
 const reviews=Array.from({length:12},(_,i)=>({...review(`meal-${i}`),dish:`Lunch ${i}`,restaurant_name:i%2?'Cafe B':'Cafe A',notes:`Full notes for lunch ${i}`}));
 const api=await setup(page,{reviews});await expect(page.locator('#feedback-list .feedback-entry')).toHaveCount(5);
 await page.getByRole('button',{name:'Next meals',exact:true}).click();await expect(page.locator('#feedback-list')).toContainText('Lunch 5');
 await page.getByLabel('Search meal history',{exact:true}).fill('Lunch 11');await expect(page.locator('#feedback-list .feedback-entry')).toHaveCount(1);
 await page.locator('#feedback-list summary').click();await expect(page.getByText('Full notes for lunch 11',{exact:true})).toBeVisible();
 await page.evaluate(()=>window.ForkCastPersonalization.renderReviews());await expect(page.getByText('Full notes for lunch 11',{exact:true})).toBeVisible();
 await page.getByLabel('Search meal history',{exact:true}).fill('');await page.getByLabel('Filter meals by restaurant',{exact:true}).selectOption(JSON.stringify('Cafe A'));
 await expect(page.locator('#history-count')).toContainText('6 meals');expect(api.calls.every(c=>c.method==='GET')).toBe(true);
});

test('meal history lists the most recent meals first',async({page})=>{
 await setup(page,{reviews:[{...review('older'),dish:'Older lunch',created_at:1},{...review('newer'),dish:'Recent lunch',created_at:2}]});
 await expect(page.locator('#feedback-list .feedback-entry strong').first()).toHaveText('Recent lunch');
});

test('learned taste links reveal an off-page review without changing its saved data',async({page})=>{
 const reviews=Array.from({length:12},(_,i)=>({...review(`meal-${i}`),dish:`Lunch ${i}`}));
 const api=await setup(page,{reviews,preferences:[{...pref(),status:'confirmed',evidence:[{review_id:'meal-11',quote:'smoky tomato flavor'}]}]});
 await page.evaluate(()=>location.hash='preferences');await page.locator('#confirmed-preferences a').click();
 await expect(page.locator('#review-meal-11')).toBeVisible();await expect(page.locator('#review-meal-11 details')).toHaveJSProperty('open',true);expect(api.calls.every(c=>c.method==='GET')).toBe(true);
});

for(const width of [320,390,768,1440])test(`meal history browsing and picker fit at ${width}px`,async({page})=>{
 await page.setViewportSize({width,height:1000});
 await setup(page,{reviews:Array.from({length:12},(_,i)=>({...review(`view-${i}`),dish:`Sample lunch ${i}`,restaurant_name:i%2?'Sample Cafe':'Sample Diner'}))});
 await page.getByLabel('Review source').selectOption('menu');await expect(page.getByLabel('Choose restaurant',{exact:true})).toBeVisible();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);await expect(page.locator('#feedback-list .feedback-entry')).toHaveCount(5);
 await page.screenshot({path:path.join(process.env.HOME,'.hermes/cache/scratch',`forkcast-meal-history-${width}.png`),fullPage:true});
});

test('restaurant-first picker separates current menu from previously reviewed dishes',async({page})=>{
 const old={...review('past-dish'),dish:'Old noodle bowl',restaurant_name:'Past Cafe'};
 const api=await setup(page,{reviews:[old]});await page.getByLabel('Review source').selectOption('menu');
 await page.getByLabel('Choose restaurant',{exact:true}).selectOption('current');
 await page.getByLabel('Find a dish',{exact:true}).fill('Dish 499');await expect(page.getByLabel('Saved menu dish').locator('option')).toHaveCount(2);
 await page.getByLabel('Saved menu dish').selectOption('dish-499');await expect(page.getByLabel('Dish name',{exact:true})).toHaveValue('Dish 499');
 await page.getByLabel('Choose restaurant',{exact:true}).selectOption('history:Past Cafe');
 await page.getByLabel('Saved menu dish').selectOption('history:past-dish');await expect(page.getByLabel('Dish name',{exact:true})).toHaveValue('Old noodle bowl');
 await page.getByLabel('Your rating').selectOption('4');await page.getByLabel('Your notes').fill('');await page.getByRole('button',{name:'Save meal feedback'}).click();
 await expect.poll(()=>api.calls.filter(c=>c.method==='POST'&&c.p==='/api/feedback').length).toBe(1);
 const saved=api.calls.find(c=>c.method==='POST'&&c.p==='/api/feedback').body;expect(saved.restaurant_name).toBe('Past Cafe');expect(saved.item_id).toBeUndefined();expect(saved.menu_revision).toBeUndefined();
});

for(const action of ['Delete review','Clear meal history'])test(`${action} clears a failed-learning retry for a removed review`,async({page})=>{
 const api=await setup(page);await expect(page.getByLabel('Review source')).toBeVisible();
 await page.route('**/api/personalization/analyze',async route=>{api.calls.push({p:'/api/personalization/analyze',method:'POST'});await route.fulfill({status:503,json:{detail:'unavailable'}});});
 await page.getByLabel('Dish name',{exact:true}).fill('Sample soup');await page.getByLabel('Your rating').selectOption('4');await page.getByLabel('Your notes').fill('Loved the smoky tomato flavor.');await page.getByRole('button',{name:'Save meal feedback'}).click();
 await expect(page.locator('#retry-preference-update')).toBeVisible();if(action==='Clear meal history')await page.locator('#history-options > summary').click();page.once('dialog',dialog=>dialog.accept());await page.getByRole('button',{name:action,exact:true}).click();
 await expect(page.locator('#retry-preference-update')).toBeHidden();expect(api.reviews).toHaveLength(0);expect(api.calls.filter(x=>x.p.endsWith('/analyze'))).toHaveLength(1);
});

test('learned tastes have no manual update button and empty extraction is not reported as an update',async({page})=>{
 const api=await setup(page);await expect(page.getByLabel('Review source')).toBeVisible();
 await page.evaluate(()=>location.hash='preferences');
 await expect(page.getByRole('button',{name:/Update preferences from my reviews|Suggest preferences from my reviews/i})).toHaveCount(0);
 await page.evaluate(()=>location.hash='feedback');await page.getByLabel('Dish name',{exact:true}).fill('Sample soup');await page.getByLabel('Your rating').selectOption('4');await page.getByLabel('Your notes').fill('It arrived at noon.');
 await page.getByRole('button',{name:'Save meal feedback'}).click();
 await expect(page.locator('#personalization-status')).toContainText('No new tastes were added');
 await expect(page.locator('#personalization-status')).not.toContainText('preferences updated');
 expect(api.reviews).toHaveLength(1);expect(api.calls.filter(x=>x.p.endsWith('/analyze'))).toHaveLength(1);
});

test('the save-to-learning chain holds one lock and Clear fences a late automatic result',async({page})=>{
 const api=await setup(page);await expect(page.getByLabel('Review source')).toBeVisible();let held;
 await page.route('**/api/personalization/analyze',route=>{api.calls.push({p:'/api/personalization/analyze',method:'POST',body:route.request().postDataJSON()});held=route;});
 await page.getByLabel('Dish name',{exact:true}).fill('Sample soup');await page.getByLabel('Your rating').selectOption('4');await page.getByLabel('Your notes').fill('I loved the smoky tomato flavor.');
 await page.locator('#feedback-form button[type=submit]').evaluate(button=>{button.click();button.click();});
 await expect.poll(()=>!!held).toBe(true);await expect(page.locator('#personalization-status')).toContainText('Review saved. Updating preferences');
 await expect(page.locator('#feedback-form button[type=submit]')).toBeDisabled();await expect(page.locator('#profile-form button[type=submit]')).toBeDisabled();
 expect(await page.locator('[data-personalization-control]:not(:disabled)').count()).toBe(0);
 expect(api.calls.filter(x=>x.p==='/api/feedback'&&x.method==='POST')).toHaveLength(1);
 const late={revision:api.revision+1,state:structuredClone(api.state),personalization:{...api.persona(),state_revision:api.revision+1,personalization_revision:api.pr+1,preferences:[{...pref(),status:'confirmed'}]}};
 await page.evaluate(()=>window.dispatchEvent(new Event('forkcast:cleared')));
 await held.fulfill({json:late}).catch(()=>{});await expect.poll(()=>page.evaluate(()=>ForkCastApp.busy)).toBe(false);
 await expect(page.locator('#personalization-status')).toHaveText('');await expect(page.locator('#learning-status')).toHaveText('');
 await expect(page.locator('#retry-preference-update')).toBeHidden();await expect(page.locator('#feedback-list')).not.toContainText('Sample soup');
 expect(await page.evaluate(()=>ForkCastApp.context.learned_preferences)).toEqual([]);
 expect(api.calls.filter(x=>x.p.endsWith('/analyze'))).toHaveLength(1);
});

test('editing review notes automatically updates that same review; rating-only notes do not call learning',async({page})=>{
 const api=await setup(page,{reviews:[review()]});await expect(page.getByRole('button',{name:'Edit review',exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Edit review',exact:true}).click();await page.getByLabel('Your notes').fill('I loved the smoky tomato flavor.');await page.getByRole('button',{name:'Save changes',exact:true}).click();
 await expect(page.locator('#personalization-status')).toContainText('Review saved and preferences updated');
 expect(api.reviews).toHaveLength(1);expect(api.calls.find(x=>x.p.endsWith('/analyze')).body.review_id).toBe('review-1');
 await page.getByLabel('Dish name',{exact:true}).fill('Just rated');await page.getByLabel('Your rating').selectOption('5');await page.getByRole('button',{name:'Save meal feedback'}).click();
 await expect(page.locator('#personalization-status')).toContainText('Add taste details');
 expect(api.reviews).toHaveLength(2);expect(api.calls.filter(x=>x.p.endsWith('/analyze'))).toHaveLength(1);
});

test('automatic learning is explained before Save and no separate update action is offered',async({page})=>{
 const api=await setup(page,{reviews:[review()]});await expect(page.getByLabel('Review source')).toBeVisible();
 await expect(page.locator('#feedback-form .form-footer p')).toContainText('automatically');
 await expect(page.locator('#feedback-form .form-footer p')).toContainText('unencrypted HTTP');
 await page.evaluate(()=>location.hash='preferences');
 await expect(page.getByRole('button',{name:/Update preferences from my reviews|Suggest preferences from my reviews/})).toHaveCount(0);
 expect(api.calls.filter(x=>x.p.endsWith('/analyze'))).toHaveLength(0);
 expect(api.calls.filter(x=>x.method==='PATCH')).toHaveLength(0);
});

test('a failed automatic preference update preserves the saved review and retries learning only',async({page})=>{
 const api=await setup(page,{reviews:[review()],preferences:[{...pref(),status:'confirmed'}]});
 await expect(page.getByLabel('Review source')).toBeVisible();
 const fail=async route=>{api.calls.push({p:'/api/personalization/analyze',method:'POST',body:route.request().postDataJSON()});await route.fulfill({status:504,json:{detail:'private provider details must not be displayed'}});};
 await page.route('**/api/personalization/analyze',fail);
 await page.getByLabel('Dish name',{exact:true}).fill('Sample soup');await page.getByLabel('Your rating').selectOption('4');await page.getByLabel('Your notes').fill('I loved the smoky tomato flavor.');
 await page.getByRole('button',{name:'Save meal feedback'}).click();
 await expect(page.locator('#personalization-status')).toContainText('Review saved, but preferences could not be updated');
 await expect(page.locator('#personalization-status')).toContainText('took too long');
 await expect(page.locator('#personalization-status')).not.toContainText('private provider');
 expect(api.reviews).toHaveLength(2);expect(api.reviews[0].dish).toBe('Sample soup');
 expect(await page.evaluate(()=>ForkCastApp.context.learned_preferences)).toEqual([{id:'pref-1',term:'smoky tomato',polarity:'like'}]);
 await expect(page.getByLabel('Your notes')).toHaveValue('');
 const retry=page.getByRole('button',{name:'Retry preference update',exact:true});await expect(retry).toBeEnabled();
 await page.unroute('**/api/personalization/analyze',fail);await retry.click();
 await expect(page.locator('#personalization-status')).toContainText('Preferences updated');
 await expect(retry).toBeHidden();expect(api.calls.filter(x=>x.p.endsWith('/analyze'))).toHaveLength(2);
 expect(api.calls.filter(x=>x.p==='/api/feedback'&&x.method==='POST')).toHaveLength(1);
});


test('saving a review automatically activates grounded tastes without a Suggest or Confirm click',async({page})=>{
 const api=await setup(page);await expect(page.getByLabel('Review source')).toBeVisible();
 await page.evaluate(()=>location.hash='profile');await page.getByLabel('Display name').fill('Unsaved diner');
 await page.evaluate(()=>location.hash='feedback');
 await page.getByLabel('Dish name',{exact:true}).fill('Sample tomato soup');
 await page.getByLabel('Your rating').selectOption('5');await page.getByLabel('Your notes').fill('I loved the smoky tomato flavor.');
 await page.getByRole('button',{name:'Save meal feedback'}).click();
 await expect.poll(()=>api.calls.filter(x=>x.p.endsWith('/analyze')).length).toBe(1);
 expect(api.calls.find(x=>x.p.endsWith('/analyze')).body).toEqual({state_revision:3,personalization_revision:1,apply:true,review_id:api.reviews[0].id});
 await expect(page.locator('#personalization-status')).toContainText('Review saved and preferences updated');
 expect(api.calls.filter(x=>x.p==='/api/feedback'&&x.method==='POST')).toHaveLength(1);
 expect(api.calls.filter(x=>x.method==='PATCH')).toHaveLength(0);
 expect(await page.evaluate(()=>ForkCastApp.context.learned_preferences)).toEqual([{id:'pref-1',term:'smoky tomato',polarity:'like'}]);
 await expect(page.locator('#profile-form [name=name]')).toHaveValue('Unsaved diner');
 await page.evaluate(()=>location.hash='preferences');await expect(page.locator('#confirmed-preferences')).toContainText('smoky tomato');
 await page.reload();await expect(page.locator('#confirmed-preferences')).toContainText('smoky tomato');
 expect(api.calls.filter(x=>x.p.endsWith('/analyze'))).toHaveLength(1);
});
