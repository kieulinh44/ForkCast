/* Same-origin identity bootstrap. The nonce is not an authentication credential. */
(function (root) {
  'use strict';
  let session = null;
  let initPromise = null;
  let stale = false;
  const reloadMessage = 'Session expired, workspace identity changed, or saved data changed in another tab. Reload to reconnect or sign in; your current input is still here. Do not retry AI actions.';
  function requireReload(status) {
    if (!session || ![401, 403, 409].includes(status)) return;
    stale = true;
    if (root.document) root.dispatchEvent(new Event('forkcast:session-stale'));
    const error = new Error(reloadMessage); error.status = status; throw error;
  }
  function assertWorkspace(nonce) {
    if (stale || (nonce && nonce !== session?.workspace_nonce)) {
      const error = new Error(reloadMessage); error.status = 409; throw error;
    }
  }
  function validate(value) {
    if (!value || typeof value.workspace_nonce !== 'string' || !value.workspace_nonce ||
        !(value.account === null || (value.account && typeof value.account.id === 'string' &&
          typeof value.account.email === 'string' && value.account.email_verified === false))) {
      throw new Error('Invalid account session. Reload before using saved data.');
    }
    return value;
  }
  function headers() { assertWorkspace(); return session ? { 'X-ForkCast-Workspace': session.workspace_nonce } : {}; }
  function bootstrap() {
    if (!initPromise) initPromise = (async () => {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 15000);
      try {
        const response = await root.fetch('/api/auth/session', { credentials: 'same-origin', cache: 'no-store', signal: controller.signal });
        if (!response.ok) throw new Error('Account session unavailable. Reload to reconnect; no saved data was loaded.');
        session = validate(await response.json());
        return session;
      } catch { throw new Error('Account session unavailable. Reload to reconnect; no saved data was loaded.'); }
      finally { clearTimeout(timer); }
    })();
    return initPromise;
  }
  root.ForkCastAuth = { bootstrap, headers, assertWorkspace, requireReload, get session() { return session; }, get initPromise() { return initPromise; } };
  if (root.document) {
    // This channel carries only an invalidation signal, never identity or drafts.
    let channel = null;
    try {
      if (root.BroadcastChannel) {
        channel = new root.BroadcastChannel('forkcast-identity');
        channel.onmessage = event => {
          if (event.data !== 'changed' || !session) return;
          try { requireReload(409); } catch { /* Keep drafts; require explicit reload. */ }
        };
      }
    } catch { /* Matching workspace headers still enforce isolation. */ }
    // A cached document must never reuse the identity or editors it left with.
    root.addEventListener('pagehide', event => {
      if (event.persisted && session) root.document.documentElement.style.visibility = 'hidden';
    });
    root.addEventListener('pageshow', event => {
      if (event.persisted && session) {
        stale = true;
        root.document.documentElement.style.visibility = 'hidden';
        root.location.reload();
      }
    });
    const $ = id => root.document.getElementById(id);
    let registration = false;
    let pending = false;
    function available() { return root.ForkCastApp?.ready && root.ForkCastApp.mode === 'server' && root.ForkCastApp.health?.features?.accounts === true && session; }
    function update() {
      const app = root.ForkCastApp;
      const enabled = available();
      const signedIn = !!session?.account;
      $('account-status').textContent = stale ? reloadMessage : enabled ? (signedIn ? `Signed in as ${session.account.email} · Email not verified` : 'Guest workspace · No account required') : app?.mode === 'local' ? 'Browser-only preview · Accounts unavailable. Guest drafts stay on this browser.' : 'Accounts unavailable until the server session is ready. Reload to reconnect.';
      $('account-toggle').textContent = signedIn ? 'Account · Signed in' : 'Account · Guest';
      $('account-form').hidden = signedIn;
      $('account-modes').hidden = signedIn;
      $('account-logout').hidden = !signedIn;
      $('account-panel').querySelectorAll('input, #account-submit, #account-logout, #account-login-mode, #account-register-mode').forEach(control => { control.disabled = !enabled || pending || app.busy || app.mealPhotoProcessing; });
    }
    function chooseMode(value) {
      registration = value;
      $('account-transfer-label').hidden = !value;
      $('account-transfer').checked = false;
      $('account-password').value = '';
      $('account-password').autocomplete = value ? 'new-password' : 'current-password';
      $('account-submit').textContent = value ? 'Create account' : 'Sign in';
      $('account-login-mode').setAttribute('aria-pressed', String(!value));
      $('account-register-mode').setAttribute('aria-pressed', String(value));
      $('account-message').textContent = '';
    }
    function close() {
      $('account-panel').hidden = true;
      $('account-toggle').setAttribute('aria-expanded', 'false');
      $('account-password').value = '';
      $('account-toggle').focus();
    }
    async function transition(action) {
      const app = root.ForkCastApp;
      if (!available() || pending || app.busy || app.mealPhotoProcessing) return;
      if (session.account && action !== 'logout') return;
      if (!root.confirm('Change workspace? Unsaved dining edits and photo previews will be discarded on success. Only saved guest work can transfer when creating a NEW account with transfer checked. Signing in never merges guest work. Continue?')) return;
      const body = action === 'logout' ? {} : { email: $('account-email').value, password: $('account-password').value, ...(action === 'register' ? { transfer_guest: $('account-transfer').checked, state_revision: app.revision } : {}) };
      pending = true;
      update();
      try {
        await app.withServerOperation(async () => {
          const controller = new AbortController();
          const timer = setTimeout(() => controller.abort(), 15000);
          try {
            const response = await root.fetch(`/api/auth/${action}`, { method: 'POST', credentials: 'same-origin', cache: 'no-store', signal: controller.signal, headers: { 'Content-Type': 'application/json', 'X-ForkCast-Request': '1', ...headers() }, body: JSON.stringify(body) });
            if (!response.ok) {
              const messages = { 401: action === 'login' ? 'Sign-in failed. Check your email and password. If your session expired, reload before signing in.' : 'Your session expired. Reload before changing accounts.', 409: action === 'register' ? 'Account could not be created. It may already exist, or guest work changed or is importing. Nothing was transferred; reload to check the workspace.' : 'Workspace identity changed in another tab. Reload before signing in or out.', 422: 'Check your email and password (15–128 characters).', 429: 'Too many attempts. Wait before trying again.' };
              throw new Error(messages[response.status] || 'Account service unavailable. Your dining input is still here.');
            }
            session = validate(await response.json());
            $('account-password').value = '';
            // Fence late reads and every write while navigation replaces the document.
            stale = true;
            root.document.documentElement.style.visibility = 'hidden';
            try { channel?.postMessage('changed'); } catch { /* Notification must not prevent the identity reload. */ }
            root.location.reload();
          } finally { clearTimeout(timer); }
        });
      } catch (error) {
        $('account-password').value = '';
        $('account-message').textContent = error.name === 'AbortError' || error instanceof TypeError || error instanceof SyntaxError ? 'Cannot confirm the account change. Reload to check your session before trying again. Your dining input is still here.' : error.message;
      } finally { pending = false; update(); }
    }
    root.addEventListener('DOMContentLoaded', () => {
      $('account-toggle').addEventListener('click', () => {
        if (!$('account-panel').hidden) { close(); return; }
        $('account-panel').hidden = false;
        $('account-toggle').setAttribute('aria-expanded', 'true');
        update();
        $('account-close').focus();
      });
      $('account-close').addEventListener('click', close);
      $('account-panel').addEventListener('keydown', event => { if (event.key === 'Escape') { event.stopPropagation(); close(); } });
      $('account-login-mode').addEventListener('click', () => chooseMode(false));
      $('account-register-mode').addEventListener('click', () => chooseMode(true));
      $('account-form').addEventListener('submit', event => { event.preventDefault(); void transition(registration ? 'register' : 'login'); });
      $('account-logout').addEventListener('click', () => { void transition('logout'); });
      root.addEventListener('forkcast:ready', update);
      root.addEventListener('forkcast:lock', update);
      root.addEventListener('forkcast:photo-state', update);
      update();
    });
  }
})(typeof window !== 'undefined' ? window : globalThis);
