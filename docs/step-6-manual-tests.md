# Step 6 — temporary HTTPS classroom demo checklist

Use only the temporary HTTPS address printed by the demo launcher. This is a separate instance/database from the normal localhost app. Use fictional accounts, sample notes and nonpersonal images. The website's HTTPS does NOT encrypt the class AI services' HTTP connections.

## Start and access

- [ ] Confirm the normal `http://127.0.0.1:8014` app still works and retains its saved work before/after demo start. Never point the tunnel at that app.
- [ ] Start demo mode using the README command. It should print an HTTPS URL and a private access-file location, not the code or course-service keys.
- [ ] Open the URL without credentials in a private browser. The shared classroom gate should challenge/deny access before any app/API content appears.
- [ ] Try an incorrect shared code. It must not reveal the app, health, saved data or private source files.
- [ ] Open the private access file locally. Enter username `demo` and the generated access code in the browser's native authentication prompt. Do not publish the code beside the URL.
- [ ] After passing the shared gate, ForkCast should show its normal interface and optional guest/account mode. The shared gate is not the same as an individual ForkCast account.
- [ ] Confirm the demo starts with its separate sample workspace, not your original saved profiles/journal/photos. Only intentionally entered demo data belongs here.

## Phone and class access

- [ ] Open the HTTPS link on an actual phone, preferably also on cellular data so it is not relying on the Mac's local Wi-Fi address. Enter the gate credentials.
- [ ] Test mobile navigation, scrolling, all screens, 320/390px layout, evidence cards and account forms. Long emails/notes should wrap without sideways scrolling.
- [ ] Test camera/gallery selection and cancellation on a real phone. Browser permission/OS behavior cannot be proven by desktop viewport tests.
- [ ] Repeat in Safari/iOS and Chrome/Android if available. A phone's localhost is not the Mac; use the temporary HTTPS URL.
- [ ] Share URL/code privately with a classmate/professor. Their independent browser should reach the same demo server, not need to install ForkCast, cloudflared or an app-store app.

## Accounts and guest separation

- [ ] Use guest mode to save a sample craving and review; reload and verify.
- [ ] Create a sample account without guest transfer. It starts with its own workspace. Create a different new account WITH explicit transfer and confirm source-linked work is preserved.
- [ ] Sign out, then sign in on a separate browser/device through the same demo URL. Account work restores; another guest/account does not see it.
- [ ] Sign out and use Back/reload. Old account editors/data must not be restored from history.
- [ ] Open two tabs as A, switch/logout in one and try an old save in the other. It must reject stale identity rather than write into a different account.
- [ ] Check cookies using desktop DevTools if comfortable: account/guest cookies should be Secure, HttpOnly and SameSite protected on the HTTPS demo; no raw session credentials in localStorage.
- [ ] Remember emails are unverified identifiers and there is no email/password recovery. Do not reuse real passwords.

## Dining functionality through the tunnel

- [ ] Save a fictional profile and craving, reload and advance through Cravings → Restaurant menu → Dish recommendations.
- [ ] Analyze `tests/fixtures/sample-menu.png` explicitly. Verify its five dishes, correct prices/currency and unknown salad price against the image. Merely choosing a photo must not invoke AI.
- [ ] Correct an extraction, save review, then Generate. Recommendations must use current-menu facts and source evidence, not invented dishes.
- [ ] Read a small readable public HTML/text PDF menu. Saving a link alone does not read it. Errors leave the previous menu/input intact.
- [ ] On a larger menu, search/page/edit multiple dishes and save; off-page edits survive. Progress and partial-source errors remain honest. Immediately after reload, also check that a typed search stays visible and filtered: an intermittent startup/search reset remains a documented risk, not a verified fix.
- [ ] Save a linked meal review with sample note `I loved lime and garlic. I disliked sweet sauce.` Save alone must not infer tastes.
- [ ] Explicitly Suggest, inspect source quotes, confirm an appropriate term and generate from another reviewed menu. Only confirmed tastes may influence current-menu ranking.
- [ ] If the class models fail/timeout, the app must show an error and keep saved work; do not interpret configured health flags as live inference success or repeatedly double-click AI.

## Limits, failures and lifecycle

- [ ] Keep the Mac plugged in, awake with lid open and online. The launcher may inhibit idle sleep, but cannot guarantee operation with the lid closed, no power or no internet.
- [ ] Run `status`: only safe status/URL/access-file information should appear, not the shared code/passwords/course keys.
- [ ] Attempt a second start in the same demo directory. It must refuse instead of replacing credentials or launching duplicate servers.
- [ ] If the chosen port is busy, it must refuse rather than kill the listener or tunnel an unrelated application.
- [ ] If cloudflared is missing, startup fails clearly with instructions and without exposing the bare app.
- [ ] Briefly interrupt networking. Honest reconnect/error behavior is expected; no guarantee of uptime. Never bypass TLS verification or change global DNS just to make a test appear green.
- [ ] Test a failed save after initial loading by switching the client offline. Drafts remain; there is no silent local-storage downgrade or automatic AI retry.
- [ ] Stop with Ctrl+C in the foreground launcher or the README `stop` command. The temporary public URL should stop reaching ForkCast, and only the demo's own processes should stop. The normal 8014 app remains available.
- [ ] Restart demo mode. Expect a NEW URL and shared code. Old URL/code must not reach the new demo. A new hostname can mean new guest cookies; sign in with a saved demo account to restore work from the same persistent demo DB.
- [ ] Browser Basic-auth credentials can be cached. Use a fresh private session to test wrong/missing gate codes; normal ForkCast Sign out does not necessarily clear the browser's shared gate credentials.
- [ ] Stop/status against a stale process record must not signal an unrelated/reused PID.

## Clearing — do last

- [ ] Cancel then accept Clear meal history. Only the active demo guest/account reviews and derived tastes disappear.
- [ ] Clear saved data for a disposable demo account; its account remains registered, other users remain intact, and deletion survives a restart/sign-in.
- [ ] Verify none of these actions modifies the normal localhost application's database or its private backup files.
- [ ] Do not delete/overwrite the demo directory casually if accounts/work should persist. It is local data, not a cloud database; back it up privately if necessary.

## Limitations to explain during the presentation

- No paid hosting, domain or Cloudflare account is required for this Quick Tunnel approach; it is temporary testing/development, not a production deployment.
- The Mac/app/tunnel must stay running and online. URL changes on restart and there is no uptime guarantee.
- Anyone given the gate code can reach the demo and invoke its explicit AI features. Share it privately and stop the tunnel after the session.
- Cloudflare carries browser traffic; the website uses HTTPS but class-model traffic remains HTTP. Use sample data only.
- Quick Tunnels have service limits (current docs: 200 in-flight requests, no SSE). ForkCast uses polling; this is not a load-tested public service.
- Campus networks, DNS filtering and browser/device permissions can affect access. Physical-device tests and professor access outside presentation time require a live Mac/tunnel and must be checked explicitly.
- This is a mobile-accessible website, not a native phone app or a permanently hosted production service.

For bugs, record sample inputs, browser/device, which URL/run and gate/account state were in use, steps, expected/actual result and sanitized visible errors. Never send the access code, cookies, passwords, .env contents or private photos in a bug report.
