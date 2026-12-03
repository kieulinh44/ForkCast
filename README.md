# ForkCast

**Your table, your taste.** A restaurant-menu assistant for the MBAX 6418 group final project.

**Contributors:** Linh · Jamie · Jana · Kelly · Mirina

## What the app does

The intended flow is **Cravings → Restaurant menu → Dish recommendations**. Tell ForkCast what you want to eat, provide the restaurant's menu, and receive suggestions based on that menu, your preferences, dietary requirements, and budget. Taste profile and Meal history are supporting destinations.

## Implementation status

ForkCast currently supports the Cravings → Restaurant menu → Dish recommendations flow. The application includes photo extraction, public menu-link importing, linked menu-document parsing, manual entry, editable menu review, grounded recommendations, saved guest workspaces, meal reviews, preference learning, optional accounts, and the temporary classroom demo. Known limits and service availability are documented below; configured AI services are not guaranteed to be reachable at every moment.

## README report and submission documentation

This README is both the project report and the app documentation. The agent may draft it, but the team must verify every claim against the finished application, test results, and repository before submission. The team should describe findings in its own words rather than treating generated text as evidence.

### Team collaboration and submission

- Use this shared GitHub repository for the final code and documentation.
- Organize substantial work with GitHub issues.
- Use branches and pull requests so teammates can review changes before they are combined.
- Every teammate should make a meaningful contribution and review a teammate's work.
- Submit one repository link per team on Canvas and confirm the link works before submitting.
- Include the source code, this README, supporting documentation, the SVG architecture diagram, screenshots, saved verification results, dependencies, and configuration instructions.
- Keep API keys, `.env` files, guest data, databases, cookies, and private service credentials out of Git.

### Setup and use

