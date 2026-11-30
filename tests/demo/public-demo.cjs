/* Explicit real HTTPS tunnel checks. Reads the private gate code only through Playwright config. */
const { test, expect } = require('@playwright/test');
const crypto = require('node:crypto');
const fs = require('node:fs/promises');
const path = require('node:path');
async function body(response, expected = 200) { expect(response.status(), 'Sanitized API status').toBe(expected); return response.json(); }
async function ready(page, route = '/') {
  await page.goto(route);
  await expect.poll(() => page.evaluate(() => window.ForkCastApp?.ready && !window.ForkCastApp.busy)).toBe(true);
  return page.evaluate(() => ({ 'X-ForkCast-Request': '1', ...window.ForkCastAuth.headers() }));
}

test('public HTTPS gate denies missing and incorrect credentials before exposing app or API', async ({ playwright, baseURL }) => {
  for (const credentials of [undefined, { username: 'demo', password: 'incorrect sample gate code' }]) {
    const client = await playwright.request.newContext({ baseURL, httpCredentials: credentials || { username: '', password: '' } });
    try {
      for (const target of ['/', '/auth.js', '/api/health', '/api/state', '/api/auth/session']) {
        const response = await client.get(target);
        expect(response.status()).toBe(401);
        expect((response.headers()['www-authenticate'] || '').startsWith('Basic ')).toBe(true);
        expect((response.headers()['cache-control'] || '').includes('no-store')).toBe(true);
        expect((await response.text()).includes('workspace_nonce')).toBe(false);
        expect(response.headers()['set-cookie'] === undefined).toBe(true);
      }
    } finally { await client.dispose(); }
  }
});

test('authorized browser loads the real HTTPS app but private files remain unavailable', async ({ page }) => {
  await ready(page);
  expect(new URL(page.url()).protocol).toBe('https:');
  const health = await body(await page.request.get('/api/health'));
  expect(health.features.accounts).toBe(true);
  expect(health.database.schema_version).toBe(5);
  await expect(page.getByRole('heading', { name: 'Not sure what to order?' })).toBeVisible();
  for (const target of ['/.env','/.git/config','/backend/auth.py','/data/forkcast.sqlite3','/access.json']) expect((await page.request.get(target)).status()).toBe(404);
});

test('HTTPS guest transfer and account UI preserve saved data through sign-out, reload and sign-in', async ({ page }) => {
  page.on('dialog', dialog => dialog.accept());
  await ready(page, '/#profile');
  await page.getByLabel('Display name').fill('Classroom HTTPS sample');
  let saved = page.waitForResponse(r => new URL(r.url()).pathname === '/api/state' && r.request().method() === 'PUT');
  await page.getByRole('button', { name: 'Save taste profile' }).click(); expect((await saved).status()).toBe(200);
  await page.locator('#account-toggle').click(); await page.locator('#account-register-mode').click();
  const email = `https-demo-${crypto.randomUUID()}@example.test`; const password = 'Synthetic classroom passphrase 2026!';
  await page.locator('#account-email').fill(email); await page.locator('#account-password').fill(password);
  await expect(page.locator('#account-transfer')).not.toBeChecked(); await page.locator('#account-transfer').check();
  const registered = page.waitForResponse(r => new URL(r.url()).pathname === '/api/auth/register');
  await page.locator('#account-submit').click(); const response = await registered; expect(response.status()).toBe(200);
  const cookie = (await response.allHeaders())['set-cookie'] || '';
  expect(cookie.toLowerCase().includes('secure')).toBe(true); expect(cookie.toLowerCase().includes('httponly')).toBe(true);
  await expect(page.locator('#account-toggle')).toContainText('Signed in');
  await expect(page.getByLabel('Display name')).toHaveValue('Classroom HTTPS sample');
  await expect.poll(() => page.evaluate(() => window.ForkCastApp?.ready && !window.ForkCastApp.busy)).toBe(true);
  await page.locator('#account-toggle').click(); await page.locator('#account-logout').click();
  await expect(page.locator('#account-toggle')).toContainText('Guest'); await expect(page.getByLabel('Display name')).toHaveValue('');
  await expect.poll(() => page.evaluate(() => window.ForkCastApp?.ready && !window.ForkCastApp.busy)).toBe(true);
  await page.locator('#account-toggle').click(); await page.locator('#account-email').fill(email); await page.locator('#account-password').fill(password);
  await page.locator('#account-submit').click(); await expect(page.locator('#account-toggle')).toContainText('Signed in');
  await expect(page.getByLabel('Display name')).toHaveValue('Classroom HTTPS sample');
  await page.reload(); await expect(page.getByLabel('Display name')).toHaveValue('Classroom HTTPS sample');
  if (process.env.FORKCAST_DEMO_SCREENSHOT_DIR) {
    await fs.mkdir(process.env.FORKCAST_DEMO_SCREENSHOT_DIR, { recursive: true });
    for (const [width, label] of [[1440, 'desktop'], [390, 'mobile'], [320, 'narrow']]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      await page.screenshot({ path: path.join(process.env.FORKCAST_DEMO_SCREENSHOT_DIR, `https-demo-${label}.png`), fullPage: true });
    }
  }
  const headers = await page.evaluate(() => ({ 'X-ForkCast-Request': '1', ...window.ForkCastAuth.headers() }));
  const state = await body(await page.request.get('/api/state', { headers }));
  await body(await page.request.delete('/api/state', { headers, data: { revision: state.revision } }));
  await body(await page.request.post('/api/auth/logout', { headers, data: {} }));
});

