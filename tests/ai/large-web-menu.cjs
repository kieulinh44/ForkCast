// Explicit opt-in regression for a real large public menu; ordinary suites stay offline.
const { test, expect } = require('@playwright/test');
const url=process.env.FORKCAST_LARGE_MENU_URL;
const headers={'X-ForkCast-Request':'1'};
test('large public menu imports a paginated full catalog with honest coverage',async({page})=>{
  test.setTimeout(600000);
  test.skip(!url,'Set FORKCAST_LARGE_MENU_URL to run the real-site/model regression.');
  try {
    const initial=await (await page.request.get('/api/state')).json();
    const state={...initial.state,profile:{name:'Large menu sample',favorites:'String beans, garlic'},craving:'String beans with garlic'};
    expect((await page.request.put('/api/state',{headers,data:{state,revision:initial.revision}})).ok()).toBe(true);
    await page.goto('/#menu');
    await expect(page.locator('#import-menu')).toBeEnabled();
    await page.locator('#menu-url').fill(url);
    await page.locator('#import-menu').click();
    await expect(page.locator('#workflow-message')).toContainText('Menu read from link',{timeout:480000});
    const imported=await (await page.request.get('/api/menu')).json();
    expect(imported.menu.source).toBe('website');
    expect(imported.menu.reviewed).toBe(false);
    expect(imported.menu.items.length).toBeGreaterThan(40);
    expect(imported.menu.items.length).toBeLessThanOrEqual(500);
    expect(['complete','partial']).toContain(imported.menu.import_summary.status);
    expect(imported.menu.import_summary.completed_batches).toBeGreaterThan(1);
    expect(imported.menu.import_summary.total_batches).toBeGreaterThanOrEqual(imported.menu.import_summary.completed_batches);
    await expect(page.locator('.catalog-row')).toHaveCount(10);
    await expect(page.locator('#catalog-count')).toContainText(`${imported.menu.items.length} total`);
    if(imported.menu.import_summary.status==='partial') await expect(page.locator('#menu-source')).toContainText(/partial/i);
    if(process.env.FORKCAST_SCREENSHOT_DIR){
      const fs=require('node:fs'),path=require('node:path');fs.mkdirSync(process.env.FORKCAST_SCREENSHOT_DIR,{recursive:true});
      for(const [label,width,height] of [['desktop',1440,1000],['mobile',320,900]]){
        await page.setViewportSize({width,height});await page.locator('#menu-editor').scrollIntoViewIfNeeded();
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
        await page.screenshot({path:path.join(process.env.FORKCAST_SCREENSHOT_DIR,`large-menu-review-${label}.png`),fullPage:true});
      }
    }
    await expect(page.locator('#generate-recommendations')).toBeDisabled();
    await page.locator('#save-reviewed').click();
    await expect(page.locator('#review-status')).toContainText('Reviewed menu saved');
    await page.reload();
    if(imported.menu.import_summary.status==='partial')await expect(page.locator('#review-status')).toContainText(/partial/i);
    await page.goto('/#picks');
    await page.locator('#generate-recommendations').click();
    await expect(page.locator('#recommendation-results .recommendation-card')).not.toHaveCount(0,{timeout:100000});
    const ranked=await (await page.request.get('/api/menu')).json();
    const allowed=new Map(ranked.menu.items.map(x=>[x.id,x]));
    for(const x of ranked.recommendations.items){
      expect(allowed.has(x.item_id)).toBe(true);
      expect(x.name).toBe(allowed.get(x.item_id).name);
      expect(x.price).toBe(allowed.get(x.item_id).price);
    }
    expect(ranked.recommendations.catalog_counts.total).toBe(imported.menu.items.length);
    expect(ranked.recommendations.catalog_counts.shortlisted).toBeLessThanOrEqual(40);
    if(imported.menu.import_summary.status==='partial'){
      expect(ranked.menu.import_summary).toEqual(imported.menu.import_summary);
      expect(ranked.recommendations.warnings.join(' ')).toMatch(/partial/i);
      await expect(page.locator('#recommendation-results')).toContainText(/partial/i);
    }
    if(process.env.FORKCAST_SCREENSHOT_DIR){
      const fs=require('node:fs'),path=require('node:path');fs.mkdirSync(process.env.FORKCAST_SCREENSHOT_DIR,{recursive:true});
      await page.screenshot({path:path.join(process.env.FORKCAST_SCREENSHOT_DIR,'large-menu-results.png'),fullPage:true});
    }
    console.log(JSON.stringify({public_url:url,imported_entries:ranked.menu.items.length,coverage:ranked.menu.import_summary,ranking_counts:ranked.recommendations.catalog_counts,reviewed:true,recommendations:ranked.recommendations.items.length}));
  } finally {
    const s=await page.request.get('/api/state');if(s.ok())await page.request.delete('/api/state',{headers,data:{revision:(await s.json()).revision}});
  }
});
