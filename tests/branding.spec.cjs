const { test, expect } = require('@playwright/test');

test('Home keeps the ForkCast wordmark in the header and the lemon tart in the hero', async ({ page }) => {
  await page.goto('/');
  const brand = page.getByRole('link', { name: 'ForkCast home', exact: true });
  await expect(brand).toBeVisible();
  await expect(brand).toContainText('ForkCast');
  const tart = page.getByRole('img', { name: 'Illustrated lemon tart with cream and leaves', exact: true });
  await expect(tart).toBeVisible();
  await expect(tart).toHaveAttribute('src', 'assets/lemon-tart.svg');
  const response = await page.request.get('/assets/lemon-tart.svg');
  expect(response.status()).toBe(200);
  expect(response.headers()['content-type']).toContain('image/svg+xml');
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 950 });
    await expect(brand).toBeVisible();
    await expect(tart).toBeVisible();
    expect(await tart.evaluate(image => image.complete && image.naturalWidth > 0)).toBe(true);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.locator('.hero-art').screenshot({ path: `test-results/lemon-tart-${width}.png` });
  }
});
