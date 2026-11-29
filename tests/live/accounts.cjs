const { test, expect } = require('@playwright/test');
const crypto = require('node:crypto');
const password = 'ForkCast synthetic sample passphrase 2026!';
test.skip(process.env.FORKCAST_ACCOUNT_TESTS !== '1', 'Account creation tests require an explicitly isolated sample database.');
const email = () => `sample-${crypto.randomUUID()}@example.test`;
async function json(response, status = 200) { expect(response.status(), await response.text()).toBe(status); return response.json(); }
async function boot(client) {
  const session = await json(await client.get('/api/auth/session'));
  expect(session.workspace_nonce).toEqual(expect.any(String));
  return { session, headers: { 'X-ForkCast-Request': '1', 'X-ForkCast-Workspace': session.workspace_nonce } };
}
async function versions(client, headers) {
  const state = await json(await client.get('/api/state', { headers }));
  const menu = await json(await client.get('/api/menu', { headers }));
  const persona = await json(await client.get('/api/personalization', { headers }));
  return { state, menu, persona };
}

test('account bootstrap advertises the real feature without exposing a credential', async ({ request }) => {
  const health = await json(await request.get('/api/health'));
  expect(health.features.accounts).toBe(true);
  const { session } = await boot(request);
  expect(session.account).toBeNull();
  for (const key of ['password','password_hash','session_token','workspace_token']) expect(session[key]).toBeUndefined();
});

test('account signs in across independent sessions; logout rejects stale identity and preserves saved account work', async ({ playwright, baseURL }) => {
  const first = await playwright.request.newContext({ baseURL });
  const second = await playwright.request.newContext({ baseURL });
  try {
    let { headers } = await boot(first); const who = email();
    const initial = await json(await first.get('/api/state', { headers }));
    await first.put('/api/state', { headers, data: { revision: initial.revision, state: { ...initial.state, craving: 'Keep anonymous work separate' } } }).then(r => json(r));
    const registered = await json(await first.post('/api/auth/register', { headers, data: { email: who, password, transfer_guest: false, state_revision: initial.revision + 1 } }));
    expect(registered.account.email).toBe(who);
    expect(registered.account.email_verified).toBe(false);
    headers = { ...headers, 'X-ForkCast-Workspace': registered.workspace_nonce };
    const state = await json(await first.get('/api/state', { headers }));
    expect(state.state.craving).toBe('');
    await first.put('/api/state', { headers, data: { revision: state.revision, state: { ...state.state, craving: 'Account-only lime bowl' } } }).then(r => json(r));
    let other = await boot(second);
    expect((await json(await second.get('/api/state', { headers: other.headers }))).state.craving).toBe('');
    const login = await json(await second.post('/api/auth/login', { headers: other.headers, data: { email: who, password } }));
    other.headers['X-ForkCast-Workspace'] = login.workspace_nonce;
    expect((await json(await second.get('/api/state', { headers: other.headers }))).state.craving).toBe('Account-only lime bowl');
    const stale = { ...headers };
    const logout = await json(await first.post('/api/auth/logout', { headers, data: {} }));
    expect(logout.account).toBeNull();
    const staleWrite = await first.put('/api/state', { headers: stale, data: { revision: 1, state: { ...state.state, craving: 'Must not publish' } } });
    expect([401,403,409]).toContain(staleWrite.status());
    expect((await json(await second.get('/api/state', { headers: other.headers }))).state.craving).toBe('Account-only lime bowl');
    await second.delete('/api/state', { headers: other.headers, data: { revision: 1 } }).then(r => json(r));
    await second.post('/api/auth/logout', { headers: other.headers, data: {} }).then(r => json(r));
  } finally { await first.dispose(); await second.dispose(); }
});

