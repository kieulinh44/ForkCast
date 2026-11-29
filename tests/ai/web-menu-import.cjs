// Explicit opt-in: real public practice menu + actual configured text service.
const { test, expect } = require('@playwright/test');
const headers = { 'X-ForkCast-Request': '1' };
const url = 'https://himeshkohad.github.io/Cafe-Menu/';
// Observed from the author's public practice page; these are not restaurant offers.
const expected = { 'Classic Cappuccino':150, 'Caramel Macchiato':275, 'Filter Coffee':150, 'Hazelnut':300, 'Mocha':350, 'Cookies':50, 'Donut':120, 'Cheesecake':300, 'Garlic Bread':80 };

test('real public HTML menu imports, requires review, ranks only its dishes and preserves provenance', async ({ page }) => {
  try {
    const initial = await (await page.request.get('/api/state')).json();
    const state = { ...initial.state, profile:{ name:'Website sample', favorites:'Garlic bread', budget:'20', currency:'USD' }, craving:'Something savory and garlicky' };
    expect((await page.request.put('/api/state',{headers,data:{revision:initial.revision,state}})).ok()).toBe(true);
    await page.goto('/#menu');
    await expect(page.locator('#import-menu')).toBeEnabled();
    for (const bookmark of ['https://example.com/unselected-menu', url]) {
      await page.locator('#menu-url').fill(bookmark);
      await page.getByRole('button',{name:'Save menu link',exact:true}).click();
      await expect(page.getByRole('listitem',{name:`Saved menu: ${bookmark}`,exact:true})).toBeVisible();
    }
    await expect(page.locator('#menu-url')).toHaveValue('');
    await page.getByRole('listitem',{name:`Saved menu: ${url}`,exact:true}).getByRole('button',{name:'Read saved menu',exact:true}).click();
    await expect(page.locator('#workflow-message')).toContainText('Menu read from link', { timeout:125000 });
    const imported = await (await page.request.get('/api/menu')).json();
    expect(imported.menu.source).toBe('website');
    expect(imported.menu.source_url).toBe(url);
    expect(imported.menu.source_type).toBe('html');
    expect(imported.menu.reviewed).toBe(false);
    expect(imported.menu.currency).toBeNull();
    expect(Object.fromEntries(imported.menu.items.map(x=>[x.name,x.price]))).toEqual(expected);
    await expect(page.locator('#menu-source a')).toHaveAttribute('href',url);
    await expect(page.locator('#generate-recommendations')).toBeDisabled();
    await page.locator('#save-reviewed').click();
    await expect(page.locator('#review-status')).toContainText('Reviewed menu saved');
    await page.reload();
    await expect(page.locator('#menu-source a')).toHaveAttribute('href',url);
    await page.goto('/#picks');
    await page.locator('#generate-recommendations').click();
    await expect(page.locator('#recommendation-results .recommendation-card')).not.toHaveCount(0,{timeout:100000});
    const ranked = await (await page.request.get('/api/menu')).json();
    expect(ranked.menu.source_url).toBe(url);
    expect(ranked.recommendations.items.length).toBeGreaterThan(0);
    for(const item of ranked.recommendations.items) {
      expect(Object.hasOwn(expected,item.name)).toBe(true);
      expect(item.price).toBe(expected[item.name]);
      expect(item.currency).toBeNull();
      expect(item.budget_status).toBe('unknown');
    }
    await expect(page.locator('#recommendation-source a')).toHaveAttribute('href',url);
    if (process.env.FORKCAST_SCREENSHOT_DIR) {
      const fs=require('node:fs'); const path=require('node:path');
      const dir=process.env.FORKCAST_SCREENSHOT_DIR; fs.mkdirSync(dir,{recursive:true});
      for (const [label,width,height] of [['desktop',1440,1000],['mobile',390,844]]) {
        await page.setViewportSize({width,height});
        await page.goto('/#menu'); await page.locator('#menu-editor').scrollIntoViewIfNeeded();
        await page.screenshot({path:path.join(dir,`step3-menu-${label}.png`)});
        await page.goto('/#picks'); await page.locator('#menu-recommendations').scrollIntoViewIfNeeded();
        await page.screenshot({path:path.join(dir,`step3-picks-${label}.png`)});
      }
    }
  } finally {
    const current = await page.request.get('/api/state');
    if(current.ok()) await page.request.delete('/api/state',{headers,data:{revision:(await current.json()).revision}});
  }
});
