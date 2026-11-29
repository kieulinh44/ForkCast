# ForkCast

**Your table, your taste.** A restaurant-menu assistant for the MBAX 6418 group final project.

**Contributors:** Linh · Jamie · Jana · Kelly · Mirina

## What the app does

The intended flow is **Cravings → Restaurant menu → Dish recommendations**. Tell ForkCast what you want to eat, provide the restaurant's menu, and receive suggestions based on that menu, your preferences, dietary requirements, and budget. Taste profile and Meal history are supporting destinations.

## Current checkpoint: step 5 — optional accounts and returning users

**Working:** the Corner Diner responsive UI, Python API, SQLite guest workspaces, profile/craving/link/review persistence, resized meal-review photos, clear-saved-data, conflict detection, and a System status screen. Separate guest cookies isolate browsers; optional email/password accounts restore their own workspace across browsers connected to the same server. Old browser-only drafts are imported only after an explicit confirmation.

**New in step 2:** explicit Qwen menu-photo extraction, an editable dish/price/currency review, manual-entry fallback, mandatory saved review, and DeepSeek ranking constrained to the reviewed menu. Dish names/prices and quoted evidence come from that menu. Known explicit conflicts and comparable over-budget dishes are excluded before ranking; unknown prices/currencies remain unverified. Reviewed menus and results persist per guest, with revision checks and stale-context invalidation.

**New in step 3:** explicit public website-menu importing, one-level same-site menu-link discovery, text-based PDF parsing, and direct JPEG/PNG/WebP menu links. Imported text uses DeepSeek with source-quote verification; remote menu images use Qwen. The actual final source URL remains visible and persists through review/reload. Saving a link alone still does not import it. No original downloaded pages/PDFs/images are stored.

The restaurant-menu screen keeps up to 50 saved links, each with its own full URL, explicit Read saved menu action, website action, and removal button. Saving a bookmark never starts analysis; reading one uses the same review/AI safeguards as reading a typed URL. New links append instead of replacing previous ones; normalized duplicates are prevented. Existing single-link workspaces remain compatible and their saved link appears in the list. The optional `menuUrls` collection is persisted in the existing guest-state JSON without replacing the database; `menuUrl` is retained for legacy compatibility. Failed saves or removals leave the confirmed saved list intact.

**Large menus:** link imports run as durable background jobs with progress, cancellation, and explicit retry. The review catalog holds up to 500 dishes, displayed 10 per page with full-catalog search, categories, unknown-price filtering, and expandable editing. Saving includes off-page dishes. Recommendations screen the entire reviewed catalog before sending at most 40 eligible candidates to DeepSeek. Partial-source coverage remains visible through review/reload/ranking.

**Limits:** the background path allows up to 10 MiB per document, 30 selectable-text PDF pages, 250,000 source-text characters and 60 extraction batches. A finished import describes the selected source, not a guarantee of every dish on a whole restaurant website. Photo extraction and the compatible legacy synchronous endpoint retain their 40-dish limit; verify all values against the source. No login/CAPTCHA bypass, JavaScript execution, cross-origin crawling, scanned-PDF OCR, or support guarantee for every restaurant site. Paste a third-party menu URL directly, or use photo/manual entry. Account identity works only on the same backend/database; public shared hosting is not configured.

The existing class **DeepSeek text** and **Qwen vision** services are configured server-side and have passed synthetic local inference checks. Analyze photo with AI sends only the resized menu image to Qwen; Read menu from link fetches only public documents and sends extracted website/PDF text to DeepSeek (or a directly linked menu image to Qwen). Generate recommendations sends saved profile/craving and reviewed-menu data to DeepSeek. These are explicit actions, never automatic page-load or preference-save requests. Availability can change; use the on-demand checker below. A configured status is not a live service check. The class services use unencrypted HTTP: use sample data, never sensitive dietary details or private photos.

**New in step 4:** meal reviews can be linked to a current reviewed-menu dish with a server-owned restaurant/menu snapshot, or entered manually. Explicit **Suggest preferences from my reviews** analyzes saved notes only and creates evidence-backed pending suggestions. Confirm, edit, delete, or reset soft tastes; only confirmed tastes and supporting quotes influence future menu ranking. Explicit allergies/dietary/religious requirements remain separate and take priority. Saving reviews, loading pages and confirming preferences never run AI automatically. This is saved-information personalization, not model training. No accounts or deployment were added.