test('real account form registration, logout and sign-in reload into the right saved workspace', async ({ page }) => {
  const who = email();
  page.on('dialog', dialog => dialog.accept());
  await page.goto('/#profile');
  await expect.poll(() => page.evaluate(() => window.ForkCastApp?.ready && !window.ForkCastApp.busy)).toBe(true);
  await page.locator('#account-toggle').click();
  await page.locator('#account-register-mode').click();
  await page.locator('#account-email').fill(who);
  await page.locator('#account-password').fill(password);
  await expect(page.locator('#account-transfer')).not.toBeChecked();
  await page.locator('#account-submit').click();
  await expect(page.locator('#account-toggle')).toContainText('Signed in');
  await expect.poll(() => page.evaluate(() => window.ForkCastApp?.ready && !window.ForkCastApp.busy)).toBe(true);
  await page.getByLabel('Display name').fill('Sample returning account');
  const saved = page.waitForResponse(response => new URL(response.url()).pathname === '/api/state' && response.request().method() === 'PUT');
  await page.getByRole('button', { name: 'Save taste profile' }).click();
  expect((await saved).status()).toBe(200);
  await page.locator('#account-toggle').click();
  await page.locator('#account-logout').click();
  await expect(page.locator('#account-toggle')).toContainText('Guest');
  await expect(page.getByLabel('Display name')).toHaveValue('');
  await expect.poll(() => page.evaluate(() => window.ForkCastApp?.ready && !window.ForkCastApp.busy)).toBe(true);
  await page.locator('#account-toggle').click();
  await page.locator('#account-email').fill(who);
  await page.locator('#account-password').fill(password);
  await page.locator('#account-submit').click();
  await expect(page.locator('#account-toggle')).toContainText('Signed in');
  await expect(page.getByLabel('Display name')).toHaveValue('Sample returning account');
  if (process.env.FORKCAST_ACCOUNT_SCREENSHOT_DIR) {
    const fs = require('node:fs/promises'); const path = require('node:path');
    const directory = process.env.FORKCAST_ACCOUNT_SCREENSHOT_DIR; await fs.mkdir(directory, { recursive: true });
    await page.locator('#account-toggle').click();
    for (const [width, label] of [[1440, 'desktop'], [320, 'mobile']]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      await page.screenshot({ path: path.join(directory, `account-${label}.png`), fullPage: true });
    }
  }
  const headers = await page.evaluate(() => ({ 'X-ForkCast-Request': '1', ...window.ForkCastAuth.headers() }));
  const state = await json(await page.request.get('/api/state', { headers }));
  await page.request.delete('/api/state', { headers, data: { revision: state.revision } }).then(r => json(r));
  await page.request.post('/api/auth/logout', { headers, data: {} }).then(r => json(r));
});

test('new-account transfer preserves canonical source history and menu but invalidates the obsolete guest bearer', async ({ playwright, baseURL }) => {
  const client = await playwright.request.newContext({ baseURL });
  let obsolete;
  try {
    let { headers } = await boot(client);
    const oldCookies = (await client.storageState()).cookies.filter(c => c.name === 'forkcast_guest');
    let v = await versions(client, headers);
    const savedMenu = await json(await client.put('/api/menu', { headers, data: { state_revision: v.state.revision, menu_revision: v.menu.menu_revision, menu: { restaurant_name: 'Sample transfer diner', currency: 'USD', items: [{ name: 'Lime bean bowl', description: 'Beans and lime', price: 12 }] } } }));
    let persona = await json(await client.get('/api/personalization', { headers }));
    await client.post('/api/feedback', { headers, data: { state_revision: persona.state_revision, personalization_revision: persona.personalization_revision, dish: 'Lime bean bowl', restaurant_name: 'Sample transfer diner', item_id: savedMenu.menu.items[0].id, menu_revision: savedMenu.menu_revision, rating: 5, notes: 'I loved lime and garlic.' } }).then(r => json(r));
    v = await versions(client, headers); const original = v.persona.reviews[0];
    const registered = await json(await client.post('/api/auth/register', { headers, data: { email: email(), password, transfer_guest: true, state_revision: v.state.revision } }));
    headers['X-ForkCast-Workspace'] = registered.workspace_nonce;
    const after = await versions(client, headers);
    expect(after.menu.menu.restaurant_name).toBe('Sample transfer diner');
    expect(after.persona.reviews).toContainEqual(original);
    expect(after.menu.menu.items[0].id).toBe(savedMenu.menu.items[0].id);
    obsolete = await playwright.request.newContext({ baseURL, storageState: { cookies: oldCookies, origins: [] } });
    const forbidden = await obsolete.get('/api/personalization');
    if (forbidden.status() === 200) expect((await forbidden.json()).reviews).toEqual([]);
    else expect([401,403,409]).toContain(forbidden.status());
    await client.delete('/api/state', { headers, data: { revision: after.state.revision } }).then(r => json(r));
    await client.post('/api/auth/logout', { headers, data: {} }).then(r => json(r));
  } finally { if (obsolete) await obsolete.dispose(); await client.dispose(); }
});
