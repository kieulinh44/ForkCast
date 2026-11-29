# Step 5 — manual account and returning-user bug checklist

These are acceptance tests, not claims that every item has already been manually verified. Use the actual updated Python app, not a static preview. Use fictional accounts and sample data only. Do not reuse a real password. The class AI services remain unencrypted HTTP; authentication does not make sending private journal/health details to them safe.

Run the checks on the same ForkCast server. Signing out starts a fresh guest workspace; use the explicit transfer option during NEW account creation if saved guest work should belong to that account. A different teammate's local checkout has its own database; shared hosting is a later stage. Email is an unverified sign-in identifier: no verification email or password-reset service is implemented. Do not expect social login, account deletion, administration or a production security certification.

## Sample setup

- Guest: enter craving **Anonymous smoky soup** and a manual review **Sample cafe / Tomato soup / 4 / I liked smoky tomato.** Add a saved menu/link if testing transfer.
- Account A: `sample-a@example.test`, sample passphrase **ForkCast sample account A 2026!**.
- Account B: `sample-b@example.test`, DIFFERENT sample passphrase **ForkCast sample account B 2026!**.
- Use different fictional addresses if these already exist. Keep these samples only; do not send real credentials to the assistant.
- Two tabs in the same browser share cookies and are useful for stale-tab tests. For genuinely independent sessions, use different browser profiles/browsers. Two incognito windows may share cookies.
- Do destructive clearing tests last. Keep a copy of any important unsaved text before deliberately causing a session conflict.

## 1. Guest mode and initial loading

- [ ] Open a clean browser session and use Cravings → Restaurant menu → Dish recommendations without signing in. Guest mode must remain optional and usable.
- [ ] Save a sample profile/craving/review as a guest and reload. They remain; account prompts must not erase them or trigger AI.
- [ ] Load directly into Meal history or Learned preferences. Account identity must be established before another account's data can appear. On slow loading, writes wait and eventually unlock; there is no permanent loading loop.
- [ ] Turn the network offline during startup. Expect an honest unavailable/reload error, not silent fallback to browser-local storage containing stale account data.
- [ ] If using the separate restricted static preview, account actions must be unavailable/honestly labeled, not fake successful registrations.

## 2. Registration without importing guest work

- [ ] With the sample guest data present, open account creation. The transfer option must be explicit and initially unchecked.
- [ ] Register A WITHOUT transfer. The new account starts with its own workspace, not the current guest's journal/menu/tastes.
- [ ] Check account status/email. Email must not be falsely described as verified; no working-looking fake Forgot password flow.
- [ ] Save **Account A lime bowl** as A's craving and save a review. Reload: the account stays signed in and its work remains.
- [ ] Cancel an account action/unsaved-changes warning. Guest/current-account data and drafts stay unchanged.
- [ ] Attempt registration while a save/import/photo preparation is pending. Conflicting identity changes must be blocked, not split one operation between identities.

## 3. Explicit guest transfer into a new account

Use a separate disposable guest and a NEW sample email for this section.

- [ ] Prepare a profile, craving, saved links, a reviewed menu and meal reviews with sample photos. Optionally create/confirm a soft taste through the existing explicit analysis flow.
- [ ] Create the new account with the transfer checkbox selected. All selected guest workspace content remains available after registration and reload; dish/review/evidence sources must still point to the same original records.
- [ ] Log out, then sign back into that account from a genuinely separate browser session. The transferred work belongs to the account and is restored there.
- [ ] The old anonymous session must not remain an alternative way to access the now-account-owned private workspace. Do not paste cookies into bug reports; this also has automated security coverage.
- [ ] Try transfer while an import is running/uncertain. Expect a clear conflict and no partial move; finish/cancel the import and retry explicitly.
- [ ] Modify the guest workspace in tab A while tab B is preparing registration/transfer. B's stale transfer must fail without dropping A's newer data.
- [ ] A duplicate-email or failed registration must not consume, clear, move or partially copy the guest workspace.

## 4. Login, logout and returning users

- [ ] Log out A. Its profile/menu/reviews/tastes must disappear from the active screen. Logout must not delete the saved account.
- [ ] Reload and use Back/Forward after logout. Old account content/editors must not reappear from browser history/BFCache.
- [ ] Sign in A with its sample password. Its saved data returns, without an AI request.
- [ ] Sign in A from a different browser/profile connected to the SAME server. The same account work appears; this is not a separate anonymous guest.
- [ ] Save a newer review in one signed-in session and reload the other. The saved change is visible; stale unsaved edits must not overwrite it.
- [ ] Log out one session. That session cannot continue reading/writing as A; an independently authenticated A session may remain active, as documented.
- [ ] Keep the account session/browser cookie, perform a controlled backend process restart, then reload. Account identity, history, menus and confirmed tastes persist. Ask for a controlled restart rather than starting a second listener or deleting SQLite.

## 5. Account isolation and switching

- [ ] Register B without importing guest content. It starts empty, not as A. Save **Account B plain salad** and a distinct review.
- [ ] Alternate A → logout → B → logout → A. Each account restores only its own profile, links, menus, recommendations, reviews, photos and learned tastes.
- [ ] Signing in to an EXISTING account must never automatically merge current guest work into it or overwrite that account.
- [ ] Try switching while unsaved profile/menu/review/preference edits are present. Cancel retains them; a successful, explicitly approved transition must not send them into the next account.
- [ ] Start with two tabs as A. Sign out/switch to B in tab A, then attempt a save from the stale tab B. It must be rejected or require reload; it must never write A's draft into B, even if revision numbers happen to match.
- [ ] Repeat with recommendation generation, meal-note analysis and import job status/cancel/retry. No cross-account results, job control, old photos or evidence.
- [ ] After successful switching, refresh all views and try browser Back. The previous account must not be restored from retained UI state.