**New in step 5:** optional email/password registration, sign-in/out and seven-day server-side sessions. Guest mode stays available. Only an explicitly checked transfer during NEW account creation moves the current saved guest workspace; sign-in never merges into an existing account. Passwords use Argon2id, session tokens are hashed server-side, and authenticated data requests carry an identity fingerprint so stale tabs cannot publish into a different account. Authentication/bootstrap never calls AI. Emails are unverified identifiers; verification emails, password recovery, social login, account administration and public deployment are not included. Use sample passphrases, not real credentials, during local testing.

## Run the actual app locally

Use Python 3.11+ (verified with 3.12) and `uv`, from the repository root:

```sh
uv venv --python 3.12 .venv
uv pip sync requirements-dev.txt
```

If you do not already have `.env`, copy `.env.example` to `.env` and fill the course credentials privately. **Do not overwrite an existing `.env`.** Empty service credentials do not prevent storage/the website from running; System status will show them as not configured. The app reads `.env` itself; no Hermes installation or shell sourcing is required.

```sh
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8014 --workers 1 --no-access-log
```

Open `http://127.0.0.1:8014`. The server creates `data/forkcast.sqlite3` and transactionally upgrades older databases to schema 5, preserving guest state, menus, jobs and personalization while adding account/session/rate-limit tables. Back up an existing database before upgrades. Stop with Ctrl+C in its terminal. Keep the database and the same browser/hostname to retain the same guest data across restarts.

On Windows use `.venv\Scripts\python.exe` in place of `.venv/bin/python`. `npm start` is an alternative after activating the Python environment. This is local development, not a public production deployment.

**Do not use `python -m http.server` from the repository root:** it can expose `.env` and the database. For a UI-only preview with no backend, use the restricted server:

```sh
python scripts/preview.py --port 18014
```

That separate preview explicitly uses browser-only storage. It never silently replaces a failed server save with a local save.

## Check the class services

Run only when you intend to make the small synthetic API requests:

```sh
.venv/bin/python -m backend.check_endpoints
```

It verifies the configured models are listed and obtains complete final answers from a harmless text prompt and a generated colored square. It prints a sanitized report and exits nonzero on failure. It does not send profiles, menus, meal photos or credentials to the browser. **System status → Refresh connection status** checks the app/database and configuration presence without calling either model.

## Tests

Install Node.js 22+ and Google Chrome for browser tests:

```sh
npm ci
npm test
npm run test:ui
.venv/bin/python -m pytest tests/backend -q
# With the real backend running on port 8014:
npm run test:live
# Only against an isolated disposable backend/database (creates sample account records):
# FORKCAST_ACCOUNT_TESTS=1 FORKCAST_LIVE_URL=http://127.0.0.1:<sample-port> npm run test:live
# Optional, explicit live model calls using synthetic/public practice menus:
npx playwright test --config playwright.ai.config.cjs
```

`test:ui` starts an isolated restricted browser-only preview on port 18014 and uses simulated API responses only for transport/UI failure tests. It does not touch the live guest workspace or call AI services. `test:live` exercises the real API and database with independent sample guests, then clears their saved state. Backend tests use temporary databases and simulated upstream responses, not live AI calls. The separate `playwright.ai.config.cjs` suite makes real Qwen/DeepSeek calls using the synthetic menu in `tests/fixtures/` and a public, author-published practice cafe page; it is never included in ordinary test commands. One test-only Starlette/HTTPX deprecation warning is documented in the backend guide.

Coverage includes all eight views at 320/390/768/1440px, keyboard/mobile navigation, contrast checks, safe text rendering, photo validation, guest persistence/isolation, failed saves/imports/clears, stale revisions, CSRF/origin checks, body limits, and private-file denial. This is not a full accessibility, physical-device or Safari audit.

## Manual acceptance checklist

Start with [the Step-5 account checklist](docs/step-5-manual-tests.md) for registration/sign-in/out, explicit guest transfer, independent browser sessions, stale tabs, expiry/revocation, offline transitions, recovery limits and preserved dining workflows. [The Step-5 contract](docs/step-5-contract.md) defines the identity and privacy boundaries; [the verification report](docs/step-5-verification.md) separates clean-source, real-account/browser, restart and local-handoff evidence.


For the full end-to-end bug hunt after step 4, use [the comprehensive manual bug checklist](docs/manual-bug-checklist.md): startup, profiles/cravings, links/photos, long menus/import recovery, reviews, evidence/confirmation, ranking, concurrent/offline actions, clearing/isolation/persistence, and mobile/keyboard checks. [Step-4 verification](docs/step-4-verification.md) separates automated, live-service, restart and local-app handoff evidence.

Start with [the step-4 checklist](docs/step-4-manual-tests.md) for linked/manual reviews, exact evidence, explicit confirmation, source-note edits, reset/delete, stale tabs and future recommendations. The [step-4 contract](docs/step-4-contract.md) defines the approval and privacy boundaries.

