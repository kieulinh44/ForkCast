/* Explicit, reviewed-menu workflow. All user/model text uses textContent. */
(() => {
  'use strict';
  const app = window.ForkCastApp;
  const $ = id => document.getElementById(id);
  let envelope = { menu_revision: 0, menu: null, recommendations: null };
  let dirty = false;
  let catalog = new Map();
  let origins = new Map();
  let page = 0;
  let expanded = null;
  const pageSize = 10;
  let localId = 0;
  const jobRequests = new Set();
  function money(value, currency) {
    if (!Number.isFinite(value) || currency == null) return null;
    try { return new Intl.NumberFormat('en-US', { style: 'currency', currency: String(currency).toUpperCase() }).format(value); }
    catch { return null; }
  }
  function itemCopy(item) {
    return {id:item.id || `local-${Date.now()}-${++localId}`,name:item.name || '',description:item.description || '',price:item.price ?? null,price_note:item.price_note || '',...(item.category ? {category:item.category} : {})};
  }
  function dirtySummary() {
    const status = dirty ? 'Unsaved changes' : envelope.menu?.reviewed ? 'Saved' : 'Review, then save';
    $('catalog-dirty').textContent = `${catalog.size} ${catalog.size === 1 ? 'dish' : 'dishes'} · ${status}`;
  }
  let manualReplacement = false;
  let epoch = 0;
  let contextKey = '';
  let loaded = false;
  const picks = document.createElement('div');
  picks.id = 'menu-recommendations';
  picks.hidden = true;
  picks.innerHTML = `<div class="panel recommendation-setup">
    <section id="recommendation-context" aria-label="Saved recommendation context"></section>
    <div id="recommendation-source" class="menu-source" hidden></div>
    <div class="recommendation-actions"><button id="generate-recommendations" class="primary" type="button" disabled>Generate recommendations</button></div>
    <p id="recommendation-status" role="status" aria-live="polite"></p>
    <div id="recommendation-loading" class="workflow-progress" hidden><div class="workflow-progress-heading"><label id="recommendation-progress-label" for="recommendation-progress">Generating recommendations</label><span id="recommendation-progress-count"></span></div><progress id="recommendation-progress" max="3" value="0" aria-describedby="recommendation-progress-note recommendation-elapsed"></progress><p id="recommendation-progress-note">Checking your saved menu.</p><p class="progress-basis">Progress follows completed steps, not AI thinking time.</p><p id="recommendation-elapsed" aria-live="off">Elapsed: 0 seconds</p></div>
    </div><h2 id="recommendation-results-title" tabindex="-1" hidden>Recommended for you</h2>
    <p id="recommendation-safety" class="safety" hidden>Check ingredients, cross-contact and dietary or religious needs with staff; recommendations do not verify safety or compliance.</p>
    <div id="recommendation-results"></div>`;
  $('legacy-picks').after(picks);
  function text(tag, value, className) { const el = document.createElement(tag); el.textContent = value; if (className) el.className = className; return el; }
  function safeSourceUrl(value) {
    if (typeof value !== 'string' || !value || value.length > 2048 || /[\u0000-\u0020\u007f-\u009f]/.test(value)) return false;
    try { const url = new URL(value); return ['http:','https:'].includes(url.protocol) && !url.username && !url.password; } catch { return false; }
  }
  function menuDetails(title, lines) {
    const details = text('details', '', 'menu-details');
    details.append(text('summary', title));
    const list = text('ul', '');
    for (const line of lines) list.append(text('li', line));
    details.append(list);
    return details;
  }
  function renderSource(target, menu) {
    target.replaceChildren();
    target.hidden = menu?.source !== 'website';
    if (target.hidden) return;
    const receipt = menu.import_summary;
    const partial = receipt?.status === 'partial' || receipt?.limits_reached || receipt?.failed_batches > 0
      || (receipt?.total_batches > receipt?.completed_batches)
      || (receipt?.total_pages > receipt?.processed_pages)
      || menu.extracted_item_count > menu.items.length
      || menu.warnings.some(warning => /partial import|partial menu|truncat/i.test(warning));
    const line = text('p', `${menu.items.length} ${menu.items.length === 1 ? 'dish' : 'dishes'} in your menu. `, 'menu-source-summary');
    const anchor = text('a', 'View original menu');
    anchor.href = menu.source_url; anchor.title = menu.source_url; anchor.target = '_blank'; anchor.rel = 'noopener noreferrer';
    line.append(anchor); target.append(line);
    if (partial) target.append(text('p', 'Some dishes may be missing. Compare with the original menu.', 'menu-coverage-note'));
    const facts = [`${menu.source_type.toUpperCase()}${menu.source_discovered ? ' · Found from restaurant link' : ''}`];
    if (receipt) {
      facts.push(receipt.status === 'partial' ? 'Partial import' : 'Import finished');
      if (receipt.total_batches > 0) facts.push(`${receipt.completed_batches}/${receipt.total_batches} batches completed · ${receipt.failed_batches} failed batches`);
      if (receipt.total_pages > 0) facts.push(`${receipt.processed_pages}/${receipt.total_pages} pages processed`);
      if (receipt.limits_reached) facts.push('Import limit reached');
    }
    if (menu.extracted_item_count > menu.items.length) facts.push(`${menu.items.length} of ${menu.extracted_item_count} extracted dishes retained`);
    facts.push(...menu.warnings, 'An import may not include every dish. Check the original menu for missing sections.');
    target.append(menuDetails('Import details', facts));
  }
  function message(value) { $('workflow-message').textContent = value; }
  function menuActionStatus(value) { $('menu-action-status').textContent = value; }
  function updateProgress() {
    const box = $('menu-progress');
    if (!menuProgress || menuProgress.version !== epoch) { box.hidden = true; return; }
    const job = menuProgress.kind === 'link' && (followingJob || menuProgress.finished) ? currentJob : null;
    const total = job?.total_batches || job?.total_pages;
    if (total > 0) {
      const done = job.total_batches ? job.completed_batches : job.processed_pages;
      const partial = menuProgress.finished && (job.status === 'partial' || job.failed_batches > 0 || envelope.menu?.import_summary?.status === 'partial');
      paintProgress('menu', done, total, partial ? 'Partial menu added' : menuProgress.finished ? 'Menu added' : 'Reading your menu',
        menuProgress.finished ? 'Check the dishes, then save your menu.' : `Reading menu parts: ${done} of ${total}.`,
        partial ? 'partial' : menuProgress.finished ? 'complete' : 'running', 'parts');
      return;
    }
    const done = followingJob && ['parsing', 'extracting', 'publishing'].includes(job?.phase) ? 1 : menuProgress.done;
    paintProgress('menu', done, 3, menuProgress.finished ? 'Menu added' : 'Adding your menu', menuProgress.note, menuProgress.finished ? 'complete' : 'running');
  }
  function update() {
    const available = app.mode === 'server' && app.ready && loaded;
    if (available) {
      const count = envelope.menu?.items.length || 0;
      const linkCount = app.menuLinks.length;
      $('menu-status').textContent = envelope.menu ? (envelope.menu.reviewed ? `Reviewed menu · ${count} ${count === 1 ? 'dish' : 'dishes'}` : `Review ${count} extracted ${count === 1 ? 'dish' : 'dishes'}`) : !$('menu-preview').hidden ? 'Photo preview · not read' : linkCount ? (linkCount === 1 ? 'Link saved · not read' : `${linkCount} links saved · not read`) : 'Add a restaurant menu';
    } else if (app.busy) {
      $('menu-status').textContent = 'A menu read is still running — uploads are on hold until it finishes.';
    }
    const locked = !available || app.busy;
    $('retry-menu').hidden = app.mode !== 'server' || loaded;
    $('retry-menu').disabled = app.busy;
    document.querySelectorAll('#menu-dishes button, #menu-dishes input, #menu-dishes textarea').forEach(control => {control.disabled = locked;});
    $('catalog-prev').disabled = locked || page === 0;
    $('catalog-next').disabled = locked || (page+1)*pageSize >= filteredItems().length;
    const hasUpload = Boolean($('pdf-file').files[0] || $('menu-file').files[0] || $('menu-url').value.trim());
    $('import-menu').disabled = locked || !hasUpload;
    document.querySelectorAll('[data-read-menu-url]').forEach(button => { button.disabled = locked; });
    $('manual-menu').disabled = locked;
    $('clear-menu').disabled = locked;
    $('analyze-menu').disabled = locked || !$('menu-file').files[0] || $('menu-preview').hidden;
    $('read-pdf').disabled = locked || !$('pdf-file').files[0];
    $('menu-file').disabled = locked && app.mode === 'server';
    $('remove-photo').disabled = app.busy;
    $('save-reviewed').disabled = locked;
    $('add-dish').disabled = locked || catalog.size >= 500;
    dirtySummary();
    jobControls();
    $('generate-recommendations').disabled = locked || dirty || !envelope.menu?.reviewed || !envelope.menu.items.length;
    $('continue-menu').disabled = app.mode === 'server' && (locked || dirty || !envelope.menu?.reviewed);
    updateProgress();
  }
  function editor(menu) {
    $('menu-editor').hidden = !menu;
    menuActionStatus('');
    $('menu-notes').replaceChildren();
    $('review-status').textContent = '';
    renderSource($('menu-source'), menu);
    catalog = new Map((menu?.items || []).map(item => { const copy = itemCopy(item); return [copy.id,copy]; }));
    origins = new Map((menu?.items || []).map(item => [item.id, {source_page:item.source_page,source_url:item.source_url,source_section:item.source_section}]));
    page = 0; expanded = null;
    $('catalog-search').value = ''; $('catalog-category').value = ''; $('catalog-unknown').checked = false;
    renderCatalog();
    if (!menu) return;
    $('restaurant-name').value = menu.restaurant_name || '';
    if (menu.currency && !Array.from($('menu-currency').options).some(o => o.value === menu.currency)) $('menu-currency').add(new Option(menu.currency, menu.currency));
    $('menu-currency').value = menu.currency || '';
    renderCatalog();
    $('review-status').textContent = menu.reviewed ? 'Reviewed menu saved' : 'Check the dishes, then save your menu.';
    if (menu.source !== 'website' && menu.warnings?.length) {
      if (menu.extracted_item_count > menu.items.length) $('menu-notes').append(text('p', 'Some dishes may be missing. Compare with the original menu.', 'menu-coverage-note'));
      $('menu-notes').append(menuDetails('Menu notes', menu.warnings));
    }
    if (menu && !menu.currency && menu.items.some(item => item.price !== null)) {
      $('menu-notes').append(text('p', 'Currency unknown. Choose it only if it’s shown on the menu.', 'muted'));
    }
  }
  function filteredItems() {
    const search = $('catalog-search').value.trim().toLowerCase();
    return [...catalog.values()].filter(item => (!search || [item.name,item.description,item.category || 'Uncategorized'].some(value => value.toLowerCase().includes(search))) && (!$('catalog-category').value || (item.category || 'Uncategorized') === $('catalog-category').value) && (!$('catalog-unknown').checked || item.price === null));
  }
  function renderCatalog(focusId) {
    const selected = $('catalog-category').value;
    $('catalog-category').replaceChildren(new Option('All categories',''));
    [...new Set(['Uncategorized',...Array.from(catalog.values(),item => item.category || 'Uncategorized')])].sort().forEach(category => $('catalog-category').add(new Option(category,category)));
    $('catalog-category').value = selected;
    const matches = filteredItems();
    const pages = Math.max(1,Math.ceil(matches.length / pageSize));
    page = Math.max(0,Math.min(page,pages-1));
    $('menu-dishes').replaceChildren();
    for (const item of matches.slice(page*pageSize,(page+1)*pageSize)) {
      const row = text('article','','catalog-row'); row.dataset.itemId = item.id;
      const summary = text('div','','catalog-summary');
      summary.append(text('strong',item.name || 'New dish'),text('span',`${item.price === null ? 'Price unknown' : (money(item.price, $('menu-currency').value) || item.price + ' ' + ($('menu-currency').value || '(currency unknown)'))} · ${item.category || 'Uncategorized'}`,'muted'));
      const description = text('details', '', 'catalog-description-details');
      description.append(text('summary', 'Description'), text('p', item.description, 'catalog-description'));
      const origin = origins.get(item.id);
      const evidence = origin && [Number.isSafeInteger(origin.source_page) && origin.source_page > 0 ? `Source page ${origin.source_page}` : '', typeof origin.source_section === 'string' ? origin.source_section : ''].filter(Boolean).join(' · ');
      if (evidence) description.append(text('p', evidence, 'muted'));
      summary.append(description);
      const actions = text('div','','catalog-row-actions');
      const edit = text('button','Edit','secondary');edit.type='button';edit.dataset.editItem=item.id;
      edit.setAttribute('aria-expanded',String(expanded === item.id));
      edit.addEventListener('click',() => {expanded = expanded === item.id ? null : item.id;renderCatalog(item.id);if(expanded) $('menu-dishes').querySelector('[data-field=name]').focus();});
      const remove = text('button','Remove','text-button');remove.type='button';remove.setAttribute('aria-label',`Remove ${item.name || 'new dish'}`);
      remove.addEventListener('click',() => {if(app.busy)return;catalog.delete(item.id);if(expanded === item.id)expanded=null;changed();renderCatalog();$('add-dish').focus();});
      actions.append(edit,remove);row.append(summary,actions);
      if(expanded === item.id) {
        const fields=text('fieldset','','dish-editor'); fields.append(text('legend',`Edit ${item.name || 'new dish'}`));
        for(const [key,label,limit] of [['name','Name',200],['description','Description',2000],['price','Price',20],['price_note','Price note',300],['category','Category',120]]) {
          const wrapper=text('label',label);const input=document.createElement(key === 'description' ? 'textarea' : 'input');input.dataset.field=key;input.value=item[key] ?? '';
          if(key === 'price'){input.type='number';input.min='0';input.step='0.01';input.placeholder='Unknown — leave blank';}else input.maxLength=limit;
          input.addEventListener('input',() => {item[key]=key === 'price' ? (input.value.trim() === '' ? null : Number(input.value)) : input.value; if(key === 'category' && !input.value) delete item.category;});
          wrapper.append(input);fields.append(wrapper);
        }
        fields.addEventListener('keydown',event => {if(event.key === 'Escape'){event.preventDefault();expanded=null;renderCatalog(item.id);}});row.append(fields);
      }
      $('menu-dishes').append(row);
    }
    $('catalog-count').textContent = `${matches.length ? page*pageSize+1 : 0}–${Math.min((page+1)*pageSize,matches.length)} of ${matches.length} matching · ${catalog.size} total · Page ${page+1} of ${pages}`;
    $('catalog-prev').disabled = app.busy || page === 0;$('catalog-next').disabled = app.busy || page+1 >= pages;
    dirtySummary();
    if(focusId) [...document.querySelectorAll('[data-edit-item]')].find(button => button.dataset.editItem === focusId)?.focus();
  }
  function changed() {
    stopRecommendationProgress(recommendationProgress?.version);
    if (menuProgress?.finished) finishMenuProgress(menuProgress.version);
    dirty = true;
    menuActionStatus('Unsaved changes.');
    $('review-status').textContent = 'Unsaved changes · Save reviewed menu before continuing.';
    $('recommendation-results').replaceChildren();
    $('recommendation-status').textContent = 'Menu changed. Save reviewed menu, then regenerate.';
    update();
  }
  function readMenu() {
    const items = [...catalog.values()].map(item => ({id:item.id,name:item.name.trim(),description:item.description.trim(),price:item.price,price_note:item.price_note.trim(),...(item.category?.trim() ? {category:item.category.trim()} : {})}));
    if (!items.length || items.length > 500 || items.some(x => !x.name || (x.price !== null && (!Number.isFinite(x.price) || x.price < 0)))) throw new Error('Add 1–500 named dishes with valid nonnegative prices, or leave unknown prices blank.');
    return { restaurant_name: $('restaurant-name').value.trim(), currency: $('menu-currency').value || null, items };
  }
  const sharedRecommendationNotices = new Set([
    'Confirm ingredients and cross-contact with restaurant staff before ordering; menu text does not establish allergy safety.',
    'Common conflict checks are incomplete. Missing ingredients, free-text restrictions, and religious compliance remain unverified; confirm with staff.'
  ]);
  function matchReasons(item) {
    const prefix = `Menu evidence: “${item.evidence}”.`;
    const reason = item.reason.startsWith(prefix) ? item.reason.slice(prefix.length).trim() : item.reason;
    const ranked = 'Ranked for your ';
    const reasons = reason.startsWith(ranked) ? reason.slice(ranked.length).replace(/\.$/, '').split(', ') : [reason || 'Selected from your reviewed menu'];
    const list = text('ul', '', 'match-reasons');
    for (const value of reasons) list.append(text('li', value.charAt(0).toUpperCase() + value.slice(1)));
    return list;
  }
  function renderResults() {
    const target = $('recommendation-results');
    target.replaceChildren();
    const { profile, mood, craving, learned_preferences = [] } = app.context;
    const budget = profile.budget ? `${money(Number(profile.budget), profile.currency || 'USD') || `${profile.budget} ${profile.currency || 'USD'}`} per dish (no currency conversion).` : 'No budget saved.';
    const sourceLabel = envelope.menu?.source === 'photo' ? 'Uploaded menu photo' : envelope.menu?.source === 'manual' ? 'Manually entered menu' : envelope.menu?.source === 'website' ? 'Website menu' : 'No menu';
    const context = $('recommendation-context');
    const source = text('p', `${sourceLabel} · ${envelope.menu?.reviewed ? 'Reviewed menu' : 'Review required'}`, 'recommendation-context-source');
    const details = text('dl', '', 'recommendation-context-details');
    const fields = [['Saved craving', craving || mood || 'None'], ['Budget', budget], ...[['Favorites', 'favorites'], ['Dislikes', 'dislikes'], ['Dietary needs', 'dietary'], ['Allergies', 'allergies'], ['Spice preference', 'spice']].map(([label, key]) => [label, profile[key] || 'Not provided'])];
    if (learned_preferences.length) fields.push(['Confirmed learned tastes', learned_preferences.map(preference => `${preference.polarity === 'like' ? 'Like' : 'Avoid'}: ${preference.term}`).join('\n')]);
    for (const [label, value] of fields) {
      const field = text('div', '', 'recommendation-context-field');
      field.append(text('dt', label), text('dd', value));
      details.append(field);
    }
    const preferences = text('details', '', 'recommendation-preferences');
    preferences.id = 'recommendation-preferences';
    preferences.open = $('recommendation-preferences')?.open || false;
    preferences.append(text('summary', 'Preferences and budget'), details);
    context.replaceChildren(text('h3', envelope.menu?.restaurant_name || 'Restaurant name not provided'), source, preferences);
    renderSource($('recommendation-source'), envelope.menu);
    const recs = dirty ? null : envelope.recommendations;
    $('recommendation-results-title').hidden = !recs;
    $('recommendation-results-title').textContent = recs?.items.length ? 'Recommended for you' : 'No matching dishes';
    $('recommendation-safety').hidden = !recs?.items.length;
    if (dirty) $('recommendation-status').textContent = 'Unsaved menu changes. Save reviewed menu, then regenerate.';
    $('generate-recommendations').textContent = recs ? 'Regenerate recommendations' : 'Generate recommendations';
    if (!recs) {
      if (!dirty && !envelope.context_changed) $('recommendation-status').textContent = envelope.menu?.reviewed ? 'Ready to find your next dish.' : 'Save a reviewed menu before generating recommendations. Add a photo or enter dishes manually.';
      return;
    }
    $('recommendation-status').textContent = recs.message || (recs.items.length ? `${recs.items.length} ${recs.items.length === 1 ? 'suggestion' : 'suggestions'} from your reviewed menu.` : 'No matching dishes. Review exclusions or change your menu and preferences.');
    if (recs.catalog_counts) {
      const counts = recs.catalog_counts;
      if ([counts.total,counts.eligible,counts.shortlisted].every(value => Number.isSafeInteger(value) && value >= 0) && counts.shortlisted <= counts.eligible && counts.eligible <= counts.total) {
        const screening = text('details', '', 'recommendation-meta');
        screening.append(text('summary', 'Menu screening details'), text('p', `Full catalog: ${counts.total} dishes screened · ${counts.eligible} eligible · ${counts.shortlisted} sent to the AI shortlist.`, 'safety'));
        target.append(screening);
      }
    }
    recs.items.slice(0,3).forEach(item => {
      const card = text('article', '', 'panel recommendation-card');
      const formatted = money(item.price, item.currency);
      const price = item.price === null ? 'Price unknown' : (formatted || `${item.price} ${item.currency || '(currency unknown)'}`);
      const heading = text('div', '', 'recommendation-card-heading');
      heading.append(text('h2',item.name), text('p',price,'dish-price'));
      card.append(heading);
      if (item.description) card.append(text('p',item.description,'recommendation-description'));
      card.append(text('p', item.budget_status === 'within_budget' ? 'Within saved budget' : item.budget_status === 'not_set' ? 'No budget set' : 'Budget cannot be verified', 'row-tag'));
      const why = text('section', '', 'recommendation-why');
      why.append(text('h3', 'Why this fits'), matchReasons(item));
      card.append(why);
      const priceNote = envelope.menu.items.find(dish => dish.id === item.item_id).price_note;
      const menuDetails = text('details', '', 'recommendation-menu-details');
      menuDetails.append(text('summary', 'Menu details'));
      if (item.evidence !== item.description && item.evidence !== item.name) menuDetails.append(text('blockquote',item.evidence));
      if (priceNote) menuDetails.append(text('p', `Menu note: ${priceNote}`, 'muted'));
      for (const caution of new Set(item.cautions)) {
        if (sharedRecommendationNotices.has(caution) || caution === `Menu price note: ${priceNote}` || caution === `Listed price note: ${priceNote}`) continue;
        const budgetOrPrice = caution.startsWith('Budget cannot be verified:') || caution === 'Listed price is unknown; confirm with staff.' || caution === 'Menu currency is unknown; confirm with staff.';
        (budgetOrPrice ? menuDetails : card).append(text('p',caution,'safety'));
      }
      if (menuDetails.children.length > 1) card.append(menuDetails);
      if (app.health?.features?.preference_learning === true) {
        const ordered = text('button', 'I ordered this', 'secondary');
        ordered.type = 'button'; ordered.dataset.personalizationControl = '';
        ordered.disabled = app.busy;
        const reviewedRevision = envelope.menu_revision;
        ordered.addEventListener('click', () => {
          if (!app.busy) window.dispatchEvent(new CustomEvent('forkcast:review-dish', {detail:{item_id:item.item_id,menu_revision:reviewedRevision}}));
        });
        card.append(ordered);
      }
      target.append(card);
    });
    if (recs.excluded.length) { const box = text('details','','recommendation-meta'); box.append(text('summary',`Not suggested (${recs.excluded.length})`)); recs.excluded.forEach(x => box.append(text('p', `${x.name}: ${x.reason}`))); target.append(box); }
    for (const warning of new Set(recs.warnings)) if (!sharedRecommendationNotices.has(warning)) target.append(text('p',warning,'safety recommendation-meta'));
  }
  function validateEnvelope(value) {
    const string = x => typeof x === 'string';
    const strings = x => Array.isArray(x) && x.every(string);
    const price = x => x === null || (typeof x === 'number' && Number.isFinite(x) && x >= 0);
    const currency = x => x === null || (string(x) && /^[A-Z]{3}$/.test(x));
    if (!value || !Number.isSafeInteger(value.menu_revision) || value.menu_revision < 0 || !Number.isSafeInteger(value.state_revision) || value.state_revision < 0 || typeof value.context_changed !== 'boolean' || !('menu' in value) || !('recommendations' in value)) return false;
    const menu = value.menu;
    if (menu !== null && (!menu || !string(menu.restaurant_name) || !currency(menu.currency) || typeof menu.reviewed !== 'boolean' || !['photo','manual','website'].includes(menu.source) || !strings(menu.warnings) || !Array.isArray(menu.items) || !menu.items.length || menu.items.length > 500 || menu.items.some(x => !x || !string(x.id) || !x.id || !string(x.name) || !x.name.trim() || !string(x.description) || !price(x.price) || !string(x.price_note) || (x.category !== undefined && x.category !== null && !string(x.category))) || new Set(menu.items.map(x => x.id)).size !== menu.items.length)) return false;
    if (menu?.source === 'website' && (!safeSourceUrl(menu.source_url) || !safeSourceUrl(menu.source_requested_url) || !['html','pdf','image','text'].includes(menu.source_type) || typeof menu.source_discovered !== 'boolean')) return false;
    const recs = value.recommendations;
    if (recs === null) return true;
    if (!menu?.reviewed || !recs || !Array.isArray(recs.items) || recs.items.length > 3 || !string(recs.message) || !strings(recs.warnings) || !Array.isArray(recs.excluded) || recs.excluded.some(x => !x || !string(x.item_id) || !string(x.name) || !string(x.reason))) return false;
    if (new Set(recs.items.map(x => x?.item_id)).size !== recs.items.length) return false;
    return recs.items.every(x => {
      const dish = menu.items.find(d => d.id === x?.item_id);
      return dish && x.name === dish.name && x.description === dish.description && x.price === dish.price && x.currency === menu.currency && string(x.reason) && string(x.evidence) && x.evidence.length > 0 && (dish.name.includes(x.evidence) || dish.description.includes(x.evidence)) && ['within_budget','unknown','not_set'].includes(x.budget_status) && strings(x.cautions);
    });
  }
  const savedReviewedKey = 'forkcast.savedReviewedMenus.v1';
  function savedReviewedMenus() {
    try {
      const value = JSON.parse(localStorage.getItem(savedReviewedKey) || '[]');
      return Array.isArray(value) ? value.filter(item => item && item.id && item.menu?.reviewed && Array.isArray(item.menu.items)) : [];
    } catch { return []; }
  }
  function renderSavedReviewedMenus() {
    const details = $('saved-reviewed-details');
    const list = $('saved-reviewed-list');
    if (!details || !list) return;
    const menus = savedReviewedMenus();
    window.savedReviewedMenuCount = menus.length;
    details.hidden = !menus.length;
    list.replaceChildren();
    menus.forEach(snapshot => {
      const item = document.createElement('li');
      item.className = 'saved-reviewed-entry';
      const label = text('strong', `${snapshot.menu.restaurant_name || 'Reviewed menu'} · ${snapshot.menu.items.length} dishes · ${snapshot.menu.source}`);
      const open = text('button', 'Open full menu', 'text-button');
      open.type = 'button';
      open.dataset.openSavedMenu = snapshot.id;
      item.append(label, open);
      list.append(item);
    });
    window.renderMenuLink?.({restoreInput:false});
  }
  function saveReviewedMenuSnapshot(menu) {
    if (!menu?.reviewed) return;
    const snapshot = {id: `${Date.now()}-${Math.random().toString(36).slice(2,8)}`, menu: JSON.parse(JSON.stringify(menu))};
    const menus = [snapshot, ...savedReviewedMenus()].slice(0, 20);
    try { localStorage.setItem(savedReviewedKey, JSON.stringify(menus)); } catch { return; }
    renderSavedReviewedMenus();
  }
  function restoreSavedMenu(id) {
    const snapshot = savedReviewedMenus().find(item => item.id === id);
    if (!snapshot) return;
    envelope = {...envelope, menu: snapshot.menu, recommendations:null, context_changed:false};
    dirty = true;
    manualReplacement = false;
    editor(snapshot.menu);
    changed();
    $('menu-editor').hidden = false;
    $('menu-editor').scrollIntoView({block:'start', behavior:matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'});
  }
  function updateSavedReviewedMenu(menu) {
    renderSavedReviewedMenus();
  }
  function accept(value, replaceEditor = true) {
    if (!validateEnvelope(value)) throw new Error('The server returned an invalid menu response. Your previous work is still here; retry.');
    envelope = value;
    updateSavedReviewedMenu(value.menu);
    if (replaceEditor) { dirty = false; manualReplacement = false; editor(value.menu); }
    renderResults();
    if (value.context_changed) $('recommendation-status').textContent = 'Saved preferences or craving changed. Regenerate recommendations.';
    update();
  }
  async function request(path, method = 'GET', body, revisions = true) {
    const controller = new AbortController();
    if (followingJob || path.includes('/import-jobs')) jobRequests.add(controller);
    const timer = setTimeout(() => controller.abort(), path.includes('/import-jobs') && method === 'GET' ? 10000 : path === '/api/menu/import' ? 125000 : 100000);
    try {
      const identity = window.ForkCastAuth?.session?.workspace_nonce;
      const response = await fetch(path, { method, credentials:'same-origin', cache:'no-store', signal:controller.signal, headers:{...(body ? {'Content-Type':'application/json','X-ForkCast-Request':'1'} : {}), ...window.ForkCastAuth?.headers()}, ...(body ? { body:JSON.stringify({...body, ...(revisions ? {menu_revision:envelope.menu_revision, state_revision:app.revision} : {})}) } : {}) });
      window.ForkCastAuth?.assertWorkspace?.(identity);
      window.ForkCastAuth?.requireReload?.(response.status);
      if (!response.ok && response.status === 404) { const error = new Error('Menu reading is unavailable on this server.'); error.status = 404; throw error; }
      const importStart = method === 'POST' && (path === '/api/menu/import' ||
        (path === '/api/menu/import-jobs' && [502,503,422].includes(response.status)));
      if (!response.ok && importStart && response.status !== 409) {
        const explanation = {
          422: 'No readable menu was found at this link. Try a direct menu URL',
          413: 'This website menu is too large to read',
          504: 'Menu reading timed out. Try again or use a direct menu URL',
          502: 'The website or menu-reading service is unavailable or returned an unusable response',
          503: 'Menu reading is temporarily unavailable',
          429: 'Menu reading is busy. Wait before trying again'
        }[response.status] || 'This menu link could not be read';
        const error = new Error(`${explanation}. Upload a menu photo or enter dishes manually instead. Your previous work and link are still here.`);
        error.status = response.status;
        throw error;
      }
      if (!response.ok && path === '/api/recommendations' && response.status !== 409) {
        // Static public copy only: upstream details can contain private provider data.
        const explanation = {
          504: 'The AI service did not respond in time',
          503: 'The AI service is currently unavailable',
          502: 'The AI service returned an invalid or unusable answer',
          429: 'Recommendation request is busy. Wait before trying again',
          422: 'Could not generate recommendations from these saved details'
        }[response.status];
        if (explanation) {
          const error = new Error(`${explanation}. Your previous work is still here; retry when you are ready.`);
          error.status = response.status;
          throw error;
        }
      }
      if (!response.ok) {
        const error = new Error(response.status === 409 ? 'Data changed in another tab. Reload before saving; your current input is still here.' : response.status === 422 && path === '/api/menu/import-upload' ? 'This PDF has no selectable text. It is a scanned PDF; use the photo option for its pages or upload a text-based PDF.' : response.status === 422 ? 'Could not use these details. Check the photo or menu fields and retry.' : 'The AI or server request failed. Your previous work is still here; retry.');
        error.status = response.status;
        throw error;
      }
      const value = await response.json();
      window.ForkCastAuth?.assertWorkspace?.(identity);
      return value;
    } catch (error) { if (error.name === 'AbortError') throw new Error('Request timed out. Your previous work is still here; retry.'); if (error instanceof SyntaxError) throw new Error('The server returned an invalid response. Your previous work is still here; retry.'); throw error; }
    finally { clearTimeout(timer); jobRequests.delete(controller); }
  }
  function paintProgress(kind, completed, total, label, note, state = 'running', unit = 'steps') {
    const menu = kind === 'menu';
    const box = $(menu ? 'menu-progress' : 'recommendation-loading');
    const bar = $(menu ? 'menu-progress-bar' : 'recommendation-progress');
    const counter = $(menu ? 'menu-progress-percent' : 'recommendation-progress-count');
    const done = Math.max(0, Math.min(completed, total));
    box.hidden = false; box.dataset.state = state;
    bar.max = total; bar.value = done;
    bar.setAttribute('aria-valuetext', `${done} of ${total} ${unit === 'parts' ? 'menu parts read' : 'steps completed'}`);
    $(menu ? 'menu-progress-label' : 'recommendation-progress-label').textContent = label;
    $(menu ? 'menu-progress-note' : 'recommendation-progress-note').textContent = note;
    counter.textContent = unit === 'parts' ? `${Math.round(done / total * 100)}% of parts read` : state === 'complete' ? 'Complete' : `Step ${Math.min(done + 1, total)} of ${total}`;
  }
  let recommendationProgress = null;
  function stopRecommendationProgress(version, complete = false) {
    if (!recommendationProgress || recommendationProgress.version !== version) return;
    clearInterval(recommendationProgress.timer);
    if (complete) {
      recommendationProgress.timer = null;
      paintProgress('recommendation', 3, 3, 'Recommendations ready', 'Your recommendations are ready.', 'complete');
      return;
    }
    recommendationProgress = null;
    $('recommendation-loading').hidden = true;
    $('recommendation-progress').value = 0;
    $('recommendation-elapsed').textContent = 'Elapsed: 0 seconds';
  }
  function startRecommendationProgress(version) {
    stopRecommendationProgress(recommendationProgress?.version);
    const started = performance.now();
    $('recommendation-status').textContent = 'Generating recommendations… Your saved menu and previous results remain here.';
    paintProgress('recommendation', 1, 3, 'Generating recommendations', 'Finding dishes that fit your preferences.');
    $('recommendation-elapsed').textContent = 'Elapsed: 0 seconds';
    const timer = setInterval(() => {
      const seconds = Math.floor((performance.now() - started) / 1000);
      $('recommendation-elapsed').textContent = `Elapsed: ${seconds} ${seconds === 1 ? 'second' : 'seconds'}`;
    }, 1000);
    recommendationProgress = { version, timer };
  }
  async function operate(path, method, body, status) {
    if (app.busy) return;
    const ranking = path === '/api/recommendations' && method === 'POST';
    const reviewing = path === '/api/menu' && method === 'PUT';
    if (!ranking) stopRecommendationProgress(recommendationProgress?.version);
    const version = ++epoch;
    let completed = false;
    try {
      await app.withServerOperation(async () => {
        message(status);
        if (reviewing) menuActionStatus(status);
        if (ranking) startRecommendationProgress(version);
        const result = await request(path, method, body);
        if (version !== epoch) return;
        if (ranking) paintProgress('recommendation', 2, 3, 'Generating recommendations', 'Preparing your results.');
        accept(result);
        if (reviewing) saveReviewedMenuSnapshot(result.menu);
        completed = true;
        message('Menu workspace saved.');
        if (reviewing) menuActionStatus('Reviewed menu saved.');
      });
    } catch (error) { if (version === epoch) { message(error.message); if (reviewing) menuActionStatus(error.message); $('recommendation-status').textContent = error.message; } }
    finally { stopRecommendationProgress(version, completed && version === epoch); }
    update();
    if (ranking && completed && version === epoch && location.hash === '#picks') {
      const heading = $('recommendation-results-title');
      heading.focus({preventScroll:true});
      heading.scrollIntoView({block:'start'});
    }
  }
  async function preparePhoto(file) {
    if (!['image/jpeg','image/png','image/webp'].includes(file.type) || file.size > 10 * 1024 * 1024) throw new Error('Choose a JPEG, PNG, or WebP image up to 10 MB.');
    const url = URL.createObjectURL(file);
    try {
      const image = new Image(); image.src = url;
      try { await image.decode(); } catch { throw new Error('This image could not be opened. Choose another photo.'); }
      if (!image.naturalWidth || !image.naturalHeight || image.naturalWidth * image.naturalHeight > 40000000) throw new Error('Choose a photo with no more than 40 megapixels.');
      const ratio = Math.min(1,2400 / Math.max(image.naturalWidth,image.naturalHeight));
      const canvas = document.createElement('canvas');
      canvas.width = Math.max(1,Math.round(image.naturalWidth * ratio)); canvas.height = Math.max(1,Math.round(image.naturalHeight * ratio));
      const ctx = canvas.getContext('2d');
      if (!ctx) throw new Error('Photo preparation is unavailable. Enter the menu manually instead.');
      ctx.fillStyle = '#fff'; ctx.fillRect(0,0,canvas.width,canvas.height); ctx.drawImage(image,0,0,canvas.width,canvas.height);
      for (const quality of [0.85,0.7,0.55]) {
        const data = canvas.toDataURL('image/jpeg',quality);
        if (data.startsWith('data:image/jpeg;base64,') && data.length < 4000000) return data;
      }
      throw new Error('This photo is still too large to analyze. Choose a smaller image.');
    } finally { URL.revokeObjectURL(url); }
  }
  function importMessage(value) { message(value); $('menu-import-status').textContent = value; }
  let currentJob = null;
  let followingJob = false;
  let menuProgress = null;
  function startMenuProgress(version, note, kind = 'photo', reveal = false) {
    stopRecommendationProgress(recommendationProgress?.version);
    $('menu-job-details').replaceChildren();
    menuProgress = {version, kind, done: 0, finished: false, note};
    updateProgress();
    if (reveal) $('menu-progress').scrollIntoView({block:'nearest'});
  }
  function advanceMenuProgress(version, done, note) {
    if (menuProgress?.version !== version || version !== epoch) return;
    Object.assign(menuProgress, {done, note});
    updateProgress();
  }
  function finishMenuProgress(version, success = false) {
    if (!menuProgress || menuProgress.version !== version) return;
    if (success && version === epoch) {
      Object.assign(menuProgress, {done: 3, finished: true, note: 'Check the dishes, then save your menu.'});
      updateProgress();
    } else {
      menuProgress = null;
      $('menu-progress').hidden = true;
      $('menu-progress-bar').value = 0;
    }
  }
  let cancellingJob = false;
  let reconnectingJob = false;
  let wakePoll = null;
  function pausePoll(milliseconds) {
    return new Promise(resolve => {
      const timer = setTimeout(finish, milliseconds);
      function finish() { clearTimeout(timer); if (wakePoll === finish) wakePoll = null; resolve(); }
      wakePoll = finish;
    });
  }
  async function readJob(path, version) {
    while (version === epoch) {
      try {
        const result = await request(path);
        if (!result || !(result.job === null || validJob(result.job))) throw new Error('Invalid import status response.');
        reconnectingJob = false; jobControls();
        return result;
      } catch(error) {
        if (version !== epoch) return;
        if ([401,403,409].includes(error.status)) throw error;
        if (error.status === 404) return {job:null};
        reconnectingJob = true;
        importMessage('Import status is unavailable. The import may still be running; conflicting changes remain locked. Checking again in 2 seconds, or choose Check import status. No new AI request will be started.');
        jobControls();
        await pausePoll(2000);
      }
    }
  }
  $('check-import').addEventListener('click', () => { wakePoll?.(); });
  const terminalJobs = new Set(['complete','partial','failed','cancelled','interrupted']);
  function jobControls() {
    $('check-import').hidden = !reconnectingJob;
    $('check-import').disabled = !reconnectingJob;
    const active = followingJob && currentJob && !terminalJobs.has(currentJob.status);
    $('cancel-import').hidden = !active;
    $('cancel-import').disabled = !active || cancellingJob || currentJob.cancel_requested;
    $('retry-import').hidden = !currentJob || !['partial','failed','cancelled','interrupted'].includes(currentJob.status);
    $('retry-import').disabled = app.busy || !loaded;
  }
  function jobErrorText(error) {
    return typeof error === 'string' ? error : `${error.batch_id}${error.page ? ' · page ' + error.page : ''}: ${error.detail}`;
  }
  function jobMessage(job) {
    const labels = {
      queued: 'Opening your menu…', running: 'Reading your menu…', cancelling: 'Stopping menu reading…',
      complete: 'Menu read from link.',
      partial: job.committed ? 'Menu read from link. Some dishes may be missing.' : 'Some parts could not be read. Your saved menu is unchanged.',
      failed: 'This menu could not be read. Your saved menu is unchanged. Try a photo or enter dishes yourself.',
      cancelled: 'Menu reading cancelled. Your saved menu is unchanged.',
      interrupted: 'Menu reading was interrupted. Retry when you’re ready.'
    };
    const failureLabels = {
      source_unreadable: 'No readable dishes were found at this link. The menu may be shown as images or require JavaScript. Try a direct menu document or photo; your saved menu is unchanged.',
      website_unavailable: 'The restaurant website could not be accessed. Try a direct public menu link or upload a menu photo. Your saved menu is unchanged.',
      menu_service_busy: 'The menu-reading AI service is busy. Try again later; your saved menu is unchanged.',
      menu_service_unavailable: 'The menu-reading AI service is unavailable or not configured. Check the server settings; your saved menu is unchanged.',
      menu_service_timeout: 'The menu-reading AI service took too long to respond. Try again later; your saved menu is unchanged.',
      menu_service_rejected: 'The menu-reading AI service rejected the request. Check server access or try again later; your saved menu is unchanged.',
      menu_service_invalid: 'The menu-reading AI service could not return a usable menu. Your saved menu is unchanged.'
    };
    const knownFailure = job.status === 'failed' && typeof job.failure_code === 'string' && Object.hasOwn(failureLabels, job.failure_code);
    importMessage(knownFailure ? failureLabels[job.failure_code] : labels[job.status]);
    const target = $('menu-job-details');
    const open = target.querySelector('details')?.open || false;
    const facts = [];
    if (job.total_batches > 0) facts.push(`${job.completed_batches}/${job.total_batches} batches completed · ${job.failed_batches} failed batches`);
    if (job.total_pages > 0) facts.push(`${job.processed_pages}/${job.total_pages} pages processed`);
    facts.push(...job.errors.map(jobErrorText));
    target.replaceChildren();
    if (facts.length) { const details = menuDetails('Import details', facts); details.open = open; target.append(details); }
    updateProgress();
  }
  function validJob(job) {
    return job && typeof job.id === 'string' && /^[A-Za-z0-9_-]+$/.test(job.id) && ['queued','running','cancelling',...terminalJobs].includes(job.status)
      && typeof job.phase === 'string' && typeof job.committed === 'boolean' && typeof job.cancel_requested === 'boolean'
      && ['total_batches','completed_batches','failed_batches','total_pages','processed_pages','item_count'].every(key => Number.isSafeInteger(job[key]) && job[key] >= 0)
      && Array.isArray(job.errors) && job.errors.every(error => typeof error === 'string' || (error && typeof error.batch_id === 'string' && typeof error.detail === 'string' && (error.page === undefined || (Number.isSafeInteger(error.page) && error.page > 0))));
  }
  async function followJob(job,version,replaceDirty = false) {
    if (!validJob(job)) throw new Error('The server returned an invalid import job. Your previous work is still here.');
    if (menuProgress?.version !== version) startMenuProgress(version, 'Opening your menu link.', 'link');
    currentJob = job;
    for (;;) {
      if(version !== epoch) return;
      jobMessage(currentJob);jobControls();
      if(terminalJobs.has(currentJob.status)) break;
      await pausePoll(750);
      if (version !== epoch) return;
      const result = await readJob(`/api/menu/import-jobs/${encodeURIComponent(currentJob.id)}`,version);
      if (version !== epoch) return;
      if (!result?.job) {currentJob=null;importMessage('This import job is no longer available. It cannot be retried. Your previous work is unchanged; choose Read explicitly to start a new import.');return;}
      currentJob = result.job;
    }
    if(['complete','partial'].includes(currentJob.status) && currentJob.committed === true) {
      const value = await request('/api/menu');
      if(version !== epoch) return;
      if(!validateEnvelope(value) || value.menu?.source !== 'website' || value.menu.reviewed !== false || value.recommendations !== null) throw new Error('Invalid imported menu. Reload to inspect the saved workspace.');
      if (dirty && !replaceDirty) {
        importMessage('Import finished on the server. Unsaved editor changes were kept with their original revision. Copy any changes you need, then reload to review the imported menu.');
        return;
      }
      accept(value);
      importMessage('Menu read from link. Check the dishes, then save your menu.');
      return true;
    }
  }
  async function runImport(start) {
    const version = ++epoch; followingJob = true;
    currentJob = null;
    startMenuProgress(version, 'Opening your menu link.', 'link', true);
    let imported = false;
    try {
      imported = await app.withServerOperation(async () => {
        importMessage('Starting menu reading… Large menus may take several minutes.');
        let result;
        try { result = await start(); }
        catch(error) {
          if (error.legacyImport || error.status) throw error;
          importMessage('The start response was lost. Checking the existing import without starting another…');
          result = await readJob('/api/menu/import-jobs/latest',version);
          if(version !== epoch)return;
          if (!result?.job) throw new Error('No active import was found. Your previous work is unchanged. Choose Read explicitly to try again.');
        }
        if(version !== epoch) return;
        if(result?.menu !== undefined) { // Explicit older-backend fallback, no simulated progress.
          if(!validateEnvelope(result) || result.menu?.source !== 'website' || result.menu.reviewed !== false || result.recommendations !== null) throw new Error('Invalid imported menu response. Your previous work is still here.');
          advanceMenuProgress(version, 2, 'Preparing your menu for review.');
          accept(result);importMessage('Menu read from link. Check the dishes, then save your menu.');return true;
        }
        if (!validJob(result?.job)) {
          importMessage('The start response could not be read. Checking the existing import without starting another…');
          result = await readJob('/api/menu/import-jobs/latest',version);
          if (version !== epoch) return;
          if (!result?.job) throw new Error('No active import was found. Your previous work is unchanged. Choose Read explicitly to try again.');
        }
        return followJob(result.job,version,true);
      });
      if(imported && version === epoch) {$('restaurant-name').focus({preventScroll:true});$('menu-editor').scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'});}
    } catch(error) {if(version === epoch) importMessage(friendlyImportError(error));}
    finally {
      if (!menuProgress || menuProgress.version === version) { followingJob=false; reconnectingJob=false; }
      finishMenuProgress(version, Boolean(imported));
      update();jobControls();
    }
  }
  async function importMenu(url) {
    if (app.busy || !app.ready || app.mode !== 'server' || !loaded || followingJob) return;
    if (!safeSourceUrl(url)) { importMessage('Enter a valid public http:// or https:// menu URL without credentials or control characters.'); return; }
    if ((envelope.menu || dirty) && !confirm('Replace the existing menu with this website menu? Only a successful import replaces saved work. Unsaved editor changes will be replaced.')) return;
    currentJob=null;
    await runImport(async () => {
      try {return await request('/api/menu/import-jobs','POST',{url});}
      catch(error) {
        if(error.status !== 404)throw error;
        try {return await request('/api/menu/import','POST',{url});}
        catch(legacyError) {legacyError.legacyImport=true;throw legacyError;}
      }
    });
  }
  $('cancel-import').addEventListener('click',async () => {
    if(!followingJob || !currentJob || terminalJobs.has(currentJob.status) || cancellingJob) return;
    const version = epoch;
    cancellingJob=true;jobControls();
    try {await request(`/api/menu/import-jobs/${encodeURIComponent(currentJob.id)}/cancel`,'POST',{},false);}
    catch(error){
      if (version !== epoch) return;
      if (error.status === 404) {
        epoch++; currentJob=null; reconnectingJob=false; wakePoll?.();
        for (const controller of jobRequests) controller.abort();
        importMessage('This import job is no longer available and cannot be retried. Your previous work is unchanged. Choose Read explicitly to start a new import.');
      } else importMessage(error.message);
    }
    finally{cancellingJob=false;jobControls();}
  });
  $('retry-import').addEventListener('click',() => {
    if(app.busy || followingJob || !currentJob)return;
    if((envelope.menu || dirty) && !confirm('Retry failed or unfinished batches? A successful import replaces this menu and unsaved edits.'))return;
    const id=currentJob.id;
    void runImport(async () => {
      try {return await request(`/api/menu/import-jobs/${encodeURIComponent(id)}/retry`,'POST',{});}
      catch(error) {
        if (error.status === 404) {currentJob=null;error.message='This import job is no longer available and cannot be retried. Choose Read explicitly to start a new import. Your previous work is unchanged.';}
        throw error;
      }
    });
  });
  function friendlyImportError(error) {
    if (error && error.status === 422 && /readable menu/i.test(error.message || ''))
      return 'This does not look like a readable menu. Try a clearer menu photo, a restaurant link, or enter the dishes manually.';
    return error.message;
  }
  $('import-menu').addEventListener('click', () => {
    if ($('pdf-file').files[0]) $('read-pdf').click();
    else if ($('menu-file').files[0]) $('analyze-menu').click();
    else if ($('menu-url').value.trim()) void importMenu($('menu-url').value.trim());
    else message('Choose a menu photo, PDF, or restaurant link first.');
  });
  $('menu-url').addEventListener('input', () => {
    if ($('menu-url').value.trim()) {
      if (!$('menu-preview').hidden) $('remove-photo').click();
      $('menu-file').value = '';
      $('pdf-file').value = '';
    }
    update();
  });
  $('saved-menu-list').addEventListener('click', event => {
    const button = event.target.closest('button[data-read-menu-url]');
    if (!button || button.disabled || !app.menuLinks.includes(button.dataset.readMenuUrl)) return;
    void importMenu(button.dataset.readMenuUrl);
  });
  async function preparePdf(file) {
    if (file.type !== 'application/pdf' || file.size > 10 * 1024 * 1024) throw new Error('Choose a text-based PDF menu up to 10 MB.');
    const bytes = new Uint8Array(await file.arrayBuffer());
    let binary = '';
    for (let index = 0; index < bytes.length; index += 0x8000) binary += String.fromCharCode(...bytes.subarray(index, index + 0x8000));
    const file_data = `data:application/pdf;base64,${btoa(binary)}`;
    return { filename: file.name, file_data };
  }
  $('analyze-menu').addEventListener('click', async () => {
    if (app.busy || !$('menu-file').files.length) return;
    if ((envelope.menu || dirty) && !confirm('Replace the existing menu with this photo? Only a successful analysis replaces saved work. Unsaved editor changes will be replaced.')) return;
    const files = [...$('menu-file').files];
    const version = ++epoch;
    startMenuProgress(version, 'Preparing your photo.', 'photo', true);
    let completed = false;
    try {
      await app.withServerOperation(async () => {
        message('Preparing photo and analyzing with AI…');
        const image_data = [];
        for (const file of files) image_data.push(await preparePhoto(file));
        if (version !== epoch) return;
        advanceMenuProgress(version, 1, 'Reading the dishes in your photo.');
        const result = await request('/api/menu/extract','POST',{image_data});
        if (version !== epoch) return;
        advanceMenuProgress(version, 2, 'Preparing your menu for review.');
        accept(result);
        completed = true;
        message('Photo read. Check the dishes, then save your menu.');
      });
    } catch (error) { if (version === epoch) message(friendlyImportError(error)); }
    finally { finishMenuProgress(version, completed); }
    update();
  });
  $('read-pdf').addEventListener('click', async () => {
    if (app.busy || !$('pdf-file').files[0]) return;
    if ((envelope.menu || dirty) && !confirm('Replace the existing menu with this PDF? Only a successful read replaces saved work.')) return;
    const version = ++epoch;
    startMenuProgress(version, 'Preparing your PDF.', 'pdf', true);
    let completed = false;
    try {
      await app.withServerOperation(async () => {
        message('Reading uploaded PDF…');
        const payload = await preparePdf($('pdf-file').files[0]);
        if (version !== epoch) return;
        advanceMenuProgress(version, 1, 'Reading the dishes in your PDF.');
        const result = await request('/api/menu/import-upload', 'POST', payload);
        if (version !== epoch) return;
        advanceMenuProgress(version, 2, 'Preparing your menu for review.');
        accept(result);
        completed = true;
        message('PDF read. Check the dishes, then save your menu.');
      });
    } catch (error) { if (version === epoch) message(friendlyImportError(error)); }
    finally { finishMenuProgress(version, completed); }
    update();
  });
  $('menu-preview').addEventListener('load', () => setTimeout(update,0));
  $('menu-preview').addEventListener('error', () => setTimeout(update,0));
  $('menu-file').addEventListener('change', () => {
    const file = $('menu-file').files[0];
    if (file) {
      $('pdf-file').value = '';
      $('menu-url').value = '';
    }
    if (!file) { message(''); update(); return; }
    message('Photo selected. Choose Upload menu to read it.');
    update();
  });
  $('remove-photo').addEventListener('click', update);
  $('pdf-file').addEventListener('change', () => {
    const file = $('pdf-file').files[0];
    if (file) {
      if (!$('menu-preview').hidden) $('remove-photo').click();
      $('menu-file').value = '';
      $('menu-url').value = '';
    }
    if (!file) { message(''); update(); return; }
    if (file.type !== 'application/pdf' || file.size > 10 * 1024 * 1024) {
      message('Choose a text-based PDF menu up to 10 MB.');
      $('pdf-file').value = '';
      update();
      return;
    }
    message(`${file.name} selected. Choose Upload menu to read it.`);
    update();
  });
  $('saved-reviewed-list').addEventListener('click', event => {
    const button = event.target.closest('button[data-open-saved-menu]');
    if (button) restoreSavedMenu(button.dataset.openSavedMenu);
  });
  $('manual-menu').addEventListener('click', () => {
    if (app.busy || !loaded) return;
    if (envelope.menu && !confirm('Replace the current menu editor? Your saved menu is unchanged until you save.')) return;
    manualReplacement = true;
    editor({restaurant_name:'',currency:null,items:[{}],reviewed:false,source:'manual',warnings:[]});
    expanded = catalog.keys().next().value;renderCatalog();changed();$('menu-dishes').querySelector('[data-field=name]').focus();
  });
  $('clear-menu').addEventListener('click', async () => {
    if (app.busy || !confirm('Clear this workspace’s menu and recommendations? Saved profile, craving, and any account are kept.')) return;
    await operate('/api/menu','DELETE',{},'Clearing menu…');
  });
  $('add-dish').addEventListener('click', () => {
    if (app.busy || catalog.size >= 500) return;
    const item = itemCopy({}); catalog.set(item.id,item); expanded = item.id;
    $('catalog-search').value='';$('catalog-category').value='';$('catalog-unknown').checked=false;
    page=Math.floor((catalog.size-1)/pageSize);changed();renderCatalog();$('menu-dishes').querySelector('[data-field=name]').focus();
  });
  for (const id of ['catalog-search','catalog-category','catalog-unknown']) $(id).addEventListener('input',() => {page=0;expanded=null;renderCatalog();});
  $('catalog-prev').addEventListener('click',() => {page--;expanded=null;renderCatalog();});
  $('catalog-next').addEventListener('click',() => {page++;expanded=null;renderCatalog();});
  $('menu-editor').addEventListener('input', event => { if (!event.target.closest('.catalog-filters')) changed(); });
  $('menu-editor').addEventListener('submit', event => { event.preventDefault(); if (app.busy) return; try { const menu = readMenu(); void operate('/api/menu','PUT',{menu, ...(manualReplacement ? {manual_replacement:true} : {})},'Saving reviewed menu…'); } catch (error) { message(error.message); menuActionStatus(error.message); } });
  $('generate-recommendations').addEventListener('click', () => { if (!dirty && envelope.menu?.reviewed) void operate('/api/recommendations','POST',{},'Generating recommendations…'); });
  $('retry-menu').addEventListener('click', () => { if (!app.busy) void refresh(); });
  window.addEventListener('forkcast:lock', update);
  window.addEventListener('forkcast:cleared', () => { stopRecommendationProgress(recommendationProgress?.version); finishMenuProgress(menuProgress?.version); $('menu-job-details').replaceChildren(); epoch++; wakePoll?.(); for (const controller of jobRequests) controller.abort(); jobRequests.clear(); currentJob = null; followingJob = false; cancellingJob = false; reconnectingJob = false; envelope = {menu_revision:0,menu:null,recommendations:null}; dirty = false; manualReplacement = false; $('pdf-file').value = ''; editor(null); renderResults(); $('menu-import-status').textContent = ''; message('Menu and recommendations cleared.'); void refresh(); });
  async function refresh() {
    if (app.mode !== 'server') return;
    const version = epoch;
    try {
      const value = await request('/api/menu');
      if (version !== epoch || value.menu_revision < envelope.menu_revision || value.state_revision < app.revision) return;
      if (value.state_revision !== app.revision || (dirty && value.menu_revision !== envelope.menu_revision)) throw new Error('Data changed in another tab. Reload before saving; your current input is still here.');
      const replaceEditor = !dirty && (!loaded || value.menu_revision !== envelope.menu_revision);
      loaded = true; accept(value, replaceEditor);
    }
    catch (error) { message(error.message); }
    update();
  }
  window.addEventListener('forkcast:saved', () => {
    const key = JSON.stringify(app.context);
    if (contextKey && key !== contextKey) { stopRecommendationProgress(recommendationProgress?.version); epoch++; envelope.recommendations = null; renderResults(); $('recommendation-status').textContent = 'Saved preferences or craving changed. Regenerate recommendations.'; }
    contextKey = key;
    void refresh();
  });
  async function resumeImport() {
    if(app.busy || followingJob) return;
    const version = epoch;
    let imported = false;
    try {
      await app.withServerOperation(async () => {
        let result;
        result = await readJob('/api/menu/import-jobs/active',version);
        if(version !== epoch || !result.job) return;
        currentJob=result.job;
        if (['failed','cancelled','interrupted'].includes(currentJob.status)) {
          currentJob=null;
          jobControls();
          return;
        }
        if (terminalJobs.has(currentJob.status) && Number.isSafeInteger(currentJob.menu_revision) && currentJob.menu_revision <= envelope.menu_revision) {
          jobMessage(currentJob);jobControls();
          return; // Already loaded this publication or a newer review/result.
        }
        followingJob=true;
        imported = await followJob(result.job,version);
      });
    } catch(error) {if(version === epoch) importMessage(error.message);}
    finally {
      if (!menuProgress || menuProgress.version === version) { followingJob=false; reconnectingJob=false; }
      finishMenuProgress(version, Boolean(imported));
      update();
    }
  }
  app.readinessPromise.then(async () => {
    contextKey = JSON.stringify(app.context);
    if (app.mode === 'server') {
      $('legacy-picks').hidden = true; picks.hidden = false;
      await refresh();
      // Initialization owns the shared lock before import recovery may acquire it.
      // Wait outside that lock, or resumeImport would silently skip (or deadlock).
      await window.ForkCastPersonalization?.initializationPromise;
      await resumeImport();
    }
    else message('AI actions unavailable: Python backend is not connected in this browser-only preview.');
    update();
  });
})();
