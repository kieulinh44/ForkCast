const {test,expect}=require('@playwright/test');

test('taste profile removes technical footer copy but retains an accessible allergy warning',async({page})=>{
 await page.goto('/#profile');
 await expect(page.locator('#profile-form .form-footer p')).toHaveCount(0);
 await expect(page.locator('#profile-form [name=allergies]')).toHaveAttribute('aria-describedby','profile-allergy-note');
 await expect(page.locator('#profile-allergy-note')).toHaveText('For allergies, confirm ingredients and cross-contact with restaurant staff. ForkCast cannot verify food safety.');
 await expect(page.getByRole('button',{name:'Save taste profile'})).toBeEnabled();
 await expect(page.locator('#profile-form input, #profile-form textarea, #profile-form select')).toHaveCount(8);
 await page.getByRole('button',{name:'See learned preferences'}).click();await expect(page.locator('#view-preferences')).toBeVisible();
});

for(const width of [320,390,768,1440])test(`taste profile matches craving action layout at ${width}px`,async({page})=>{
 await page.setViewportSize({width,height:1000});await page.goto('/#profile');
 const button=page.getByRole('button',{name:'Save taste profile'});await expect(button).toBeEnabled();
 const box=await button.boundingBox(),footer=await page.locator('#profile-form .form-footer').boundingBox();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 expect(box.height).toBeGreaterThanOrEqual(44);expect(Math.abs(box.x+box.width-footer.x-footer.width)).toBeLessThan(2);
 if(width<=640)expect(Math.abs(box.width-footer.width)).toBeLessThan(2);
 await page.screenshot({path:require('node:path').join(process.env.HOME,'.hermes/cache/scratch',`forkcast-profile-${width}.png`),fullPage:true});
});
