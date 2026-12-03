const {test,expect}=require('@playwright/test');

test('home focuses on the dining journey without preview or development copy',async({page})=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.goto('/');const home=page.locator('#view-overview');
 await expect(home.getByRole('heading',{name:'Not sure what to order?'})).toBeVisible();
 await expect(home.locator('.preview-note')).toHaveCount(0);
 await expect(home.locator('.hero-note')).toHaveCount(0);
 await expect(home).not.toContainText(/WHAT WORKS IN THIS PREVIEW|AI comes next|AI service availability is not guaranteed|Analyze a sample menu photo/);
 await expect(home.locator('.journey-row')).toHaveCount(3);
 await home.getByRole('button',{name:'What are you craving?'}).click();await expect(page.locator('#view-mood')).toBeVisible();
 await page.getByRole('button',{name:'Home',exact:true}).click();
 await home.getByRole('button',{name:'I already have a menu'}).click();await expect(page.locator('#view-menu')).toBeVisible();
 await page.getByRole('button',{name:'Home',exact:true}).click();
 await home.getByRole('button',{name:'Edit your taste profile'}).click();await expect(page.locator('#view-profile')).toBeVisible();
 expect(errors).toEqual([]);
});

for(const width of [320,390,768,1440])test(`home preserves its layout and journey navigation at ${width}px`,async({page})=>{
 await page.setViewportSize({width,height:960});await page.goto('/');const home=page.locator('#view-overview');
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 for(const target of ['mood','menu','picks']){
  const action=home.locator(`.journey-row[data-view="${target}"]`);await expect(action).toBeVisible();
  const box=await action.boundingBox();expect(box.width).toBeGreaterThan(44);expect(box.height).toBeGreaterThanOrEqual(44);
  await action.click();await expect(page.locator(`#view-${target}`)).toBeVisible();
  await page.goto('/#overview');await expect(home).toBeVisible();
 }
 await page.screenshot({path:require('node:path').join(process.env.HOME,'.hermes/cache/scratch',`forkcast-home-refactor-${width}.png`),fullPage:true});
});