Also use [the large-menu checklist](docs/large-menu-manual-tests.md) for compact review, full-catalog ranking, progress/cancel/retry, connection loss and restart behavior. [Its contract](docs/large-menu-contract.md) separates catalog, display, extraction and ranking limits.

Also use [the step-3 checklist](docs/step-3-manual-tests.md) for public HTML/PDF/image URLs, discovery, source provenance, failure/retry, URL security, concurrency, persistence and mobile checks. The [step-3 contract](docs/step-3-contract.md) defines supported input and security boundaries.

Use [the step-2 checklist](docs/step-2-manual-tests.md) with the included [synthetic menu image](tests/fixtures/sample-menu.png). It lists concrete sample preferences, expected extracted values, review/price/budget tests, stale results, invalid input, failure/retry, guest isolation and mobile checks. The [step-1 checklist](docs/step-1-manual-tests.md) remains useful for storage regressions; its no-AI boundary describes the earlier checkpoint.

## Where to edit

| File | Purpose |
| --- | --- |
| `index.html`, `styles.css`, `assets/` | Shared Corner Diner UI, design tokens, responsive components, local decorative SVGs |
| `app.js` | Navigation, forms, persistence flow, legacy-import consent and connection status |
| `menu-flow.js` | Explicit photo/link import, safe editable review and menu-sourced recommendation UI |
| `server-state.js` | Same-origin revision-aware API transport and safe failure handling |
| `state.js` | Legacy/browser-only draft helpers |
| `backend/` | Python API, SQLite storage, configuration, validation and endpoint diagnostics |
| `docs/ui-design.md` | Recreating the theme and navigation conventions |
| `docs/backend.md` | API/configuration, setup, security limits and deployment preparation |
| `tests/`, `tests/backend/`, `tests/live/` | Unit, browser, API and live integration tests |

Make feature changes on personal branches, test, then open a pull request into `main`. Do not commit credentials, user data, test outputs, databases or installed dependencies. Hermes and Codex are coding tools; GitHub supports version control and collaboration.

## Privacy, storage and deployment limits

- In **server mode**, profiles, cravings, saved links, reviews and resized meal-review photos are stored in SQLite for the active guest or account workspace. Signing into the same account on another browser connected to this backend restores that workspace; separate local installations do not share databases. Profile/craving data and the reviewed menu are sent to the text service only when you explicitly generate recommendations; photo extraction sends the menu image only. Only an explicit suggestion request sends bounded saved review notes to the text service; medical/dietary-context notes are conservatively excluded, not guaranteed safe by an automated classifier. Only confirmed tastes and supporting quotes are reused in future ranking. Meal-review photos are never sent to AI. Use sample notes and avoid private health information because the class service uses unencrypted HTTP. Original photo metadata is discarded by browser re-encoding.
- In **browser-only preview**, saved data stays in browser storage. Existing browser-only data never auto-uploads. An explicit import replaces this guest's server state, rather than merging it.
- Guest cookies are bearer credentials, not accounts. The local cookie is HttpOnly/SameSite Strict and persists for up to 30 days. Clearing cookies starts another guest; it does not erase the old database record. Use Clear saved data first if deletion is intended. Optional accounts use a separate HttpOnly/SameSite session cookie with seven-day server-side expiry and logout revocation. There is no email verification or password recovery yet.
- SQLite and backups are not encrypted at rest. Keep the database private. `.env` and database files are ignored by Git and cannot be downloaded through the app's static routes. Unsaved forms may be lost on refresh; failure messages keep them on screen for retry.
- A menu-photo preview is not a persisted meal-review photo. A resized menu image is analyzed only on explicit request, while original image bytes are not stored. Reviewed menu text/results and imported source URLs are stored. Bounded extracted public-source text and verified batch results are also cached in SQLite for explicit job retry; original downloaded document/image bytes are not stored. Clear saved data removes this guest's cached import jobs as well as its menu. Public links are fetched only when Read menu from link is explicitly clicked. No food-safety or religious-compliance guarantees are made. Verify ingredients, religious compliance and cross-contact with restaurant staff.
- Docker/deployment configuration is prepared, **not deployed**. No host has been selected, actual deployed-host connectivity is unverified, and Docker could not be built/run here because Docker is not installed. A public host needs persistent storage, HTTPS, secure cookies, explicit allowed hosts, service access and further abuse/identity controls; see the backend guide.
- Physical-phone camera and Safari checks remain outstanding. Trusted-LAN setup is separate from localhost; do not expose the development server automatically.