The complete local setup is documented in [Run the actual app locally](#run-the-actual-app-locally). It covers Python/`uv` setup, private endpoint configuration, launching the FastAPI server, the restricted browser-only preview, the synthetic endpoint check, and the test commands.

The finished ForkCast app supports:

- Choosing a craving and saving a taste profile.
- Adding a menu photo and explicitly analyzing it with Qwen Vision.
- Reading a public restaurant link, including readable HTML and linked menu documents.
- Entering dishes manually when a source cannot be read.
- Reviewing, editing, adding, and removing extracted dishes before saving.
- Generating recommendations only from the saved reviewed menu.
- Saving meal reviews and using eligible confirmed review context for future ranking.
- Optional account registration and guest-workspace transfer.

ForkCast does **not** implement general document question-answering, quiz generation, or slide-image retrieval. The README therefore does not claim those features; its documentation matches the actual restaurant-menu application. Scanned/image-only PDFs without a text layer and JavaScript-only or blocked websites may require a menu photo, a direct readable source, or manual entry.

### Architecture diagram

The final architecture diagram is stored in the repository and embedded here:

![ForkCast architecture](docs/architecture.svg)

It shows document/menu preparation, text and image extraction, Qwen and DeepSeek service boundaries, the user review gate, SQLite workspace storage, and recommendation generation. The diagram reflects the finished ForkCast app rather than a generic retrieval or quiz system.

### Results and findings

The team should complete this section with the verified results from the final test run, including the exact commit, environment, browser/device, and whether each live AI service was available. Automated tests use temporary databases and simulated upstream responses unless a command explicitly enables live model tests.

At minimum, report:

- The test commands and their observed pass/fail counts.
- The photo → extraction → review → recommendation result using the synthetic menu fixture.
- The public-link import result, including source provenance, partial coverage, unknown prices/currency, and any service timeout.
- The account, guest-isolation, persistence, mobile, security, and failure-recovery results.
- At least one investigated limitation or failure, such as a scanned PDF with no text layer, a JavaScript-only menu, an upstream model timeout, or an intermittent reload/search issue.
- An interpretation in the team's own words: what the result demonstrates, what it does not demonstrate, and what a user should do when the source is unreadable.

For submission, add at least two verified app screenshots under `docs/screenshots/` and embed them here with captions. Recommended evidence is one screenshot of the editable reviewed menu with source/price information and one screenshot of recommendations showing supporting menu evidence. Do not use screenshots containing credentials, API keys, guest cookies, private dietary details, or private photos.


**Working:** the Corner Diner responsive UI, Python API, SQLite guest workspaces, profile/craving/link/review persistence, resized meal-review photos, clear-saved-data, conflict detection, and a System status screen. Separate guest cookies isolate browsers; optional email/password accounts restore their own workspace across browsers connected to the same server. Old browser-only drafts are imported only after an explicit confirmation.

**New in step 2:** explicit Qwen menu-photo extraction, an editable dish/price/currency review, manual-entry fallback, mandatory saved review, and DeepSeek ranking constrained to the reviewed menu. Dish names/prices and quoted evidence come from that menu. Known explicit conflicts and comparable over-budget dishes are excluded before ranking; unknown prices/currencies remain unverified. Reviewed menus and results persist per guest, with revision checks and stale-context invalidation.

**New in step 3:** explicit public website-menu importing, one-level same-site menu-link discovery, text-based PDF parsing, and direct JPEG/PNG/WebP menu links. Imported text uses the explicitly selected menu-text service with source-quote verification (VISION with text-only input in canonical team start); remote menu images independently use VISION. The actual final source URL remains visible and persists through review/reload. Saving a link alone still does not import it. No original downloaded pages/PDFs/images are stored.

The restaurant-menu screen keeps up to 50 saved links, each with its own full URL, explicit Read saved menu action, website action, and removal button. Saving a bookmark never starts analysis; reading one uses the same review/AI safeguards as reading a typed URL. New links append instead of replacing previous ones; normalized duplicates are prevented. Existing single-link workspaces remain compatible and their saved link appears in the list. The optional `menuUrls` collection is persisted in the existing guest-state JSON without replacing the database; `menuUrl` is retained for legacy compatibility. Failed saves or removals leave the confirmed saved list intact.

**Menu guidance and progress:** review instructions use short, plain-language copy. A missing-dishes warning and original-menu link stay visible; technical counts, limits and detailed notes are available under **Import details** or **Menu notes**. Menu reading and recommendations share a matching left-to-right filled bar using the current theme. Link imports show measured menu-parts progress. Photo/PDF reading and recommendation generation show completed workflow steps, not a fabricated AI-thinking percentage or time estimate. Successful operations retain a static completion indicator; errors and invalidation reset it. No automatic analysis or extra model calls are introduced.

**Menu workspace:** compact JPG/PNG/WebP photo and restaurant-link inputs share one Upload menu action, with progress shown beside it. Manual entry remains available; there is no PDF-file upload option. Existing document support behind restaurant links is unchanged. Saved restaurants live in a separate collapsed section below the review. Review uses compact rows with full descriptions available on demand; no per-dish source links are shown. Save reviewed menu and Continue stay together in a sticky action bar, with save errors shown there too. Extracted dishes still require explicit review/save before continuing—nothing is silently approved or sent for recommendations.

**Large menus:** link imports run as durable background jobs with progress, cancellation, and explicit retry. The review catalog holds up to 500 dishes, displayed 10 per page with full-catalog search, categories, unknown-price filtering, and expandable editing. Saving includes off-page dishes. Recommendations screen the entire reviewed catalog before sending at most 40 eligible candidates to the selected recommendation service. Partial-source coverage remains visible through review/reload/ranking.

**Limits:** the background path allows up to 10 MiB per document, 30 selectable-text PDF pages, 250,000 source-text characters and 60 extraction batches. A finished import describes the selected source, not a guarantee of every dish on a whole restaurant website. Photo extraction and the compatible legacy synchronous endpoint retain their 40-dish limit; verify all values against the source. No login/CAPTCHA bypass, JavaScript execution, cross-origin crawling, scanned-PDF OCR, or support guarantee for every restaurant site. Paste a third-party menu URL directly, or use photo/manual entry. Account identity works only on the same backend/database; public shared hosting is not configured.

The existing class **DeepSeek text** and **Qwen vision** services are configured server-side. Photo reading sends the resized menu image to VISION; Read menu from link fetches only readable public documents and sends extracted website/PDF text to the explicitly selected menu-text service (or a directly linked image to VISION). Menu-text extraction, ranking and review learning have independent selectors; canonical team start explicitly selects `vision` for all three with text-only messages, while actual photos always use VISION. These are explicit actions, never automatic page-load or preference-save requests. Availability can change; historical inference checks and configured status are not current availability guarantees. The class services use unencrypted HTTP: use sample data, never sensitive dietary details or private photos.

**Review learning:** meal reviews can link to a saved-menu dish with a server-owned restaurant/menu snapshot, or be entered manually. Saving a new or edited review first saves it, then automatically updates active food likes/dislikes from that review's eligible notes—no separate Suggest or Confirm click. Only grounded tastes and their supporting quotes enter future ranking. You can edit, delete, or reset them; explicit allergies/dietary/religious rules always stay separate and take priority. Empty notes/rating-only reviews do not trigger learning; sensitive notes are excluded server-side. If learning fails, the review stays saved and a retry retries only learning, not review creation. There is no separate Update preferences button. Re-save an older review on Meal history to analyze its notes again. Page loads, profile saves, deleting reviews and resetting preferences never trigger AI. This is saved-context personalization, not model training. Eligible notes go to class services over unencrypted HTTP; use sample notes only.

**Meal history:** use a single photo upload, compact newest-first reviews, five-per-page browsing, search and restaurant filtering. The restaurant-first dish picker distinguishes the current reviewed menu from previously reviewed dishes; past-meal selections create new manual reviews, not claims about a restaurant’s current menu. Saved restaurant links are bookmarks, not archived dish catalogs. Clear meal history is under History options and still asks for confirmation before removing reviews and their derived tastes.

**New in step 5:** optional email/password registration, sign-in/out and seven-day server-side sessions. Guest mode stays available. Only an explicitly checked transfer during NEW account creation moves the current saved guest workspace; sign-in never merges into an existing account. Passwords use Argon2id, session tokens are hashed server-side, and authenticated data requests carry an identity fingerprint so stale tabs cannot publish into a different account. Authentication/bootstrap never calls AI. Emails are unverified identifiers; verification emails, password recovery, social login, account administration and public deployment are not included. Use sample passphrases, not real credentials, during local testing.

The Account panel provides Sign in/Create account options, Show/Hide password and Continue as guest. During registration, **Bring my guest data** is optional and unchecked by default; signing in never merges guest data. **About accounts** contains verification/recovery limitations and demo-password guidance. Password acceptance remains 6–128 characters; the upper limit is not a required length. This layout does not change account/session storage or authentication rules.

## Run the actual app locally

Use **Python 3.12** (also specified in `.python-version`) and `uv`, from the repository root. Follow the [team setup guide](docs/team-setup.md) for the shared configuration, Windows commands, and troubleshooting.

```sh
uv venv --python 3.12 .venv
uv pip sync --python .venv/bin/python requirements-dev.txt
```

Obtain **`.env.team.example` privately from the team lead** and place it at the repository root. It contains the common service URLs/models but blank API keys; it is ignored and cannot be downloaded from GitHub. Then:

```sh
.venv/bin/python scripts/team_setup.py init
# Fill your assigned API keys in .env privately, then:
.venv/bin/python scripts/team_setup.py check
.venv/bin/python scripts/team_setup.py start
```

`init` never overwrites an existing `.env`; without the private template it uses the blank public `.env.example`, which is not sufficient for the team check. **Existing installations keep `.env`**: correct only URLs/models flagged by the checker against the private template, and fill missing assigned keys privately. The helper never rewrites existing `.env` bytes.

The offline checker validates Python 3.12, installed production pins, the required services' URL/model/key triplets, and their URL/model identities against the public credential-free hash manifest. For required services it rejects conflicting process overrides (including blank ones) and reports variable names, not their values. Photos always require VISION. With the shared all-vision roles, only the VISION triplet is required; missing, mismatched or shadowed unused TEXT settings do not block startup and are reported as `required: false, checked: false`. Keys may differ by assigned account; they are neither hashed nor published. This checks configuration identity, **not provider availability, authorization, or key correctness**; it makes no network/model/database calls.

Canonical team start applies the manifest's shared local defaults: **website/PDF text extraction, recommendations and review learning independently select `vision` with text-only messages**; actual photos/image links always use VISION. Secure cookies and insecure LAN access are disabled, and allowed hosts use the local/test allowlist `localhost,127.0.0.1,testserver`. Old selector/default values are overridden for this child process only; overridden setting names are reported. Only services actually used are required and identity-checked. With these defaults VISION is required and unused TEXT settings are skipped. If the shared profile explicitly selects text for any operation, TEXT also becomes required. The course reserves port 9000 for Hermes; ForkCast basic text/vision tasks use the approved application service on port 9001. This does not repair a stalled text endpoint, add fallback/retries, or make a blocked site such as IHOP return an accessible menu. Only readable public documents are supported. `start` runs in the foreground on `127.0.0.1:8014`, with one worker and no access log; use `start --port 18015` for an alternative test port.

Open `http://127.0.0.1:8014`. The server creates `data/forkcast.sqlite3` and transactionally upgrades older databases to schema 5, preserving guest state, menus, jobs and personalization while adding account/session/rate-limit tables. Back up an existing database before upgrades. Stop with Ctrl+C in its terminal. Keep the database and the same browser/hostname to retain the same guest data across restarts.

On Windows use `.venv\Scripts\python.exe` in place of `.venv/bin/python`, including the dependency-sync interpreter. `npm start` runs `python scripts/team_setup.py start` and requires the correct Python 3.12 virtual environment to be activated. This is local development, not a public production deployment.

### Advanced manual mode: choose the menu-text service explicitly

`FORKCAST_MENU_TEXT_SERVICE` strictly accepts `text` or `vision`. When absent, low-level Settings/direct Uvicorn/Docker default to `text` for backward compatibility; the public `.env.example` and canonical team manifest explicitly choose `vision`. The selected service receives extracted HTML/plain text/readable PDF text with extraction mode and unchanged source verification, including durable jobs and legacy/PDF compatibility. Uploaded photos/direct image links always use VISION, and the deterministic Din Tai Fung adapter is unchanged. No provider is selected by document source and no unavailable selected service silently falls back to another.

To explicitly select the existing VISION service for menu text, ranking and learning in manual mode, without rewriting `.env`:

```sh
FORKCAST_MENU_TEXT_SERVICE=vision FORKCAST_RECOMMENDATION_SERVICE=vision FORKCAST_PERSONALIZATION_SERVICE=vision .venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8014 --workers 1 --no-access-log
```

Stop the normal listener gracefully before starting another on the same port. Supply process-only overrides again after each restart; PowerShell uses `$env:FORKCAST_MENU_TEXT_SERVICE='vision'` and equivalent settings for the other two roles. Health reports `menu_text_service` as a role only, never an endpoint/key. Selecting VISION cannot bypass IHOP blocking, JavaScript, sign-in/CAPTCHA or scanned-PDF limitations. Use an accessible direct document, photo or manual entry. Do not restart an existing classroom demo silently: its URL/code and guest access can change.

### Advanced manual mode: choose the recommendation service explicitly

Ranking always uses the **saved, reviewed menu records**. It never reopens the original JPG/PDF, refetches the menu website, or chooses a model based on the upload format. `FORKCAST_RECOMMENDATION_SERVICE` selects one configured class endpoint for all menu sources: `text` (low-level Settings/direct Uvicorn/Docker default, `FORKCAST_TEXT_*`) or `vision` (`FORKCAST_VISION_*`, used with **text-only messages**, no image). Other values fail configuration validation. Photo reading and public-document extraction keep their existing routing. Preference learning has its own explicit selector below.

The commands in this and the next subsection are **advanced manual mode**, not canonical team start: they bypass its checker and shared defaults. Low-level `Settings.from_env` retains process-environment-over-`.env` precedence and defaults absent selectors to `text`. If the text service stalls and you independently verify the vision service is responding, select vision explicitly without overwriting `.env`:

```sh
FORKCAST_RECOMMENDATION_SERVICE=vision .venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8014 --workers 1 --no-access-log
```

Stop the existing normal listener gracefully first; do not start two listeners on the same port. For the separate classroom demo, apply the same variable to `scripts/demo.py start` (and the existing `--cloudflared` argument if needed). A demo restart rotates the public URL/access code; it does not copy the normal database. In PowerShell, set `$env:FORKCAST_RECOMMENDATION_SERVICE='vision'` before the start command. The health response reports only the selected role as `recommendation_service`, not model endpoints or credentials. This is an explicit configuration choice, **not automatic failover, a non-AI substitute, or recovery of the DeepSeek service**. Never weaken allergy/budget/source checks to produce a match. The same class HTTP privacy limits apply.

### Advanced manual mode: choose the preference-learning service explicitly

`FORKCAST_PERSONALIZATION_SERVICE` independently selects `text` (low-level default) or `vision` (canonical team start). Both receive **text-only eligible review notes**, never meal photos or hard-profile fields. Unknown selectors fail configuration validation; an unavailable selected service fails safely without silently switching providers or automatically retrying. Health reports `personalization_service` as a role only. To explicitly use the already configured Qwen endpoint for both ranking and review learning, preserve the existing `.env` and launch:

```sh
FORKCAST_RECOMMENDATION_SERVICE=vision FORKCAST_PERSONALIZATION_SERVICE=vision .venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8014 --workers 1 --no-access-log
```

These process-only overrides must be supplied again after a restart (PowerShell: set both `$env:FORKCAST_RECOMMENDATION_SERVICE='vision'` and `$env:FORKCAST_PERSONALIZATION_SERVICE='vision'` before starting). They do not alter import/photo extraction routing or repair the text provider. A separate existing demo must not be restarted silently; its URL/code and anonymous access can change.

**Do not use `python -m http.server` from the repository root:** it can expose `.env` and the database. For a UI-only preview with no backend, use the restricted server:

```sh
python scripts/preview.py --port 18014
```

That separate preview explicitly uses browser-only storage. It never silently replaces a failed server save with a local save.

## Free temporary class demo (Step 6 — not production hosting)

**New to the demo? Read the [plain-language group and phone-access guide](docs/demo-group-guide.md).** It explains local versus demo copies, the two sign-ins, finding the private entrance code, sharing access, phone testing, and presenting. Group members only need a browser; ask the presenter privately for the current link/code. GitHub stores these files—it does not keep the demo running.

This project uses a **Cloudflare Quick Tunnel** for a temporary, mobile-accessible classroom demonstration instead of paid hosting. The app runs on the presenting computer; Cloudflare supplies a temporary HTTPS link. No paid hosting subscription, domain, Cloudflare account or App Store release is required for this approach. It is a web demo, not a permanently hosted production service.

### Start, status and stop

First complete the local Python dependency setup above and install `cloudflared` from [Cloudflare's installation instructions](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/). On a Homebrew-equipped Mac, `brew install cloudflared` is one option. The implementation machine also has a privately installed, release-digest-verified binary under `~/.local/share/forkcast/tools/cloudflared`; this binary is not in Git and is not a requirement for other users to have Hermes.

From the repository root:

```sh
# Keep this terminal open while demonstrating:
.venv/bin/python scripts/demo.py start
# If cloudflared is not on PATH, specify its path, for example on this Mac:
# .venv/bin/python scripts/demo.py start --cloudflared "$HOME/.local/share/forkcast/tools/cloudflared"

# In another terminal:
.venv/bin/python scripts/demo.py status
.venv/bin/python scripts/demo.py stop
```

Ctrl+C in the foreground start terminal also stops the demo. `--help` explains available options. The launcher must refuse an occupied demo port or concurrent start rather than kill/tunnel an unrelated app. Stop reports closure only after a matching private shutdown receipt confirms its owned children exited. If shutdown is unconfirmed, it fails closed and requires manual review instead of killing arbitrary PIDs or claiming success. Startup uses a 90-second readiness retry window; an in-flight network operation and shutdown can add time, so this is not a hard wall-clock timeout. Lifecycle/platform support and executed evidence belong in the [Step-6 verification report](docs/step-6-verification.md); do not assume physical-phone, Safari, Windows or Docker execution was verified merely because the ordinary app runs there.

### Two different sign-ins

The launcher prints the temporary `https://…trycloudflare.com` address and a **private access-file path**. It does not print the generated shared code or course credentials. Open that file locally and share the URL/code privately with the class:

1. The browser's native classroom gate asks for username **`demo`** and the generated access code. Wrong/missing credentials cannot reach app pages/assets/APIs. Do not embed the code in a URL or post it publicly.
2. Once inside, ForkCast still offers independent guest mode and optional email/password accounts. The shared classroom gate does not turn everyone into one account or bypass account isolation.

Normal ForkCast Sign out clears that user's app session, not necessarily the browser's cached shared gate credentials. Use a fresh private browser session for missing/wrong gate tests. Stop the tunnel to withdraw the public demo; a restart rotates the link and gate code.

### Separate demo data and safe network boundary

- The demo binds only to `127.0.0.1:8018` by default and uses `~/.local/share/forkcast/demo/forkcast.sqlite3`, separate from the normal port-8014 application/database. **Your existing local journal/database is not copied or published.** Use sample information in the demo.
- The demo directory is private (0700) and access/runtime files are 0600. Keep them out of Git and shared screenshots. Saved demo data remains on this computer across restarts; it is not a cloud database or automatic backup.
- Always use the generated HTTPS address on a phone. Phone localhost is the phone, not the presenting computer. No LAN-wide app binding/router port forwarding is needed.
- The demo factory requires its gate configuration, exact assigned hostname, isolated DB and Secure cookies. Only the loopback tunnel proxy is trusted for forwarded HTTPS headers; there is no wildcard-host or trust-all-proxies shortcut.
- Existing class-service configuration stays server-side. Demo startup/status/health do not call models automatically. People given the gate code can invoke explicit AI actions, so treat it as access to the class services, not an unrestricted public release.

### Important limitations

- **The computer, app and tunnel must remain running, awake and online.** Keep a Mac plugged in with its lid open. The launcher can inhibit idle sleep where supported, but cannot promise access with the lid closed, no power or no internet.
- **The URL is temporary and normally changes on restart; there is no uptime guarantee.** Share the current link each presentation. Professor access later requires the presenting computer and tunnel to be running then.
- A new hostname can mean a new anonymous cookie/session. Sign in again to restore a saved demo account on this same persistent demo DB. Separate teammates' local installations do not share databases/accounts.
- Cloudflare carries the browser traffic. Browser-to-demo HTTPS **does not change the class AI services' unencrypted HTTP transport**. Do not use private health details, personal photos or real/reused passwords.
- Campus networks, DNS filtering and browser permissions can affect access. A readiness DNS fallback, if used, retains normal certificate/hostname verification and does not change system/phone DNS or bypass a campus firewall. Test the actual phone and class network before presenting.
- Cloudflare documents Quick Tunnels as testing/development only, currently with a 200 in-flight request limit and no Server-Sent Events. ForkCast uses polling; this is not a load-tested public app.
- Email verification/recovery, production operations/security certification, permanent shared hosting and physical-device camera/Safari verification are not implied by this mode. The existing account limitations still apply.
- **Known intermittent bug/testing risk:** one 500-dish catalog reload test lost its search during startup. The full live rerun passed, and isolated diagnostic repeats did not reproduce it, but no frontend fix was established. Watch for search reset immediately after reload; wait for startup to finish and retry. See the verification report for the failed attempt and passing reruns.

Use [the Step-6 manual checklist](docs/step-6-manual-tests.md) for gate, phone access, account isolation, AI workflows, restart/stop and failure checks. [The Step-6 contract](docs/step-6-contract.md) records the intended safety boundary. Paid hosting remains an optional future choice, not something created by this stage.

## API endpoints (class services)

ForkCast uses only the two course-provided OpenAI-compatible services (DeepSeek text and Qwen vision), configured server-side in a gitignored `.env`. All AI calls are OpenAI-compatible `POST {base}/chat/completions` requests and run **only on explicit user actions** — never on page load. The separate opt-in live endpoint diagnostic also calls `GET {base}/models`; the standard team setup checker is offline. No external API platforms are used, so no extra API keys are needed for evaluation.

| Use case | Service | When it is called |
| --- | --- | --- |
| Menu-photo recognition → editable dish list (name, price, currency) | Qwen (vision) | User clicks "Analyze photo with AI" |
| Public website/PDF text extraction with source-quote verification; direct image links use vision | Selected menu-text role (team: VISION, text only); VISION for images | User explicitly reads a menu link |
| Dish recommendations ranked against the reviewed menu, with quoted evidence | Explicit recommendation selector; team start uses VISION with text-only messages | User clicks "Generate recommendations" |
| Grounded active tastes from eligible saved meal-review notes | Explicit personalization selector; team start uses VISION with text-only messages | Automatically after an explicit new/edit review save; explicit learning-only retry after failure |

The app's own API surface is documented in [docs/backend.md](docs/backend.md) (`/api/health`, `/api/state`, `/api/menu`, `/api/menu/extract`, `/api/menu/import`, `/api/recommendations`, `/api/personalization/analyze`, plus account and import-job routes).

## Check the class services

Run only when you intend to make the small synthetic API requests:

```sh
.venv/bin/python -m backend.check_endpoints
```

It verifies the configured models are listed and obtains complete final answers from a harmless text prompt and a generated colored square. It prints a sanitized report and exits nonzero on failure. It does not send profiles, menus, meal photos or credentials to the browser. **System status → Refresh connection status** checks the app/database and configuration presence without calling either model.

If **Generate recommendations** fails even though a photo was read successfully, the selected recommendation service may be unavailable or timing out (it need not be the service used for extraction). Ranking uses the saved reviewed menu regardless of photo/manual/website source; re-uploading is not a service-outage fix. Keep saved work and retry explicitly later rather than repeatedly clicking Generate. See [recommendation context and troubleshooting](docs/recommendations-troubleshooting.md) for error categories, source independence, diagnosis and verification limits.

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

**Team master checklist: [all Steps 1–6, performance checks, and bug-report tracking](docs/team-manual-checklist.md).** Use this consolidated, checkable guide for team testing. It includes the large-menu extension and every acceptance/preparation item from the existing manual checklists, updates historical stage limits for the current app, and clearly identifies functionality, destructive/advanced checks, and known remaining risks. Individual source guides remain below for reference.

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

- In **server mode**, profiles, cravings, saved links, reviews and resized meal-review photos are stored in SQLite for the active guest or account workspace. Signing into the same account on another browser connected to this backend restores that workspace; separate local installations do not share databases. Profile/craving data and the reviewed menu are sent as text to the explicitly selected recommendation service only when you explicitly generate recommendations; photo extraction sends the menu image only. An explicit new/edit review save automatically sends bounded eligible saved notes to the selected personalization service; a learning-only retry is explicit; medical/dietary-context notes are conservatively excluded, not guaranteed safe by an automated classifier. Only active, grounded tastes (stored with the internal confirmed status) and supporting quotes are reused in future ranking; this does not require a separate manual confirmation. Meal-review photos are never sent to AI. Use sample notes and avoid private health information because the class service uses unencrypted HTTP. Original photo metadata is discarded by browser re-encoding.
- In **browser-only preview**, saved data stays in browser storage. Existing browser-only data never auto-uploads. An explicit import replaces this guest's server state, rather than merging it.
- Guest cookies are bearer credentials, not accounts. The local cookie is HttpOnly/SameSite Strict and persists for up to 30 days. Clearing cookies starts another guest; it does not erase the old database record. Use Clear saved data first if deletion is intended. Optional accounts use a separate HttpOnly/SameSite session cookie with seven-day server-side expiry and logout revocation. There is no email verification or password recovery yet.
- SQLite and backups are not encrypted at rest. Keep the database private. `.env` and database files are ignored by Git and cannot be downloaded through the app's static routes. Unsaved forms may be lost on refresh; failure messages keep them on screen for retry.
- A menu-photo preview is not a persisted meal-review photo. A resized menu image is analyzed only on explicit request, while original image bytes are not stored. Reviewed menu text/results and imported source URLs are stored. Bounded extracted public-source text and verified batch results are also cached in SQLite for explicit job retry; original downloaded document/image bytes are not stored. Clear saved data removes this guest's cached import jobs as well as its menu. Public links are fetched only when Read menu from link is explicitly clicked. No food-safety or religious-compliance guarantees are made. Verify ingredients, religious compliance and cross-contact with restaurant staff.
- Docker/deployment configuration is prepared, **not deployed**. No host has been selected, actual deployed-host connectivity is unverified, and Docker could not be built/run here because Docker is not installed. A public host needs persistent storage, HTTPS, secure cookies, explicit allowed hosts, service access and further abuse/identity controls; see the backend guide.
- Physical-phone camera and Safari checks remain outstanding. Trusted-LAN setup is separate from localhost; do not expose the development server automatically.
