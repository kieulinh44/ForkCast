const {test,expect}=require('@playwright/test');

test('cravings uses helpful input guidance instead of storage and navigation narration',async({page})=>{
 await page.goto('/#mood');
 await expect(page.locator('#view-mood .lede')).toHaveText('Choose a mood, describe a craving, or use both.');
 await expect(page.locator('#mood-form .form-footer p')).toHaveCount(0);
 await expect(page.locator('#mood-form input[type=radio]')).toHaveCount(5);
 await expect(page.getByRole('button',{name:'Save craving & continue'})).toBeEnabled();
 await page.getByRole('button',{name:'Save craving & continue'}).click();
 await expect(page.locator('#toast')).toContainText('Choose a mood or describe a craving');
 await expect(page.locator('#view-mood')).toBeVisible();
});

for(const kind of ['mood','text','both'])test(`cravings still saves ${kind} input and restores it after reload`,async({page})=>{
 const ai=[];page.on('request',r=>{if(r.method()==='POST'&&/\/api\/(recommendations|menu\/extract|personalization\/analyze)$/.test(new URL(r.url()).pathname))ai.push(r.url());});
 await page.goto('/#mood');await expect(page.getByRole('button',{name:'Save craving & continue'})).toBeEnabled();
 if(kind!=='text')await page.getByLabel('Comforting',{exact:true}).check();
 if(kind!=='mood')await page.getByLabel("Or tell us what you're craving").fill('Warm tomato soup');
 await page.getByRole('button',{name:'Save craving & continue'}).click();await expect(page.locator('#view-menu')).toBeVisible();
 await page.goto('/#mood');await page.reload();
 expect(await page.getByLabel('Comforting',{exact:true}).isChecked()).toBe(kind!=='text');
 await expect(page.getByLabel("Or tell us what you're craving")).toHaveValue(kind==='mood'?'':'Warm tomato soup');
 expect(ai).toEqual([]);
});

test('server-mode cravings preserves failed input and advances only after a successful save',async({page})=>{
 const api={state:{profile:{},mood:'',craving:'',feedback:[],menuUrl:'',menuUrls:[]},revision:0,fail:true,attempts:0};
 await page.route('**/api/health',r=>r.fulfill({json:{ok:true,database:{ok:true,schema_version:1},services:{},features:{menu_extraction:false,recommendations:false,preference_learning:false}}}));
 await page.route('**/api/state',async r=>{if(r.request().method()==='PUT'){api.attempts++;if(api.fail)return r.fulfill({status:503,json:{}});const body=r.request().postDataJSON();expect(body.revision).toBe(api.revision);api.state=body.state;api.revision++;}return r.fulfill({json:{state:api.state,revision:api.revision}});});
 await page.goto('/#mood');const save=page.getByRole('button',{name:'Save craving & continue'});await expect(save).toBeEnabled();
 await expect(page.locator('#mood-form .form-footer p')).toHaveCount(0);
 await page.getByLabel('Hearty',{exact:true}).check();await page.getByLabel("Or tell us what you're craving").fill('Warm bean stew');
 await save.click();await expect.poll(()=>api.attempts).toBe(1);await expect(save).toBeEnabled();
 await expect(page.locator('#view-mood')).toBeVisible();await expect(page.getByLabel('Hearty',{exact:true})).toBeChecked();await expect(page.getByLabel("Or tell us what you're craving")).toHaveValue('Warm bean stew');expect(api.state.craving).toBe('');
 api.fail=false;await save.click();await expect(page.locator('#view-menu')).toBeVisible();expect(api.state.mood).toBe('Hearty');expect(api.state.craving).toBe('Warm bean stew');expect(api.attempts).toBe(2);
});

for(const width of [320,390,768,1440])test(`cravings controls fit and retain selection at ${width}px`,async({page})=>{
 await page.setViewportSize({width,height:960});await page.goto('/#mood');
 await page.getByLabel('Light',{exact:true}).check();await expect(page.getByLabel('Light',{exact:true})).toBeChecked();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 const button=page.getByRole('button',{name:'Save craving & continue'});const box=await button.boundingBox();const footer=await page.locator('#mood-form .form-footer').boundingBox();expect(box.height).toBeGreaterThanOrEqual(44);expect(box.x).toBeGreaterThanOrEqual(0);expect(box.x+box.width).toBeLessThanOrEqual(width);
 expect(Math.abs(box.x+box.width-footer.x-footer.width)).toBeLessThan(2);
 if(width<=640)expect(Math.abs(box.width-footer.width)).toBeLessThan(2);
 await page.screenshot({path:require('node:path').join(process.env.HOME,'.hermes/cache/scratch',`forkcast-cravings-${width}.png`),fullPage:true});
});
