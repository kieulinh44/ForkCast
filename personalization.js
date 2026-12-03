/* Workspace-scoped learning after explicit review saves; reads never invoke AI. */
(function () {
  'use strict';
  const app = window.ForkCastApp;
  const form = document.getElementById('feedback-form');
  const list = document.getElementById('feedback-list');
  let enabled = false;
  let persona = null;
  let epoch = 0;
  let readSequence = 0;
  let applying = false;
  let menu = null;
  let menuRevision = null;
  let menuSequence = 0;
  let linked = null;
  let editing = null;
  let reviewBase = null;
  let retainedPhoto = '';
  let photoRemoved = false;
  const controllers = new Set();
  const el = (tag, text, cls) => { const node = document.createElement(tag); if (text !== undefined) node.textContent = text; if (cls) node.className = cls; return node; };
  const status = el('p', '', 'muted full'); status.id = 'personalization-status'; status.setAttribute('role', 'status');
  form.after(status);
  const sourceLabel = el('label', 'Review source');
  const source = el('select'); source.id = 'review-source'; source.append(new Option('Manual entry', 'manual'), new Option('Choose restaurant & dish', 'menu')); sourceLabel.append(source); sourceLabel.hidden = true; form.prepend(sourceLabel);
  const itemLabel = el('label', 'Saved menu dish'); const itemSelect = el('select'); itemLabel.append(itemSelect); itemLabel.hidden = true; sourceLabel.after(itemLabel);
  const restaurantPickerLabel = el('label', 'Choose restaurant');
  const restaurantPicker = el('select'); restaurantPicker.id = 'review-restaurant'; restaurantPicker.setAttribute('aria-label', 'Choose restaurant'); restaurantPickerLabel.append(restaurantPicker); restaurantPickerLabel.hidden = true; sourceLabel.after(restaurantPickerLabel);
  const dishSearchLabel = el('label', 'Find a dish');
  const dishSearch = el('input'); dishSearch.type = 'search'; dishSearch.placeholder = 'Search dishes'; dishSearchLabel.append(dishSearch); dishSearchLabel.hidden = true; restaurantPickerLabel.after(dishSearchLabel);
  let historicalSelection = null;
  const restaurantLabel = el('label', 'Restaurant name'); const restaurant = el('input'); restaurant.maxLength = 200; restaurantLabel.append(restaurant); restaurantLabel.hidden = true; itemLabel.after(restaurantLabel);
  const sourceContext = el('p', '', 'muted full'); restaurantLabel.after(sourceContext);
  const submit = form.querySelector('button[type=submit]');
  const button = (text, action) => { const b = el('button', text, 'secondary'); b.type = 'button'; b.dataset.personalizationControl = ''; b.addEventListener('click', () => { if (!app.busy && enabled) action(); }); b.disabled = app.busy; return b; };
  let pendingLearning = null;
  const retryLearning = button('Retry preference update', () => {
    if (pendingLearning) void mutate('/api/personalization/analyze', 'POST', { apply: true, review_id: pendingLearning });
  });
  retryLearning.id = 'retry-preference-update'; retryLearning.hidden = true; status.after(retryLearning);
  const cancel = button('Cancel edit', resetEditor); cancel.hidden = true; submit.before(cancel);
  const clearHistory = button('Clear meal history', async () => {
    if (!window.confirm('Delete all meal reviews and preferences derived from them? Your profile, craving, and menu stay saved. This cannot be undone.')) return;
    if (await mutate('/api/feedback', 'DELETE', {})) { resetEditor(); preferenceEditor = null; document.getElementById('history-options').open = false; renderPreferences(); }
  });
  clearHistory.hidden = true; document.getElementById('history-options').append(clearHistory);
  let preferenceEditor = null;
  const learningPanel = el('div', undefined, 'panel personalization-panel'); learningPanel.hidden = true;
  const learningStatus = el('p', '', 'muted'); learningStatus.setAttribute('role', 'status'); learningStatus.id = 'learning-status';
  const learningIntro = el('p', 'Saving a review automatically updates food likes and dislikes from your notes. These tastes help future dish matches. You can edit or remove them here. Medical, allergy, dietary, and religious rules stay separate. This is not model training.');

  const resetPreferences = button('Reset learned preferences', async () => {
    if (!window.confirm('Reset all suggested and confirmed preferences? Your meal history stays saved.')) return;
    if (await mutate('/api/personalization/preferences', 'DELETE', {})) { preferenceEditor = null; renderPreferences(); }
  });
  const suggested = el('div'); suggested.id = 'suggested-preferences';
  const confirmed = el('div'); confirmed.id = 'confirmed-preferences';
  const learningPrivacy = el('p', 'Saving a review sends eligible review notes to class services over unencrypted HTTP. Use sample notes only, not private health information. Meal photos and hard-profile fields are not sent for learning.', 'safety');
  learningPanel.append(learningIntro, learningPrivacy, resetPreferences, learningStatus, el('h2', 'Earlier suggestions'), suggested, el('h2', 'Active learned tastes'), confirmed);
  document.querySelector('#view-preferences .lede').after(learningPanel);
  function renderPreferences() {
    if (preferenceEditor) return; // Keep original fields and base versions across read-only refreshes.
    suggested.replaceChildren(); confirmed.replaceChildren();
    for (const pref of persona?.preferences || []) {
      const card = el('article', undefined, 'preference-entry');
      card.append(el('h3', `${pref.polarity === 'like' ? 'Like' : 'Avoid'} · ${pref.term}`), el('small', pref.origin === 'user_edited' ? 'Edited by you · based on review evidence' : pref.status === 'confirmed' ? 'Learned from your review notes' : 'Earlier suggestion · based on review evidence'));
      for (const evidence of pref.evidence) {
        const review = persona.reviews.find(r => r.id === evidence.review_id);
        card.append(el('blockquote', evidence.quote));
        const link = el('a', `${review.dish} · ${review.restaurant_name || 'Restaurant not specified'} · ${review.origin === 'menu' ? 'Saved menu' : 'Manual entry'}`);
        link.href = '#feedback'; link.addEventListener('click', () => { requestAnimationFrame(() => app.revealMealReview(review.id)); }); card.append(link);
      }
      if (pref.status === 'suggested') card.append(button('Confirm preference', () => mutate(`/api/personalization/preferences/${encodeURIComponent(pref.id)}`, 'PATCH', { term: pref.term, polarity: pref.polarity, status: 'confirmed' })));
      card.append(button('Edit preference', () => {
        if (preferenceEditor) return;
        preferenceEditor = { ...pref, base: versions() };
        const editor = el('div', undefined, 'preference-editor');
        const termLabel = el('label', 'Preference term'); const term = el('input'); term.value = pref.term; term.maxLength = 120; term.dataset.personalizationControl = ''; termLabel.append(term);
        const polarityLabel = el('label', 'Preference direction'); const polarity = el('select'); polarity.append(new Option('Like', 'like'), new Option('Avoid', 'avoid')); polarity.value = pref.polarity; polarity.dataset.personalizationControl = ''; polarityLabel.append(polarity);
        const save = button('Save preference', async () => {
          if (!term.value.trim()) { status.textContent = learningStatus.textContent = 'Enter a preference term.'; term.focus(); return; }
          const original = preferenceEditor;
          if (await mutate(`/api/personalization/preferences/${encodeURIComponent(original.id)}`, 'PATCH', { term: term.value.trim(), polarity: polarity.value, status: original.status }, original.base)) { preferenceEditor = null; renderPreferences(); }
        });
        const cancelPreference = button('Cancel preference edit', () => { preferenceEditor = null; renderPreferences(); });
        editor.append(termLabel, polarityLabel, save, cancelPreference); card.append(editor); term.focus();
      }), button('Delete preference', async () => {
        if (await mutate(`/api/personalization/preferences/${encodeURIComponent(pref.id)}`, 'DELETE', {})) { if (preferenceEditor?.id === pref.id) preferenceEditor = null; renderPreferences(); }
      }));
      (pref.status === 'confirmed' ? confirmed : suggested).append(card);
    }
    if (!suggested.children.length) suggested.append(el('p', 'No earlier suggestions to review.', 'muted'));
    if (!confirmed.children.length) confirmed.append(el('p', 'No learned tastes yet. Describe what you liked or disliked in a meal review.', 'muted'));
  }
  function versions() { return { state_revision: app.revision, personalization_revision: persona.personalization_revision }; }
  function publishContext() {
    applying = true;
    try { window.dispatchEvent(new Event('forkcast:saved')); }
    finally { applying = false; }
  }
  function captureBase() { if (enabled && !reviewBase) { reviewBase = versions(); cancel.hidden = false; } }
  form.addEventListener('input', captureBase);
  form.addEventListener('change', captureBase);
  document.getElementById('remove-meal-photo').addEventListener('click', () => { if (enabled) { captureBase(); photoRemoved = true; retainedPhoto = ''; } });
  function resetEditor() {
    editing = null; linked = null; historicalSelection = null; reviewBase = null; retainedPhoto = ''; photoRemoved = false;
    form.reset(); app.resetMealPhoto(); source.disabled = app.busy; itemSelect.disabled = app.busy; form.elements.dish.readOnly = false; restaurant.readOnly = false;
    itemLabel.hidden = true; sourceContext.textContent = ''; cancel.hidden = true; submit.textContent = 'Save meal feedback →';
    restaurantPickerLabel.hidden = true; dishSearchLabel.hidden = true; dishSearch.value = ''; restaurantLabel.hidden = !enabled;
  }
  function restaurantGroups() {
    const groups = new Map();
    if (menu?.reviewed) groups.set('current', {name:menu.restaurant_name || 'Restaurant name not provided', current:true, items:menu.items});
    for (const review of persona?.reviews || []) {
      const key = `history:${review.restaurant_name}`;
      if (!groups.has(key)) groups.set(key, {name:review.restaurant_name || 'Restaurant not specified', current:false, items:[]});
      const group = groups.get(key);
      if (!group.items.some(item => item.name === review.dish)) group.items.push({id:`history:${review.id}`, name:review.dish, review});
    }
    return groups;
  }
  function populateDishes() {
    const value = itemSelect.value;
    itemSelect.replaceChildren(new Option('Choose a saved dish', ''));
    const group = restaurantGroups().get(restaurantPicker.value);
    const query = dishSearch.value.trim().toLocaleLowerCase();
    for (const item of group?.items || []) if (item.id === value || item.name.toLocaleLowerCase().includes(query)) itemSelect.add(new Option(item.name, item.id));
    if ([...itemSelect.options].some(option => option.value === value)) itemSelect.value = value;
  }
  function populateRestaurants() {
    const previous = restaurantPicker.value;
    const groups = restaurantGroups();
    restaurantPicker.replaceChildren(new Option('Choose a restaurant', ''));
    for (const [key, group] of groups) restaurantPicker.add(new Option(`${group.name} · ${group.current ? 'Current menu' : 'Past meals'}`, key));
    restaurantPicker.value = groups.has(previous) ? previous : groups.has('current') ? 'current' : '';
    populateDishes();
  }
  function selectItem() {
    const group = restaurantGroups().get(restaurantPicker.value);
    const item = source.value === 'menu' && group?.items.find(x => x.id === itemSelect.value);
    linked = item && group.current ? { item_id: item.id, menu_revision: menuRevision } : null;
    historicalSelection = item && !group.current ? item.review.id : null;
    form.elements.dish.readOnly = source.value === 'menu' && group?.current === true; restaurant.readOnly = form.elements.dish.readOnly;
    if (item) { form.elements.dish.value = item.name; restaurant.value = group.current ? menu.restaurant_name || '' : item.review.restaurant_name; sourceContext.textContent = group.current ? 'From your current reviewed menu.' : 'Copied from a past meal as a new manual review. Menu details may have changed.'; }
    else if (source.value === 'menu') { form.elements.dish.value = ''; restaurant.value = ''; sourceContext.textContent = 'Choose a restaurant and dish.'; }
    else sourceContext.textContent = '';
  }
  source.addEventListener('change', () => { if (!editing && !app.busy) { captureBase(); itemLabel.hidden = restaurantPickerLabel.hidden = dishSearchLabel.hidden = source.value !== 'menu'; restaurantLabel.hidden = source.value === 'menu'; if (source.value === 'manual') { linked = null; historicalSelection = null; } else populateRestaurants(); selectItem(); } });
  restaurantPicker.addEventListener('change', () => { if (app.busy || editing) return; captureBase(); linked = null; historicalSelection = null; itemSelect.value = ''; dishSearch.value = ''; populateDishes(); selectItem(); });
  dishSearch.addEventListener('input', () => { if (!app.busy) populateDishes(); });
  itemSelect.addEventListener('change', () => { captureBase(); selectItem(); });
  async function refreshMenu() {
    const version = epoch, sequence = ++menuSequence;
    try {
      const value = await request('/api/menu');
      if (version !== epoch || sequence !== menuSequence) return;
      if (!Number.isSafeInteger(value.menu_revision) || value.menu_revision < 0 || (value.menu !== null && (!value.menu || !Array.isArray(value.menu.items) || value.menu.items.length > 500 || value.menu.items.some(x => !x || typeof x.id !== 'string' || !x.id || typeof x.name !== 'string')))) throw Error('The server returned invalid saved menu data.');
      menu = value.menu; menuRevision = value.menu_revision;
      // Never change an already selected review's source or base version in the background.
      if (linked || historicalSelection || editing) return;
      populateRestaurants();
    } catch (error) { if (version === epoch && sequence === menuSequence) sourceContext.textContent = error.message; }
  }
  function editReview(review) {
    if (reviewBase && !window.confirm('Replace this unsaved meal note?')) return;
    resetEditor(); editing = { ...review }; reviewBase = versions(); retainedPhoto = review.photo || '';
    form.elements.dish.value = review.dish; form.elements.rating.value = String(review.rating); form.elements.notes.value = review.notes; restaurant.value = review.restaurant_name;
    source.value = review.origin === 'menu' ? 'menu' : 'manual'; source.disabled = true; itemLabel.hidden = true;
    restaurantPickerLabel.hidden = true; dishSearchLabel.hidden = true; restaurantLabel.hidden = false;
    form.elements.dish.readOnly = review.origin === 'menu'; restaurant.readOnly = review.origin === 'menu';
    sourceContext.textContent = 'Saving changes updates the tastes learned from this review. Deleting it removes those tastes.';
    if (retainedPhoto && /^data:image\/jpeg;base64,[A-Za-z0-9+/=]+$/.test(retainedPhoto)) { const preview = document.getElementById('meal-photo-preview'); preview.src = retainedPhoto; preview.hidden = false; document.getElementById('remove-meal-photo').hidden = false; }
    cancel.hidden = false; submit.textContent = 'Save changes'; location.hash = 'feedback'; form.elements.notes.focus();
  }
  function validPersona(value) {
    const text = (x, max) => typeof x === 'string' && x.length <= max;
    const id = x => typeof x === 'string' && /^[A-Za-z0-9_-]{1,80}$/.test(x);
    if (!value || !Number.isSafeInteger(value.state_revision) || value.state_revision < 0 || !Number.isSafeInteger(value.personalization_revision) || value.personalization_revision < 0 || !Array.isArray(value.reviews) || value.reviews.length > 100 || !Array.isArray(value.preferences) || value.preferences.length > 50) throw Error('The server returned invalid personalization data. Reload before saving.');
    if (value.reviews.some(r => !r || !id(r.id) || !text(r.dish, 200) || !r.dish.trim() || !Number.isInteger(r.rating) || r.rating < 1 || r.rating > 5 || !text(r.notes, 5000) || !text(r.restaurant_name, 200) || !['manual', 'menu'].includes(r.origin) || !Number.isSafeInteger(r.created_at) || !Number.isSafeInteger(r.updated_at))) throw Error('The server returned invalid review data. Reload before saving.');
    if (value.preferences.some(p => !p || !id(p.id) || !text(p.term, 120) || !p.term.trim() || !['like', 'avoid'].includes(p.polarity) || !['suggested', 'confirmed'].includes(p.status) || !['ai', 'user_edited'].includes(p.origin) || !Array.isArray(p.evidence) || p.evidence.length < 1 || p.evidence.length > 20 || p.evidence.some(e => !e || !id(e.review_id) || !text(e.quote, 500) || !e.quote.trim() || !value.reviews.some(r => r.id === e.review_id && r.notes.includes(e.quote))))) throw Error('The server returned invalid preference evidence. Reload before saving.');
    if (new Set(value.reviews.map(r => r.id)).size !== value.reviews.length || new Set(value.preferences.map(p => p.id)).size !== value.preferences.length) throw Error('The server returned invalid duplicate data.');
    return value;
  }
  async function request(path, method = 'GET', body) {
    const controller = new AbortController(); controllers.add(controller);
    const timer = setTimeout(() => controller.abort(), method === 'GET' ? 15000 : 100000);
    try {
      const identity = window.ForkCastAuth?.session?.workspace_nonce;
      const response = await fetch(path, { method, credentials: 'same-origin', cache: 'no-store', signal: controller.signal, headers: { ...(method === 'GET' ? {} : { 'Content-Type': 'application/json', 'X-ForkCast-Request': '1' }), ...window.ForkCastAuth?.headers() }, ...(method === 'GET' ? {} : { body: JSON.stringify(body) }) });
      window.ForkCastAuth?.assertWorkspace?.(identity);
      window.ForkCastAuth?.requireReload?.(response.status);
      if (!response.ok) {
        const messages = { 404: 'Preference learning is not available on this server.', 409: 'Data changed in another tab. Reload before saving; your input is still here.', 403: 'Guest session expired. Reload before saving.', 413: 'Workspace is too large. Your photo and input are still here. Remove a photo and retry.', 422: 'Check field lengths, rating, and preference limits (50 total, 20 confirmed). Your input is still here.' };
        if (path === '/api/personalization/analyze') Object.assign(messages, {
          429: 'Another AI request is running. Wait for it to finish, then retry.',
          502: 'The preference service returned an unusable result. Please retry.',
          503: 'The preference service is unavailable. Please try again later.',
          504: 'The preference service took too long. Please retry.'
        });
        const error = Error(messages[response.status] || 'Request failed. Your input is still here.'); error.status = response.status; throw error;
      }
      let value;
      try { value = await response.json(); } catch { throw Error('The server returned an invalid response. Your input is still here.'); }
      window.ForkCastAuth?.assertWorkspace?.(identity);
      return value;
    } catch (error) {
      if (error.status || error.message.startsWith('The server')) throw error;
      throw Error('Connection lost; the outcome is uncertain. Your input is still here. Refresh saved history before retrying; do not repeat an AI request automatically.');
    } finally { clearTimeout(timer); controllers.delete(controller); }
  }
  function renderReviews() {
    app.renderMealHistory([...(persona?.reviews || [])].sort((a, b) => b.created_at - a.created_at), review => {
      const row = el('article', undefined, 'feedback-entry'); row.id = `review-${review.id}`;
      row.append(el('strong', review.dish), el('small', `${review.rating} / 5 · ${review.restaurant_name || 'Restaurant not specified'}`));
      if (review.notes) { const notes = el('details', undefined, 'meal-note-details'); notes.append(el('summary', 'Read notes'), el('p', review.notes)); row.append(notes); }
      if (typeof review.photo === 'string' && review.photo.length <= 700000 && /^data:image\/jpeg;base64,[A-Za-z0-9+/=]+$/.test(review.photo)) {
        const img = el('img', undefined, 'review-photo'); img.src = review.photo; img.alt = `Meal photo for ${review.dish}`; img.loading = 'lazy'; row.append(img);
      }
      const actions = el('div', undefined, 'meal-row-actions');
      actions.append(button('Edit review', () => editReview(review)), button('Delete review', async () => {
        if (!window.confirm('Delete this review and preferences derived from it? This cannot be undone.')) return;
        if (await mutate(`/api/feedback/${encodeURIComponent(review.id)}`, 'DELETE', {})) { if (editing?.id === review.id) resetEditor(); }
      }));
      row.append(actions); return row;
    });
  }
  async function refresh() {
    if (!enabled) return;
    const version = epoch, sequence = ++readSequence;
    try {
      const next = validPersona(await request('/api/personalization'));
      if (version !== epoch || sequence !== readSequence) return;
      if (next.state_revision !== app.revision || next.personalization_revision < persona.personalization_revision) throw Error('Data changed in another tab. Reload before saving; your input is still here.');
      const previousContext = JSON.stringify(window.ForkCastPersonalization.confirmedContext);
      persona = next; renderReviews(); renderPreferences();
      if (previousContext !== JSON.stringify(window.ForkCastPersonalization.confirmedContext)) publishContext();
    } catch (error) { if (version === epoch && sequence === readSequence) status.textContent = error.message; }
  }
  function acceptMutation(envelope) {
    const next = validPersona(envelope.personalization);
    if (!envelope.state || !envelope.state.profile || typeof envelope.state.profile !== 'object' || Array.isArray(envelope.state.profile) || typeof envelope.state.mood !== 'string' || typeof envelope.state.craving !== 'string' || typeof envelope.state.menuUrl !== 'string' || !Array.isArray(envelope.state.feedback) || !Number.isSafeInteger(envelope.revision) || envelope.revision < 0 || envelope.revision !== next.state_revision) throw Error('The server returned invalid saved data. Your input is still here.');
    const previous = persona;
    persona = next; applying = true;
    try { app.acceptExternalState(envelope); } catch (error) { persona = previous; throw error; } finally { applying = false; }
    if (pendingLearning && !next.reviews.some(review => review.id === pendingLearning)) {
      pendingLearning = null; retryLearning.hidden = true;
    }
    renderReviews(); renderPreferences();
    return next;
  }
  async function mutate(path, method, fields, baseVersions, options = {}) {
    if (!enabled || app.busy) return false;
    if (reviewBase && path.startsWith('/api/personalization/')) {
      status.textContent = learningStatus.textContent = 'Save or cancel your meal review before changing learned preferences. Your original review revision is preserved.';
      return false;
    }
    const version = epoch; ++readSequence;
    try {
      return await app.withServerOperation(async () => {
        const previousReviewIds = new Set(persona.reviews.map(review => review.id));
        const envelope = await request(path, method, { ...fields, ...(baseVersions || versions()) });
        if (version !== epoch) return false;
        const next = acceptMutation(envelope);
        status.textContent = learningStatus.textContent = 'Saved to this workspace.';
        if (path === '/api/personalization/analyze') {
          pendingLearning = null; retryLearning.hidden = true;
          status.textContent = learningStatus.textContent = learningOutcome(fields.review_id, false);
        }
        if (options.learnReview) {
          const savedReview = method === 'POST'
            ? next.reviews.find(review => !previousReviewIds.has(review.id))
            : next.reviews.find(review => review.id === decodeURIComponent(path.split('/').at(-1)));
          if (savedReview) { app.resetMealHistoryView(); renderReviews(); }
          resetEditor(); pendingLearning = null; retryLearning.hidden = true;
          if (savedReview?.notes.trim()) {
            status.textContent = learningStatus.textContent = 'Review saved. Updating preferences…';
            try {
              const learned = await request('/api/personalization/analyze', 'POST', { ...versions(), apply: true, review_id: savedReview.id });
              if (version !== epoch) return false;
              acceptMutation(learned);
              status.textContent = learningStatus.textContent = learningOutcome(savedReview.id, true);
            } catch (error) {
              if (version === epoch) {
                status.textContent = learningStatus.textContent = `Review saved, but preferences could not be updated. ${error.message}`;
                if ([429, 502, 503, 504].includes(error.status)) {
                  pendingLearning = savedReview.id; retryLearning.hidden = false;
                }
              }
            }
          } else status.textContent = learningStatus.textContent = 'Review saved. Add taste details in your notes to update preferences.';
        }
        return true;
      });
    } catch (error) { if (version === epoch) status.textContent = learningStatus.textContent = error.message; return false; }
  }
  function learningOutcome(reviewId, afterSave) {
    const active = persona.preferences.some(pref => pref.status === 'confirmed' && pref.evidence.some(item => item.review_id === reviewId));
    if (active) return afterSave ? 'Review saved and preferences updated.' : 'Preferences updated.';
    return 'Review saved. No new tastes were added from these notes. Only non-sensitive food preferences can be learned.';
  }
  form.addEventListener('submit', async event => {
    if (!enabled) return;
    event.preventDefault();
    if (app.busy || !app.ready || app.mealPhotoProcessing) return;
    captureBase();
    const fields = { dish: form.elements.dish.value.trim(), rating: Number(form.elements.rating.value), notes: form.elements.notes.value.trim(), restaurant_name: restaurant.value.trim() };
    if (!fields.dish || !Number.isInteger(fields.rating) || fields.rating < 1 || fields.rating > 5) return;
    if (app.mealPhoto) fields.photo = app.mealPhoto;
    else if (editing && retainedPhoto && !photoRemoved) fields.photo = retainedPhoto;
    if (!editing && source.value === 'menu') {
      if (!linked && !historicalSelection) { status.textContent = 'Choose a restaurant and dish first.'; return; }
      if (linked) Object.assign(fields, linked);
    }
    if (editing?.origin === 'menu') { fields.dish = editing.dish; fields.restaurant_name = editing.restaurant_name; }
    await mutate(editing ? `/api/feedback/${encodeURIComponent(editing.id)}` : '/api/feedback', editing ? 'PATCH' : 'POST', fields, reviewBase, { learnReview: true });
  });
  window.addEventListener('forkcast:saved', () => { if (!applying) { void refresh(); if (enabled) void refreshMenu(); } });
  window.addEventListener('forkcast:lock', () => {
    if (!enabled) return;
    document.querySelectorAll('[data-personalization-control]').forEach(b => { b.disabled = !app.ready || app.busy; });
    source.disabled = !app.ready || app.busy || !!editing;
  });
  window.addEventListener('forkcast:review-dish', async event => {
    if (!enabled || app.busy) return;
    const detail = event.detail, version = epoch;
    location.hash = 'feedback';
    await refreshMenu();
    if (version !== epoch || app.busy) return;
    if (!detail || detail.menu_revision !== menuRevision || !menu?.reviewed || !menu.items.some(x => x.id === detail.item_id)) { status.textContent = 'This dish selection expired. Refresh the menu and choose a current dish, or use Manual entry.'; return; }
    if (reviewBase && !window.confirm('Replace this unsaved meal note?')) return;
    resetEditor(); source.value = 'menu'; itemLabel.hidden = false;
    restaurantPickerLabel.hidden = false; dishSearchLabel.hidden = false; restaurantLabel.hidden = true;
    populateRestaurants(); restaurantPicker.value = 'current'; dishSearch.value = '';
    itemSelect.replaceChildren(new Option('Choose a saved dish', '')); for (const item of menu.items) itemSelect.add(new Option(item.name, item.id));
    itemSelect.value = detail.item_id; captureBase(); selectItem(); form.elements.rating.focus();
  });
  window.addEventListener('forkcast:cleared', () => {
    epoch++; readSequence++; menuSequence++;
    controllers.forEach(c => c.abort()); controllers.clear();
    menu = null; menuRevision = null; preferenceEditor = null; pendingLearning = null; retryLearning.hidden = true;
    persona = { state_revision: app.revision, personalization_revision: 0, reviews: [], preferences: [] };
    app.resetMealHistoryView(); document.getElementById('history-options').open = false;
    resetEditor(); itemSelect.replaceChildren(new Option('Choose a saved dish', ''));
    renderReviews(); renderPreferences(); status.textContent = ''; learningStatus.textContent = '';
  });
  window.ForkCastPersonalization = { get enabled() { return enabled; }, get confirmedContext() { return (persona?.preferences || []).filter(p => p.status === 'confirmed').map(({id, term, polarity}) => ({id, term, polarity})); }, renderReviews };
  window.ForkCastPersonalization.initializationPromise = app.readinessPromise.then(async () => {
    if (app.mode !== 'server' || app.health?.features?.preference_learning !== true) return;
    const version = epoch;
    try {
      // Canonical history and confirmed ranking context must precede every write,
      // including legacy review saves while this feature is not enabled yet.
      await app.withServerOperation(async () => {
        const next = validPersona(await request('/api/personalization'));
        if (version !== epoch) return;
        if (next.state_revision !== app.revision) throw Error('Data changed in another tab. Reload before saving; your input is still here.');
        persona = next; enabled = true; sourceLabel.hidden = false; restaurantLabel.hidden = false;
        clearHistory.hidden = false; document.getElementById('history-options').hidden = false;
        learningPanel.hidden = false; document.querySelector('#view-preferences .empty-state').hidden = true;
        renderReviews(); renderPreferences(); publishContext(); void refreshMenu();
      });
    } catch (error) { if (version === epoch) status.textContent = error.message; }
  });
})();
