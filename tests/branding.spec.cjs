const { test, expect } = require('@playwright/test');

test('Home keeps the fork wordmark and uses a clean illustration-free hero', async ({ page }) => {
  await page.goto('/');
  const brand = page.getByRole('link', { name: 'ForkCast home', exact: true });
  await expect(brand).toBeVisible();
  await expect(brand).toContainText('ForkCast');
  await expect(brand.locator('.brand-fork')).toBeVisible();
  await expect(page.locator('.hero-art')).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Not sure what to order?' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'What are you craving?' })).toBeVisible();
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 950 });
    await expect(brand).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.locator('.hero').screenshot({ path: `test-results/clean-hero-${width}.png` });
  }
});