## 6. Invalid credentials and input boundaries

- [ ] Wrong password: a generic failure, no login and no change to current saved work. The form should remain usable without leaking a password into notes, URLs, logs or localStorage.
- [ ] Unknown email: similarly generic invalid-credential feedback, not a detailed account-discovery response.
- [ ] Duplicate registration: clear generic account-creation failure; existing account and current guest data unchanged.
- [ ] Blank/malformed email; missing password; password shorter than the stated minimum; overlong email/password: reject clearly without a successful account or silent truncation.
- [ ] Use a valid long sample passphrase including spaces/punctuation. It should work as entered; password content must not be silently trimmed/truncated.
- [ ] Verify documented email case/whitespace handling is consistent between registration/login and cannot create confusing duplicate identities.
- [ ] Repeated failed logins/registrations should eventually throttle, not allow unlimited hashing/credential attempts. Recovery must follow the displayed/documented wait period rather than permanently lock the app. Use sample accounts only.
- [ ] Double-click Register/Login/Logout. There should be one intended transition, no duplicate registrations and no permanently disabled controls.

## 7. Offline, expired sessions and delayed responses

- [ ] After startup completes, go offline and attempt login/registration/logout. Expect an honest error. Dining drafts stay intact; the app must not claim a server logout succeeded if it cannot know the result.
- [ ] Restore connectivity. Check current session explicitly before retrying an uncertain transition; no automatic credential/AI replay.
- [ ] Simulate slow auth responses. Pending writes/identity controls stay coherent. Cancelable unsaved input must not disappear on a failed operation.
- [ ] An expired/revoked session must not silently save account edits into a new guest workspace. Require explicit reload/sign-in.
- [ ] If a session is deliberately expired/revoked during testing, old reads, menu requests and mutation requests must fail closed. Bootstrap/reload may establish guest mode, but must not retain the old account's content.
- [ ] Clear/switch identity while another tab has a late request. Completion must not populate the newly active account or resurrect old cleared records. Do not expect automatic AI retries.

## 8. Browser security inspection — do not share secrets

- [ ] In browser Application/Storage, auth/session credentials are NOT stored in localStorage/sessionStorage. A server session cookie should be HttpOnly and SameSite protected.
- [ ] Local loopback HTTP testing may have Secure disabled; that is not production HTTPS. Nonlocal authenticated use must require appropriate HTTPS/Secure configuration rather than silently accept plaintext deployment.
- [ ] API responses must not expose a password, password hash, raw session token or internal account-workspace bearer token. An opaque workspace fingerprint is not itself a credential.
- [ ] Network/validation errors must not echo the submitted password. URLs must not contain it.
- [ ] Foreign-origin/CSRF-style writes and mismatched identity headers must be denied. These are also covered by isolated automated tests; do not disable the protections to force a happy path.

## 9. Clearing and retained account identity — destructive checks last

- [ ] Cancel Clear meal history: unchanged. Accept: that account's reviews and dependent tastes disappear, while its profile/craving/menu remain.
- [ ] Cancel Clear saved data: unchanged. Accept: current workspace data is cleared, but the account itself remains registered and sign-in works.
- [ ] Reload and restart after clearing: deleted data stays deleted; no automatic analysis recreates tastes.
- [ ] B's data is unaffected when A clears its data, and guest clearing does not delete accounts.
- [ ] Logout after clearing, then log back in. The account opens its now-empty saved workspace, not a restored old snapshot.
- [ ] Clearing cookies changes local sign-in/session state; it is NOT account deletion or a promise that server records were erased.

## 10. Diner UI, keyboard/mobile and existing-feature regression

- [ ] Check Account entry/status, forms, errors, long email text, transfer explanation and logout at desktop/768px/390px/320px. No horizontal overflow, clipped text or obstructed controls.
- [ ] Tab/Shift-Tab, Enter/Space, Escape/cancel and password-manager autocomplete work. Focus is visible; browser show-password controls must not break the layout.
- [ ] Account UI stays secondary to Cravings → Restaurant menu → Dish recommendations and preserves the Corner Diner styling.
- [ ] Repeat the existing profile/craving, photo/manual/web/PDF menu review, full-catalog search/pagination, bookmarks, source-linked reviews and explicit confirmed-only learning checks from `docs/manual-bug-checklist.md`, both as guest and as an account.
- [ ] Confirm saving/login/logout/bootstrap does not invoke model inference. Existing AI actions remain explicit and source grounded.
- [ ] Test actual Safari/physical-phone behavior separately if accessible. A phone's localhost is not this Mac, and this stage does not automatically expose the server to the LAN or public internet.

## Reporting a bug

Include test section, browser/device, exact FICTIONAL inputs, steps, expected/actual result, screenshot and whether reload changes it. For identity bugs, identify sample A/B/guest and which tab/session was active; never paste cookie values, passwords, authorization headers, real notes or private photos. State whether the failure is an upstream model error or an account/data failure. Accounts are not a substitute for the separate HTTPS/deployment/readiness stage.
