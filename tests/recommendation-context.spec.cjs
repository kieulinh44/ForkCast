const { test, expect } = require('@playwright/test');
const fs = require('node:fs/promises');
const path = require('node:path');

// Synthetic origin only: local allowlisted assets, fulfilled APIs, no backend/models.
async function setup(page, options = {}) {
  const state = { profile: { budget: '15', currency: 'USD', favorites: 'Thai food, potatoes', dislikes: 'Bean sprouts', dietary: '', allergies: 'Dairy', spice: 'Hot', ...options.profile }, mood: 'Comforting', craving: '', feedback: [], menuUrl: '', menuUrls: [], ...options.state };
  const menu = { restaurant_name: "JAY'S PASTAS", source: 'photo', reviewed: true, currency: 'USD', warnings: [], items: [{ id: 'soup', name: 'Tomato soup', description: 'Warm tomato soup', price: 12, price_note: '' }], ...options.menu };
  const api = { calls: [], errors: [], envelope: { menu, menu_revision: 1, state_revision: 1, recommendations: options.recommendations || null, context_changed: false } };
  page.on('pageerror', error => api.errors.push(error.message));
  const assets = new Set(['/', '/index.html', '/styles.css', '/app.js', '/state.js', '/server-state.js', '/auth.js', '/menu-flow.js', '/personalization.js']);
  await page.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (url.origin !== 'http://context.forkcast.test') throw new Error(`Unexpected external request: ${url}`);
    const p = url.pathname;
    if (!p.startsWith('/api/')) {
      if (!assets.has(p) && !/^\/assets\/[a-zA-Z0-9._-]+\.(svg|png|webp)$/.test(p)) return route.fulfill({ status: 404, body: '' });
      return route.fulfill({ body: await fs.readFile(path.join(__dirname, '..', p === '/' ? 'index.html' : p)), contentType: p.endsWith('.js') ? 'text/javascript' : p.endsWith('.css') ? 'text/css' : p.endsWith('.svg') ? 'image/svg+xml' : 'text/html' });
    }
    api.calls.push({ path: p, method: route.request().method() });
    if (p === '/api/health') return route.fulfill({ json: { ok: true, database: { ok: true, schema_version: 5 }, services: {}, features: { recommendations: true, preference_learning: !!options.persona } } });
    if (p === '/api/personalization') return route.fulfill({ json: options.persona });
    if (p === '/api/state') return route.fulfill({ json: { state, revision: 1 } });
    if (p === '/api/menu') return route.fulfill({ json: api.envelope });
    if (p === '/api/recommendations') return route.fulfill({ status: options.rankingStatus || 504, json: { detail: '<img src=x onerror=alert(1)> SECRET_PROVIDER_BODY https://private.example/token=secret' } });
    if (p === '/api/menu/import-jobs/active') return route.fulfill({ json: { job: null } });
    return route.fulfill({ status: 404, json: {} });
  });
  await page.goto('http://context.forkcast.test/#picks');
  if (menu.reviewed) await expect(page.locator('#generate-recommendations')).toBeEnabled();
  else { await expect(page.locator('#recommendation-context')).toContainText('Review required'); await expect(page.locator('#generate-recommendations')).toBeDisabled(); }
  // Context-specific checks inspect the optional expanded preference summary.
  await page.locator('#recommendation-preferences > summary').click();
  return api;
}
for (const width of [320, 390, 768, 1440]) {
  test(`context wraps long saved text with legible label spacing at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 1100 });
    await setup(page, { profile: { favorites: 'ExtraLongFavorite'.repeat(50) }, menu: { restaurant_name: 'LongRestaurantName'.repeat(40) } });
    const geometry = await page.locator('#recommendation-context').evaluate(context => {
      const fields = [...context.querySelectorAll('dl > div')];
      return { overflow: document.documentElement.scrollWidth > innerWidth, contextOverflow: context.scrollWidth > context.clientWidth, fields: fields.map(field => { const dt = field.querySelector('dt'), dd = field.querySelector('dd'); return { indent: dd.getBoundingClientRect().left - dt.getBoundingClientRect().left, gap: parseFloat(getComputedStyle(field).paddingBottom), size: parseFloat(getComputedStyle(dd).fontSize) }; }) };
    });
    expect(geometry.overflow).toBe(false);
    expect(geometry.contextOverflow).toBe(false);
    for (const field of geometry.fields) { expect(field.indent).toBe(0); expect(field.gap).toBeGreaterThanOrEqual(12); expect(field.size).toBeGreaterThanOrEqual(16); }
  });
}

test('confirmed learned context stays separate from explicit restrictions and excludes pending tastes', async ({ page }) => {
  const review = { id: 'r1', dish: 'Soup', rating: 4, notes: 'Smoky, not sweet, with herbs', restaurant_name: 'Synthetic Diner', origin: 'manual', created_at: 1, updated_at: 1 };
  const preferences = [['p1', 'smoky', 'like', 'confirmed'], ['p2', 'sweet', 'avoid', 'confirmed'], ['p3', 'herbs', 'like', 'suggested']].map(([id, term, polarity, status]) => ({ id, term, polarity, status, origin: 'ai', evidence: [{ review_id: 'r1', quote: review.notes }] }));
  const api = await setup(page, { persona: { state_revision: 1, personalization_revision: 1, reviews: [review], preferences } });
  await expect(value(page, 'Confirmed learned tastes')).toContainText('Like: smoky');
  await expect(value(page, 'Confirmed learned tastes')).toContainText('Avoid: sweet');
  await expect(value(page, 'Confirmed learned tastes')).not.toContainText('herbs');
  await expect(value(page, 'Allergies')).toHaveText('Dairy');
  await expect(value(page, 'Dietary needs')).toHaveText('Not provided');
  expect(api.errors).toEqual([]);
});

test('hostile saved text is literal and never becomes context markup', async ({ page }) => {
  const hostile = '<img src=x onerror="window.contextInjected=true">';
  await setup(page, { profile: { favorites: hostile, dislikes: hostile, dietary: hostile, allergies: hostile, spice: hostile }, state: { craving: hostile }, menu: { restaurant_name: hostile } });
  await expect(page.locator('#recommendation-context h3')).toHaveText(hostile);
  for (const label of ['Saved craving', 'Favorites', 'Dislikes', 'Dietary needs', 'Allergies', 'Spice preference']) await expect(value(page, label)).toHaveText(hostile);
  await expect(page.locator('#recommendation-context img, #recommendation-context script')).toHaveCount(0);
  expect(await page.evaluate(() => window.contextInjected)).toBeUndefined();
});

test('legacy empty fields remain explicit and missing currency retains USD fallback', async ({ page }) => {
  await setup(page, { state: { profile: { budget: '15' }, craving: 'Warm soup', mood: 'Comforting' }, menu: { source: 'manual' } });
  await expect(value(page, 'Saved craving')).toHaveText('Warm soup');
  await expect(value(page, 'Budget')).toContainText('$15.00 per dish (no currency conversion)');
  for (const label of ['Favorites', 'Dislikes', 'Dietary needs', 'Allergies', 'Spice preference']) await expect(value(page, label)).toHaveText('Not provided');
  await expect(value(page, 'Confirmed learned tastes')).toHaveCount(0);
  await expect(page.locator('#recommendation-context')).toContainText('Manually entered menu');
});

test('empty budget is unknown and unreviewed menus retain the generation lock', async ({ page }) => {
  await setup(page, { state: { profile: {}, mood: '', craving: '' }, menu: { restaurant_name: '', reviewed: false } });
  await expect(value(page, 'Budget')).toHaveText('No budget saved.');
  await expect(value(page, 'Saved craving')).toHaveText('None');
  await expect(page.locator('#recommendation-context h3')).toHaveText('Restaurant name not provided');
  await expect(page.locator('#recommendation-context')).toContainText('Review required');
  await expect(page.locator('#generate-recommendations')).toBeDisabled();
});

test('website provenance and grounded recommendation cautions are preserved', async ({ page }) => {
  const api = await setup(page, { menu: { source: 'website', source_url: 'https://synthetic.example/menu.pdf', source_requested_url: 'https://synthetic.example/menu', source_type: 'pdf', source_discovered: true }, recommendations: { items: [{ item_id: 'soup', name: 'Tomato soup', description: 'Warm tomato soup', price: 12, currency: 'USD', reason: 'Matches saved craving.', evidence: 'Warm tomato soup', budget_status: 'unknown', cautions: ['Confirm dairy ingredients with staff.'] }], excluded: [], warnings: ['Allergy safety is not verified.'], message: '' } });
  await expect(page.locator('#recommendation-context')).toContainText('Website menu');
  await expect(page.locator('#recommendation-source')).toContainText('PDF · Found from restaurant link');
  await expect(page.locator('#recommendation-source a')).toHaveAttribute('href', 'https://synthetic.example/menu.pdf');
  await expect(page.locator('.recommendation-card')).toContainText('Budget cannot be verified');
  await expect(page.locator('.recommendation-card')).toContainText('Confirm dairy ingredients with staff.');
  await expect(page.locator('#recommendation-results')).toContainText('Allergy safety is not verified.');
  expect(api.calls.every(call => call.method === 'GET')).toBe(true);
});

for (const width of [1440, 320]) {
  test(`inspectable synthetic context screenshot at ${width}px`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 1100 });
    await setup(page);
    await page.screenshot({ path: testInfo.outputPath(`recommendation-context-${width}.png`), fullPage: true });
  });
}

for (const width of [1440, 320]) {
 test(`ranking timeout at ${width}px explains the AI delay without exposing provider details or changing saved work`, async ({ page }, testInfo) => {
  await page.setViewportSize({ width, height: 1100 });
  const recommendations = { items: [{ item_id: 'soup', name: 'Tomato soup', description: 'Warm tomato soup', price: 12, currency: 'USD', reason: 'Matches saved craving.', evidence: 'Warm tomato soup', budget_status: 'unknown', cautions: ['Confirm dairy ingredients with staff.'] }], excluded: [], warnings: [], message: '' };
  const api = await setup(page, { rankingStatus: 504, recommendations });
  const before = await page.locator('#recommendation-context').innerText();
  await page.locator('#generate-recommendations').click();
  await expect(page.locator('#recommendation-status')).toContainText('AI service did not respond in time');
  await expect(page.locator('#recommendation-status')).toContainText('Your previous work is still here');
  await expect(page.locator('#generate-recommendations')).toBeEnabled();
  await expect(page.locator('.recommendation-card h2')).toHaveText('Tomato soup');
  expect(await page.locator('#recommendation-context').innerText()).toBe(before);
  await expect(page.locator('#recommendation-status')).not.toContainText('SECRET_PROVIDER_BODY');
  await expect(page.locator('#recommendation-status')).not.toContainText('private.example');
  await expect(page.locator('#recommendation-status img')).toHaveCount(0);
  expect(api.calls.filter(call => call.path === '/api/recommendations')).toHaveLength(1);
  await page.locator('#generate-recommendations').click();
  await expect(page.locator('#generate-recommendations')).toBeEnabled();
  expect(api.calls.filter(call => call.path === '/api/recommendations')).toHaveLength(2);
  expect(api.calls.filter(call => call.method !== 'GET').every(call => call.path === '/api/recommendations' && call.method === 'POST')).toBe(true);
  expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBe(false);
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
  await page.screenshot({ path: testInfo.outputPath(`recommendation-timeout-${width}.png`), fullPage: true });
 });
}

for (const [status, expected] of [[503, 'AI service is currently unavailable'], [502, 'AI service returned an invalid or unusable answer'], [429, 'Recommendation request is busy. Wait before trying again'], [422, 'Could not generate recommendations from these saved details']]) {
  test(`ranking ${status} uses safe ranking-specific copy and retains form drafts`, async ({ page }) => {
    const api = await setup(page, { rankingStatus: status });
    await page.evaluate(() => { location.hash = 'profile'; });
    await page.locator('#profile-form [name=favorites]').fill('Unsaved favorite draft');
    await page.evaluate(() => { location.hash = 'picks'; });
    await page.locator('#generate-recommendations').click();
    await expect(page.locator('#recommendation-status')).toContainText(expected);
    await expect(page.locator('#generate-recommendations')).toBeEnabled();
    await expect(page.locator('#recommendation-status')).not.toContainText('SECRET_PROVIDER_BODY');
    await expect(page.locator('#recommendation-status')).not.toContainText('photo');
    await expect(page.locator('#recommendation-status')).not.toContainText('private.example');
    await expect(page.locator('#recommendation-status img')).toHaveCount(0);
    await expect(page.locator('#profile-form [name=favorites]')).toHaveValue('Unsaved favorite draft');
    await expect(value(page, 'Favorites')).toHaveText('Thai food, potatoes');
    expect(api.calls.filter(call => call.path === '/api/recommendations')).toHaveLength(1);
    expect(api.calls.filter(call => call.method !== 'GET')).toHaveLength(1);
    expect(api.errors).toEqual([]);
  });
}

test('ranking conflict retains the established reload guidance', async ({ page }) => {
  const api = await setup(page, { rankingStatus: 409 });
  await page.locator('#generate-recommendations').click();
  await expect(page.locator('#recommendation-status')).toContainText('Data changed in another tab. Reload before saving; your current input is still here.');
  await expect(page.locator('#generate-recommendations')).toBeEnabled();
  expect(api.calls.filter(call => call.path === '/api/recommendations')).toHaveLength(1);
});

test('explicit ranking shows completed steps and elapsed time while sending one POST', async ({ page }) => {
  await page.clock.install();
  const api = await setup(page);
  let held;
  await page.route('**/api/recommendations', route => { api.calls.push({ path: '/api/recommendations', method: route.request().method() }); held = route; });
  await expect(page.locator('#recommendation-loading')).toBeHidden();
  await page.locator('#generate-recommendations').evaluate(button => { button.click(); button.click(); });
  await expect(page.getByRole('progressbar', { name: 'Generating recommendations' })).toBeVisible();
  await expect(page.locator('#recommendation-status')).toContainText('Generating recommendations');
  await expect(page.locator('#recommendation-progress')).toHaveAttribute('value', '1');
  await expect(page.locator('#recommendation-progress')).toHaveAttribute('max', '3');
  await expect(page.locator('#recommendation-progress-count')).toHaveText('Step 2 of 3');
  await expect(page.locator('#recommendation-elapsed')).toHaveText('Elapsed: 0 seconds');
  await page.clock.runFor(3000);
  await expect(page.locator('#recommendation-elapsed')).toHaveText('Elapsed: 3 seconds');
  await expect(page.locator('#generate-recommendations')).toBeDisabled();
  expect(api.calls.filter(call => call.path === '/api/recommendations')).toHaveLength(1);
  await held.fulfill({ status: 504, json: {} });
  await expect(page.locator('#generate-recommendations')).toBeEnabled();
});

test('clearing the workspace immediately stops and resets a pending ranking indicator', async ({ page }) => {
  await page.clock.install();
  await setup(page);
  let held;
  await page.route('**/api/recommendations', route => { held = route; });
  await page.locator('#generate-recommendations').click();
  await expect(page.locator('#recommendation-loading')).toBeVisible();
  await page.clock.runFor(2000);
  await page.evaluate(() => window.dispatchEvent(new Event('forkcast:cleared')));
  await expect(page.locator('#recommendation-loading')).toBeHidden();
  await page.clock.runFor(3000);
  await expect(page.locator('#recommendation-elapsed')).toHaveText('Elapsed: 0 seconds');
  await held.fulfill({ status: 504, json: {} });
  await expect.poll(() => page.evaluate(() => window.ForkCastApp.busy)).toBe(false);
  await expect(page.locator('#recommendation-loading')).toBeHidden();
  await expect(page.locator('#recommendation-status')).not.toContainText('did not respond');
});

test('saved context invalidation stops progress before a stale success completes', async ({ page }) => {
  await page.clock.install();
  const api = await setup(page);
  let held;
  await page.route('**/api/recommendations', route => { held = route; });
  await page.locator('#generate-recommendations').click();
  await expect(page.locator('#recommendation-loading')).toBeVisible();
  await page.evaluate(() => {
    Object.defineProperty(window.ForkCastPersonalization, 'confirmedContext', { get: () => [{ id: 'p1', term: 'smoky', polarity: 'like' }] });
    window.dispatchEvent(new Event('forkcast:saved'));
  });
  await expect(page.locator('#recommendation-loading')).toBeHidden();
  await page.clock.runFor(3000);
  await expect(page.locator('#recommendation-elapsed')).toHaveText('Elapsed: 0 seconds');
  await held.fulfill({ json: { ...api.envelope, menu: { ...api.envelope.menu, restaurant_name: 'STALE RESULT' } } });
  await expect.poll(() => page.evaluate(() => window.ForkCastApp.busy)).toBe(false);
  await expect(page.locator('#recommendation-context h3')).toHaveText("JAY'S PASTAS");
});

for (const width of [320, 1440]) {
  test(`loading bar fills available width and respects reduced motion at ${width}px`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 1100 });
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.clock.install();
    await setup(page);
    let held;
    await page.route('**/api/recommendations', route => { held = route; });
    await page.locator('#generate-recommendations').click();
    await expect(page.getByRole('progressbar', { name: 'Generating recommendations' })).toBeVisible();
    await page.clock.runFor(3000);
    const geometry = await page.locator('#recommendation-progress').evaluate(bar => ({ width: bar.getBoundingClientRect().width, available: bar.parentElement.clientWidth - parseFloat(getComputedStyle(bar.parentElement).paddingLeft) - parseFloat(getComputedStyle(bar.parentElement).paddingRight), animation: getComputedStyle(bar).animationName, overflow: document.documentElement.scrollWidth > innerWidth }));
    expect(geometry.width).toBeCloseTo(geometry.available, 0);
    expect(geometry.animation).toBe('none');
    expect(geometry.overflow).toBe(false);
    await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
    await page.screenshot({ path: testInfo.outputPath(`recommendation-loading-${width}.png`), fullPage: true });
    await held.fulfill({ status: 504, json: {} });
    await expect(page.locator('#generate-recommendations')).toBeEnabled();
  });
}

for (const status of [200, 504, 409]) {
  test(`ranking progress resets and stops its timer after ${status}`, async ({ page }) => {
    await page.clock.install();
    const recommendations = { items: [{ item_id: 'soup', name: 'Tomato soup', description: 'Warm tomato soup', price: 12, currency: 'USD', reason: 'Matches saved craving.', evidence: 'Warm tomato soup', budget_status: 'within_budget', cautions: ['Confirm dairy ingredients with staff.'] }], excluded: [], warnings: [], message: '' };
    const api = await setup(page, { recommendations });
    let held;
    await page.route('**/api/recommendations', route => { held = route; });
    await page.locator('#generate-recommendations').click();
    await expect(page.locator('#recommendation-loading')).toBeVisible();
    await expect(page.locator('.recommendation-card h2')).toHaveText('Tomato soup');
    await page.clock.runFor(2000);
    await held.fulfill(status === 200 ? { json: api.envelope } : { status, json: {} });
    await expect(page.locator('#generate-recommendations')).toBeEnabled();
    if (status === 200) {
      await expect(page.locator('#recommendation-loading')).toHaveAttribute('data-state', 'complete');
      await expect(page.locator('#recommendation-progress')).toHaveAttribute('value', '3');
    } else await expect(page.locator('#recommendation-loading')).toBeHidden();
    const stoppedElapsed = await page.locator('#recommendation-elapsed').textContent();
    await page.clock.runFor(3000);
    await expect(page.locator('#recommendation-elapsed')).toHaveText(stoppedElapsed);
    if (status !== 200) await expect(page.locator('#recommendation-elapsed')).toHaveText('Elapsed: 0 seconds');
    await expect(page.locator('.recommendation-card h2')).toHaveText('Tomato soup');
    await expect(page.locator('#recommendation-context h3')).toHaveText("JAY'S PASTAS");
  });
}

test('a superseded request finalizer cannot hide a newer ranking indicator', async ({ page }) => {
  await page.clock.install();
  await setup(page);
  // Only this race harness bypasses the shared lock to model a replaced workspace
  // whose old transport finishes after a newer explicit operation has started.
  await page.evaluate(() => { window.ForkCastApp.withServerOperation = task => task(); });
  const held = [];
  await page.route('**/api/recommendations', route => { held.push(route); });
  await page.locator('#generate-recommendations').click();
  await expect.poll(() => held.length).toBe(1);
  await page.evaluate(() => {
    Object.defineProperty(window.ForkCastPersonalization, 'confirmedContext', { get: () => [{ id: 'p1', term: 'smoky', polarity: 'like' }] });
    window.dispatchEvent(new Event('forkcast:saved'));
  });
  await expect(page.locator('#recommendation-loading')).toBeHidden();
  await page.locator('#generate-recommendations').click();
  await expect.poll(() => held.length).toBe(2);
  await page.clock.runFor(2000);
  await held[0].fulfill({ status: 504, json: {} });
  await page.clock.runFor(1000);
  await expect(page.locator('#recommendation-loading')).toBeVisible();
  await expect(page.locator('#recommendation-elapsed')).toHaveText('Elapsed: 3 seconds');
  await expect(page.locator('#recommendation-status')).not.toContainText('did not respond');
  await held[1].fulfill({ status: 504, json: {} });
  await expect(page.locator('#recommendation-loading')).toBeHidden();
});

test('saving a reviewed menu never starts the ranking progress indicator', async ({ page }) => {
  await page.clock.install();
  await setup(page);
  let held;
  await page.route('**/api/menu', route => { if (route.request().method() === 'PUT') held = route; else return route.fallback(); });
  await page.goto('http://context.forkcast.test/#menu');
  await expect(page.locator('#restaurant-name')).toHaveValue("JAY'S PASTAS");
  await page.locator('#restaurant-name').fill('Unsaved menu draft');
  await page.locator('#save-reviewed').click();
  await expect.poll(() => !!held).toBe(true);
  await expect(page.locator('#recommendation-loading')).toBeHidden();
  await page.clock.runFor(3000);
  await expect(page.locator('#recommendation-elapsed')).toHaveText('Elapsed: 0 seconds');
  await held.fulfill({ status: 502, json: {} });
  await expect(page.locator('#save-reviewed')).toBeEnabled();
});

function value(page, label) { return page.locator('#recommendation-context dt').filter({ hasText: new RegExp(`^${label}$`) }).locator('..').locator('dd'); }

test('saved recommendation context has a restaurant heading and readable labeled groups', async ({ page }) => {
  const api = await setup(page);
  const context = page.locator('#recommendation-context');
  await expect(context.getByRole('heading', { name: "JAY'S PASTAS" })).toBeVisible();
  await expect(context).toContainText('Uploaded menu photo');
  await expect(context).toContainText('Reviewed menu');
  for (const [label, expected] of [['Saved craving', 'Comforting'], ['Budget', '$15.00 per dish'], ['Favorites', 'Thai food, potatoes'], ['Dislikes', 'Bean sprouts'], ['Dietary needs', 'Not provided'], ['Allergies', 'Dairy'], ['Spice preference', 'Hot']]) await expect(value(page, label)).toContainText(expected);
  await expect(context).toContainText('no currency conversion');
  await expect(page.locator('#recommendation-safety')).toContainText('Check ingredients, cross-contact and dietary or religious needs with staff');
  await expect(page.locator('#recommendation-safety')).toContainText('do not verify safety or compliance');
  expect(api.calls.every(call => call.method === 'GET')).toBe(true);
  expect(api.errors).toEqual([]);
});