test('HTTPS demo preserves nonce and foreign-Origin protection behind the shared gate', async ({ page }) => {
  const headers = await ready(page);
  const conflict = await page.request.get('/api/state', { headers: { ...headers, 'X-ForkCast-Workspace': '0'.repeat(64) } });
  expect(conflict.status()).toBe(409);
  const csrf = await page.request.post('/api/auth/logout', { headers: { ...headers, Origin: 'https://example.invalid' }, data: {} });
  expect(csrf.status()).toBe(403);
  const state = await body(await page.request.get('/api/state', { headers })); expect(state.state.craving).toBe('');
});

test('explicit sample photo, ranking and confirmed feedback work through the HTTPS tunnel', async ({ page }) => {
  test.skip(process.env.FORKCAST_DEMO_AI !== '1', 'Opt-in actual class-model calls using only a synthetic fixture and sample notes.');
  test.setTimeout(480000);
  const headers = await ready(page);
  try {
    const truth = JSON.parse(await fs.readFile(path.join(__dirname, '../fixtures/sample-menu.expected.json'), 'utf8'));
    let state = await body(await page.request.get('/api/state', { headers }));
    state = await body(await page.request.put('/api/state', { headers, data: { revision: state.revision, state: { ...state.state, profile: truth.sample_profile, mood: 'Light', craving: truth.sample_craving } } }));
    let current = await body(await page.request.get('/api/menu', { headers }));
    const image = await fs.readFile(path.join(__dirname, '../fixtures/sample-menu.png'));
    current = await body(await page.request.post('/api/menu/extract', { headers, timeout: 120000, data: { state_revision: state.revision, menu_revision: current.menu_revision, image_data: 'data:image/png;base64,' + image.toString('base64') } }));
    expect(current.menu.items).toHaveLength(5);
    expect(current.menu.items.find(i => i.name === 'Garden Side Salad').price).toBeNull();
    const menu = { restaurant_name: current.menu.restaurant_name, currency: current.menu.currency, items: current.menu.items.map(({ id, name, description, price, price_note }) => ({ id, name, description, price, price_note })) };
    current = await body(await page.request.put('/api/menu', { headers, data: { state_revision: state.revision, menu_revision: current.menu_revision, menu } }));
    current = await body(await page.request.post('/api/recommendations', { headers, timeout: 120000, data: { state_revision: state.revision, menu_revision: current.menu_revision } }));
    expect(current.recommendations.items.length).toBeGreaterThan(0);
    let p = await body(await page.request.get('/api/personalization', { headers }));
    await body(await page.request.post('/api/feedback', { headers, data: { state_revision: p.state_revision, personalization_revision: p.personalization_revision, dish: 'Sample lentils', restaurant_name: 'Synthetic classroom diner', rating: 5, notes: 'I loved lemon and garlic. I disliked sweet sauce.' } }));
    p = await body(await page.request.get('/api/personalization', { headers }));
    await body(await page.request.post('/api/personalization/analyze', { headers, timeout: 120000, data: { state_revision: p.state_revision, personalization_revision: p.personalization_revision } }));
    p = await body(await page.request.get('/api/personalization', { headers }));
    const preference = p.preferences.find(item => item.status === 'suggested' && item.polarity === 'like'); expect(Boolean(preference)).toBe(true);
    await body(await page.request.patch('/api/personalization/preferences/' + preference.id, { headers, data: { state_revision: p.state_revision, personalization_revision: p.personalization_revision, term: preference.term, polarity: preference.polarity, status: 'confirmed' } }));
    state = await body(await page.request.get('/api/state', { headers })); current = await body(await page.request.get('/api/menu', { headers }));
    current = await body(await page.request.put('/api/menu', { headers, data: { state_revision: state.revision, menu_revision: current.menu_revision, manual_replacement: true, menu: { restaurant_name: 'Different synthetic demo diner', currency: 'USD', items: [{ name: preference.term + ' bean bowl', description: 'Beans with ' + preference.term, price: 12 }] } } }));
    current = await body(await page.request.post('/api/recommendations', { headers, timeout: 120000, data: { state_revision: state.revision, menu_revision: current.menu_revision } }));
    expect(current.recommendations.items).toHaveLength(1);
    console.log(JSON.stringify({ synthetic_only: true, photo_items: 5, confirmed_term: preference.term, current_menu_recommendations: current.recommendations.items.length }));
  } finally {
    const state = await body(await page.request.get('/api/state', { headers }));
    await body(await page.request.delete('/api/state', { headers, data: { revision: state.revision } }));
  }
});
