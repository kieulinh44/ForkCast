const {test,expect}=require('@playwright/test');
const fs=require('node:fs/promises'),path=require('node:path');
const BASE='Confirm ingredients and cross-contact with restaurant staff before ordering; menu text does not establish allergy safety.';
const LIMIT='Common conflict checks are incomplete. Missing ingredients, free-text restrictions, and religious compliance remain unverified; confirm with staff.';
async function setup(page,{saved=false}={}){
 const items=[{id:'soup',name:'Lime soup',description:'Soup with lime and fresh herbs',price:12,price_note:'(mild/med/hot/Super-Hot)'},{id:'rice',name:'Herb rice',description:'Rice with herbs',price:null,price_note:''},{id:'beans',name:'Bean bowl',description:'Beans with lime',price:10,price_note:''}];
 const recs={items:items.map(i=>({item_id:i.id,name:i.name,description:i.description,price:i.price,currency:'USD',reason:`Menu evidence: “${i.description}”. Ranked for your saved favorites, saved craving.`,evidence:i.description,budget_status:i.price===null?'unknown':'within_budget',cautions:[BASE,...(i.price_note?[`Menu price note: ${i.price_note}`]:[]),...(i.id==='rice'?['Listed price is unknown; confirm with staff.','Confirm the broth ingredients with staff.']:[])]})),excluded:[{item_id:'steak',name:'Premium steak',reason:'Over saved budget'}],warnings:[LIMIT],message:''};
 const envelope={menu_revision:1,state_revision:1,context_changed:false,menu:{restaurant_name:'Synthetic lunch counter',reviewed:true,source:'manual',currency:'USD',warnings:[],items},recommendations:saved?recs:null};
 const api={posts:0,errors:[],envelope,recs,fail:false,hold:null};page.on('pageerror',e=>api.errors.push(e.message));
 await page.route('http://layout.forkcast.test/**',async route=>{
  const p=new URL(route.request().url()).pathname;
  if(!p.startsWith('/api/')){if(!['/','/index.html','/styles.css','/app.js','/state.js','/server-state.js','/auth.js','/menu-flow.js','/personalization.js'].includes(p)&&!/^\/assets\/[\w.-]+\.(svg|png|webp)$/.test(p))return route.fulfill({status:404});return route.fulfill({body:await fs.readFile(path.join(__dirname,'..',p==='/'?'index.html':p)),contentType:p.endsWith('.js')?'text/javascript':p.endsWith('.css')?'text/css':p.endsWith('.svg')?'image/svg+xml':'text/html'});}
  if(p==='/api/health')return route.fulfill({json:{ok:true,database:{ok:true,schema_version:5},features:{recommendations:true,preference_learning:false},services:{}}});
  if(p==='/api/state')return route.fulfill({json:{state:{profile:{favorites:'Lime',budget:'20',currency:'USD'},mood:'Light',craving:'Warm lunch',feedback:[],menuUrl:'',menuUrls:[]},revision:1}});
  if(p==='/api/menu')return route.fulfill({json:envelope});
  if(p==='/api/menu/import-jobs/active')return route.fulfill({json:{job:null}});
  if(p==='/api/recommendations'){api.posts++;if(api.hold)await api.hold;if(api.fail)return route.fulfill({status:502,json:{detail:'PRIVATE_BODY'}});envelope.recommendations=recs;envelope.menu_revision++;return route.fulfill({json:envelope});}
  return route.fulfill({status:404,json:{}});
 });
 await page.goto('http://layout.forkcast.test/#picks');await expect(page.locator('#generate-recommendations')).toBeEnabled();return api;
}

test('recommendations default to compact context and one general safety notice',async({page})=>{
 await setup(page,{saved:true});await expect(page.getByRole('heading',{name:'Your next order',exact:true})).toHaveCount(0);
 await expect(page.locator('#recommendation-preferences')).toHaveJSProperty('open',false);
 await page.locator('#recommendation-preferences > summary').click();await expect(page.locator('#recommendation-context dt').filter({hasText:/^Favorites$/})).toBeVisible();
 await expect(page.getByRole('heading',{name:'Good matches, not made-up dishes.'})).toHaveCount(0);
 await expect(page.locator('#recommendation-safety')).toBeVisible();
 for(const card of await page.locator('.recommendation-card').all())await expect(card).not.toContainText(BASE);
 await expect(page.locator('#recommendation-results')).not.toContainText(LIMIT);
});

test('cards show one description, readable match reasons, and one neutral menu note',async({page})=>{
 await setup(page,{saved:true});const card=page.locator('.recommendation-card').first();
 await expect(card.locator('.recommendation-description')).toHaveText('Soup with lime and fresh herbs');
 await expect(card.locator('.match-reasons li')).toHaveText(['Saved favorites','Saved craving']);
 await expect(card).not.toContainText('Menu evidence:');
 await expect(card.locator('.recommendation-menu-details')).toHaveJSProperty('open',false);
 await card.locator('.recommendation-menu-details > summary').click();
 await expect(card.getByText('Menu note: (mild/med/hot/Super-Hot)',{exact:true})).toHaveCount(1);
 await expect(card).not.toContainText('Listed price note:');await expect(card).not.toContainText('Menu price note:');
 const rice=page.locator('.recommendation-card').nth(1);await expect(rice.locator('.dish-price')).toHaveText('');await expect(rice).toContainText('Budget cannot be verified');await expect(rice).toContainText('Confirm the broth ingredients with staff.');
 await expect(page.getByText('Not suggested (1)',{exact:true})).toBeVisible();
 await page.getByText('Not suggested (1)',{exact:true}).click();await expect(page.getByText('Premium steak: Over saved budget',{exact:true})).toBeVisible();
});

for(const width of [320,390,768,1440])test(`explicit generation reveals compact results at ${width}px`,async({page})=>{
 await page.setViewportSize({width,height:900});const api=await setup(page);
 await page.locator('#generate-recommendations').click();await expect(page.locator('.recommendation-card')).toHaveCount(3);
 await expect(page.locator('#recommendation-results-title')).toBeFocused();
 await expect(page.locator('#recommendation-progress-label')).toHaveText('Recommendations ready');
 expect((await page.locator('#recommendation-loading').boundingBox()).height).toBeLessThan(120);
 const bounds=await page.locator('#recommendation-results-title').boundingBox();expect(bounds.y).toBeGreaterThanOrEqual(0);expect(bounds.y).toBeLessThan(300);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);expect(api.posts).toBe(1);expect(api.errors).toEqual([]);
 await page.screenshot({path:path.join(process.env.HOME,'.hermes/cache/scratch',`forkcast-picks-layout-${width}.png`),fullPage:true});
});

test('late ranking never pulls the user away from another view',async({page})=>{
 const api=await setup(page);let finish;api.hold=new Promise(resolve=>finish=resolve);
 await page.locator('#generate-recommendations').click();await expect.poll(()=>api.posts).toBe(1);
 await page.evaluate(()=>location.hash='profile');await expect(page.locator('#view-profile')).toBeVisible();finish();
 await expect(page.locator('#generate-recommendations')).toBeEnabled();await expect(page.locator('#view-profile')).toBeVisible();await expect(page.locator('#recommendation-results-title')).not.toBeFocused();
});
