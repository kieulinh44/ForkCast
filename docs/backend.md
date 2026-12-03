# ForkCast backend — step 5

The Python/SQLite app supports photo/public-menu extraction, editable review, grounded recommendations, confirmed-only preference learning, and optional email/password accounts. The existing frontend is served from the same origin. Use sample data only. Guest cookies are bearer credentials, not authenticated accounts; anyone possessing a cookie can access that guest's draft. Accounts restore the same server-owned workspace across independently signed-in browsers. There is no email verification/recovery service, cross-installation database sharing, encryption-at-rest, retention administrator, or public-production safety claim.

## Step 5 account and identity boundary

Schema 5 adds `accounts`, `auth_sessions` and persistent `auth_limits` while preserving existing guests/workflows/import jobs/personalization. Keep SQLite and backups private; account data is not encrypted at rest. No account/session token or password is included in a model payload.

- `GET /api/auth/session` bootstraps `{account:null|{id,email,email_verified:false},workspace_nonce}` without AI. Expired/revoked auth cookies are cleared here explicitly; protected data APIs otherwise fail closed, not silently as a guest.
- `POST /api/auth/register`, `/api/auth/login`, `/api/auth/logout` require JSON, `X-ForkCast-Request: 1`, exact same-origin Origin when supplied, and the current `X-ForkCast-Workspace` fingerprint. Successful responses use the same envelope. The fingerprint is not the raw session cookie or internal account-workspace credential.
- Authenticated data reads/writes require that fingerprint; a stale tab's supplied guest fingerprint is also checked. Identity changes trigger a client reload/fence, never automatic AI retry or silent draft transfer. Existing anonymous clients without a fingerprint remain compatible, without gaining account access.
- Registration may explicitly transfer the current guest's saved work into a NEW account with checked `state_revision`; the default is no transfer. It rotates workspace ownership and preserves canonical IDs/receipts atomically. Existing account sign-in never merges. Active/uncertain imports and stale transfer revisions are rejected.
- Passwords are 6–128 characters, not trimmed/truncated, and use `argon2-cffi` Argon2id (`m=19456 KiB,t=2,p=1`) with fresh salts. Two nonblocking hashing slots per process limit concurrent hashing. Invalid credentials/validation errors do not echo passwords.
- Random HttpOnly/SameSite-Strict server sessions last seven days; only token hashes are stored. Logout revokes that session and establishes a fresh guest; independently signed-in sessions can remain active. Workspace access is checked again during storage/worker operations so revocation cannot publish a late model result.
- Persistent 15-minute throttles: login 40/IP and 10/identifier; register 20/IP and 5/identifier; logout 60/IP and 60/session identity. These are authentication bounds, not complete public abuse protection.
- Account use outside local loopback development requires HTTPS and Secure cookies. Configure trusted reverse-proxy scheme/IP handling explicitly during the separate deployment stage. Do not blindly trust forwarded headers or expose a plaintext development account service.

Emails are unverified identifiers. No email service, password recovery, social login, account deletion/administration, or public deployment is included. Clearing saved data clears the active workspace, not the account or someone else's workspace. Anonymous TTL cleanup excludes account workspaces. Account restoration across browsers requires the same backend/database, not separate teammates' local databases.

See `docs/step-5-contract.md` and `docs/step-5-manual-tests.md`. Account-creation live tests are opt-in with `FORKCAST_ACCOUNT_TESTS=1` and must target an isolated disposable database; they leave synthetic account rows, not private user data. Ordinary guest/live tests do not create test accounts.

Primary security/API references: OWASP Password Storage and Session Management cheat sheets; argon2-cffi stable `PasswordHasher` API documentation. These were checked directly; local implementation/testing is not a production security audit.

## Fresh clone / local development

Use **Python 3.12** and `uv` from the repository root. The canonical workflow is documented in [team setup](team-setup.md); it is distinct from advanced direct Uvicorn/Docker startup.

```sh
uv venv --python 3.12 .venv
uv pip sync --python .venv/bin/python requirements-dev.txt
# Obtain .env.team.example privately from the team lead; put it at repo root.
.venv/bin/python scripts/team_setup.py init
# Fill assigned API keys privately in .env.
.venv/bin/python scripts/team_setup.py check
.venv/bin/python scripts/team_setup.py start
```

Windows: substitute `.venv\Scripts\python.exe` for `.venv/bin/python`, including `--python` in dependency sync. `npm start` invokes `python scripts/team_setup.py start`; activate the correct virtual environment first. `start --port 18015` selects an alternative test port. Normal start is foreground loopback `127.0.0.1:8014`, one worker, no access log.

`init` prefers the ignored private template, falling back to the blank public `.env.example`, and **never overwrites existing `.env`**. Existing users keep their file; manually correct only flagged URLs/models against the private template and supply missing assigned keys privately. The private template is not available on GitHub. The helper does not rewrite existing `.env` bytes.

The offline checker validates actual Python minor 3.12, installed production pins from `requirements.txt`, the required services' URL/model/key triplets, and their URL/model identities against credential-free hashes in `config/team-environment.json`. It rejects conflicting process overrides for required services, including blank overrides. VISION is always required for photos; TEXT is required only if a shared operation selects text. Unused TEXT settings are not checked and cannot block an all-VISION startup; their report is `required: false, checked: false`. Keys are account-specific, not hashed/published. Diagnostics hide values and report variable names. No network, model or database calls occur; a pass does not establish inference availability, authorization or key correctness.

Team start applies manifest `local_defaults` to its child process, overriding old defaults non-destructively and reporting overridden names: menu-text, recommendation and personalization selectors are `vision` (text-only input); actual photos/image links independently remain VISION. Secure cookies and insecure LAN are false, and hosts use the local/test allowlist `localhost,127.0.0.1,testserver`. Only VISION is required with these shared defaults; explicitly selecting text for an operation also requires TEXT. The course reserves port 9000 for Hermes agentic use, not ForkCast application processing. No text-endpoint repair, automatic fallback or retries are introduced. Existing database/account behavior is unchanged.

Open `http://127.0.0.1:8014`. Opening the UI or health endpoint does not call either AI service. `backend.main.create_app(settings=None)` supports isolated test settings; `backend.main:app` is the ASGI entry point. No Hermes configuration or installed user tools are needed by the application.

`requirements.txt` and `requirements-dev.txt` contain resolved pins, including transitive dependencies. To intentionally refresh them:

```sh
uv pip compile requirements.in --python-version 3.12 -o requirements.txt
uv pip compile requirements-dev.in --python-version 3.12 -o requirements-dev.txt
uv pip sync --python .venv/bin/python requirements-dev.txt
uv pip check --python .venv/bin/python
```

## Configuration

**Advanced manual mode (direct Uvicorn/Docker/`Settings.from_env`):** root `.env` is read without changing the process environment; process values take precedence and absent selectors default to `text`. The table below describes these low-level defaults, not canonical team start. Team start instead validates the private settings for required services and explicitly applies shared manifest defaults as described above. For manual selector commands, see the README; these bypass the team checker/defaults. Never commit `.env`, copy secrets into JavaScript, pass keys in query parameters, or embed them in Docker layers.

| Name | Default / purpose |
| --- | --- |
| `FORKCAST_DB_PATH` | `data/forkcast.sqlite3` under the repository root. Relative configured paths are also relative to this root. |
| `FORKCAST_SECURE_COOKIE` | `false` for local HTTP; set `true` behind HTTPS. |
| `FORKCAST_ALLOWED_HOSTS` | `localhost,127.0.0.1,testserver`; exact public hostname(s) must be added for deployment. Do not use `*`. |
| `FORKCAST_TEXT_BASE_URL`, `FORKCAST_TEXT_API_KEY`, `FORKCAST_TEXT_MODEL` | All three required to mark text configured. API root, typically including `/v1`; no hardcoded service address/key/model. |
| `FORKCAST_VISION_BASE_URL`, `FORKCAST_VISION_API_KEY`, `FORKCAST_VISION_MODEL` | Parallel vision settings. |
| `FORKCAST_MENU_TEXT_SERVICE` | Manual absent-selector default `text`; strictly `text` or `vision` for readable HTML/plain text/PDF extraction, including durable and legacy/PDF compatibility. Team start/public template select `vision` with text-only input. Actual photos/image links stay VISION. |
| `FORKCAST_RECOMMENDATION_SERVICE` | Manual default `text`; explicit `text` or `vision` for all saved-menu sources. Team start sets `vision`; vision ranking receives text only. |
| `FORKCAST_PERSONALIZATION_SERVICE` | Manual default `text`; explicit `text` or `vision` for eligible review notes. Team start sets `vision`; no photos or automatic provider fallback. |
| `FORKCAST_ALLOW_INSECURE_LAN` | `false`; trusted-LAN testing is separate from canonical loopback-only start. |

`configured` means configuration is present, **not that networking, authorization, the model, or inference works**. Health also reports `menu_text_service`, `recommendation_service` and `personalization_service` as role names only. Secrets and service addresses are never returned by health. Roles are independent; an unconfigured/unavailable selected service does not fall back to another service.

## API and data contract

- `GET /api/health`: `{ok:true,database:{ok:true,schema_version:5},services:{text:{configured:boolean},vision:{configured:boolean}},features:{menu_extraction:true,menu_import:true,recommendations:true,preference_learning:true,accounts:true}}`. Checks SQLite only; no guest creation. Database failure or unsupported newer schema returns 503.
- `GET /api/state`: `{state:{profile:{},mood:"",craving:"",feedback:[],menuUrl:""},revision:0}` for a new guest. Missing, malformed, unknown, or expired cookies create a fresh opaque guest here only.
- `PUT /api/state`: JSON `{state:<entire validated state>,revision:<current integer>}`. Returns the saved envelope with revision incremented once.
- `DELETE /api/state`: JSON `{revision:<current integer>}`. Returns the empty state with revision incremented once. Clears only this guest, not the database or other guests; retains the guest cookie.

Both writes require `Content-Type: application/json` and `X-ForkCast-Request: 1`. A supplied Origin must exactly equal the trusted request origin (scheme and authority); there is no permissive CORS. Writes without an existing live guest return 403, stale revisions return 409, invalid bodies return 422, oversized bodies return 413, and database unavailability/busy failures return sanitized 503. Error responses do not echo submitted fields. On conflict reload and reconcile; do not silently overwrite or retry an old revision.

The `forkcast_guest` cookie is HttpOnly, SameSite Strict, path `/`, host-only, and has a 30-day Max-Age. Secure is configurable. Browser closure does not discard it. SQLite stores only its SHA-256 identifier, expiry, validated JSON state, revision, and update timestamp. Expiry is fixed at creation; expired rows are opportunistically removed when a new guest is created. This is application deletion, not forensic secure erasure from SQLite pages/backups. Back up privately using SQLite's backup API, or stop the instance before copying; WAL sidecars can contain recent data.

Actual profile form keys are **`name,budget,favorites,dislikes,dietary,allergies,spice`**; the source form uses `dietary`, not `restrictions`. Values are strings, each at most 2,000 characters; an empty profile is valid. Mood is empty or exactly `Comforting`, `Hearty`, `Refreshing`, `Light`, `Adventurous`; craving max 2,000 characters. At most 100 feedback entries, with `{dish:string<=200,rating:integer 1..5,notes:string<=5000,photo?:JPEG data URL<=700000}`. Photo is optional, not null; base64/JPEG signature checks are performed. No rating labels or dietary interpretations are inferred. `menuUrl` is empty or an HTTP(S) URL without credentials, max 2,048 characters; it is stored, never fetched. Extra fields and coerced types are rejected. Total request size is capped at 5 MiB, including streaming/chunked requests, so 100 large photos will not fit in one state.

SQLite uses WAL, a 1-second busy timeout, parameterized SQL, version-one migration, and transactional optimistic revisions. State survives process restart. One persistent instance and one Uvicorn worker are the deployment target; do not place the SQLite file on network storage or run horizontally scaled replicas against it.

Static serving is allowlisted to index, the frontend JS/CSS, and root `assets/*.svg` files. It never mounts the repository, `.env`, database, source, tests, or docs. API responses are no-store; security headers include CSP (same-origin external scripts only), nosniff, frame denial, and no-referrer.

## On-demand live endpoint checks (not team setup check)

```sh
.venv/bin/python -m backend.check_endpoints
# Optional sanitized machine-readable report; choose a private path:
.venv/bin/python -m backend.check_endpoints --output ./endpoint-check.json
```

Run this explicitly on **each intended host**. It calls `/models`, confirms the configured model is listed, then performs a tiny chat completion (1,024-token reasoning allowance) with exact final-answer checks: `OK` for text, `red` for a generated red 32px PNG square. No user profile, menu, or meal photo is sent. It requires `finish_reason=stop`, the configured response model, and nonempty final content; reasoning-only output is not success. Redirects are not followed. Reports include UTC check time, configured/models/inference booleans, model name, elapsed seconds, and local error categories only. No raw upstream errors, keys, base URLs, reasoning, or answer bodies are reported. Exit is nonzero if either service is missing configuration or fails. A failed report write is also nonzero.

The supplied course endpoints may use **HTTP: outbound keys and payloads are unencrypted** even when the website itself uses HTTPS. Only synthetic/sample testing is appropriate under that arrangement. A local success does not prove deployed-host reachability, future availability, or suitability for sensitive dietary/allergy data. No deployed-host connectivity has been verified by this backend implementation.

## Tests

All tests use temporary SQLite databases and HTTPX MockTransport, not paid/live endpoints. Set a private test scratch directory outside the source tree (or under an ignored workspace directory):

```sh
mkdir -p "$HOME/.cache/forkcast-tests"
TMPDIR="$HOME/.cache/forkcast-tests" .venv/bin/python -m pytest tests/backend -q --basetemp="$HOME/.cache/forkcast-tests/pytest"
```

Coverage includes health, schema failures, persistence across app recreation, guest isolation/expiry, optimistic conflicts/concurrency, database lock failures, validation boundaries, CSRF/origin rules, body limits with actual multiple ASGI chunks, static traversal/secret blocking, cookie flags, environment precedence, and successful/failed mocked endpoint checks. The resolved Starlette version currently emits one test-only deprecation warning about HTTPX TestClient support; runtime and tests still work. No live endpoint call is made by this test suite.

## Historical step-1 implementation verification

Implementation runs (Python 3.12.6): initial missing-health test red (1 failed), then green (1 passed); persistence route red (1 failed, 1 passed), then green (2 passed); validation/security group red (26 failed, 4 passed), then green (30 passed); endpoint CLI group red (9 failed), then combined green (39 passed); relative configuration regression red (1 failed, 43 passed), then final green **44 passed, 1 test-only Starlette deprecation warning**. Final run completed in 3.12 seconds. Dependency resolver targeted Python 3.11 compatibility; actual execution was Python 3.12, not a separately installed Python 3.11 runtime. `uv pip check` reported all 23 installed packages compatible. `compileall` and CLI `--help` passed. A real short-lived Uvicorn process, using a synthetic temporary database, returned health/UI 200, passed guest GET/PUT/DELETE, and blocked `.env` with 404; it was terminated after the check. No live AI calls were made by this backend task.

## Deployment preparation (not a deployment)

No host has been chosen or deployed. Docker was not available in the implementation environment, so the image has **not been built or run**. These commands are preparation, not reported verification:

```sh
docker build -t forkcast .
docker volume create forkcast-data
docker run --rm --name forkcast -p 127.0.0.1:8014:8014 \
  --env-file .env -e FORKCAST_DB_PATH=/data/forkcast.sqlite3 \
  -v forkcast-data:/data forkcast
```

The Python 3.12 slim image runs non-root with one worker. It copies an explicit application allowlist, never `.env` or the repo root. `/data` must remain writable by UID 10001; named volumes are preferred over unprepared bind mounts. Persist the whole `/data` volume through replacement/restart. The container health check uses `127.0.0.1`, which must remain in `FORKCAST_ALLOWED_HOSTS` alongside the public hostname.

Place it behind an HTTPS reverse proxy, set Secure cookies true, restrict the externally accepted hostnames, configure trusted forwarded headers only from the actual proxy address, and keep the app port private. Uvicorn's forwarded-IP trust must be tailored to the selected proxy network; never blindly trust all sources. Origin validation needs the proxy-preserved original Host and trusted HTTPS scheme. Recheck health, cookies, persistence after restart, both CLI services, 403 cross-origin writes, and 409 conflicts from that host before claiming deployment readiness. Step 5 adds bounded authentication throttles and sessions, not a complete public-service abuse-management or deployment setup.

Primary implementation references: FastAPI container/worker docs (`https://fastapi.tiangolo.com/deployment/docker/`, `https://fastapi.tiangolo.com/deployment/server-workers/`), HTTPX MockTransport (`https://www.python-httpx.org/advanced/transports/`), and SQLite WAL/PRAGMA references (`https://www.sqlite.org/wal.html`, `https://www.sqlite.org/pragma.html`).


## Step 2 additions

The database migrates transactionally to version 2, preserving version-1 guests and adding a guest-linked `workflows` table. It stores the current menu, workflow revision, recommendations, and a digest of saved profile/mood/craving. Original image bytes are not persisted. Clear-all deletes only the current guest's workflow; expiration cascades through foreign keys.

New same-origin routes (existing guest cookie, Origin/custom-header/JSON/body-size guards apply):
- `GET /api/menu`: current workflow envelope, state/workflow revisions and stale-context status.
- `POST /api/menu/extract`: explicit bounded data-URL image extraction; successful nonempty output replaces the current menu as unreviewed. Failure preserves prior work.
- `PUT /api/menu`: save the editable menu and mark it reviewed; invalidate old recommendations.
- `POST /api/recommendations`: requires a saved reviewed menu; reads saved guest context, filters known explicit conflicts and comparable over-budget items, then validates model-selected IDs and exact source evidence. Names, prices and cautions are server-composed from canonical data.
- `DELETE /api/menu`: clear only the guest's menu/results; preserve profile/craving.

Every write carries `menu_revision` and `state_revision`; both are checked before and after inference. No database transaction stays open during an upstream request. A per-guest in-process guard rejects overlapping model requests (429) and always releases after success/failure. This is a single-worker local foundation, not public abuse protection. Model requests use bounded timeouts/responses and strict final JSON/model/finish validation; errors do not echo upstream responses or secrets.

Reviewed catalogs support 1–500 named dishes; a single photo-extraction response remains limited to 40. Prices must be finite/nonnegative numbers or null. A dollar sign alone establishes USD for that menu; other currencies require their literal ISO code, and different/unknown currencies are never silently converted. Unknown-price candidates can appear with unverified-budget warnings, but comparable known over-budget dishes are excluded. Common term mappings are incomplete and conservative, not an allergy-safety or religious-compliance assessment. Every suggestion requires confirmation with staff.

Browser inputs support JPEG/PNG/WebP up to 10 MB and 40 megapixels, normalized to a metadata-free JPEG at most 2400px on the longest edge. The API independently verifies actual JPEG/PNG/WebP bytes, single-frame images, a 3.8 MB decoded-byte cap and a 20-megapixel cap; browser-normalized images are below that pixel cap. The inherited request-body cap remains 5 MiB. No remote image URLs, PDFs or website fetching are accepted in this stage.

Profile `currency` is optional and uppercase three-letter; existing profiles default to USD for budget comparison, consistent with the previous USD budget field. Food mood alone can support a craving match; free text is not required. Feedback is not used for learning.

Full route/data shapes are documented in `docs/step-2-contract.md`. Ordinary Python/browser tests mock upstream responses; explicit `npx playwright test --config playwright.ai.config.cjs` calls real configured services using a synthetic fixture. Do not run it accidentally in CI or with private inputs. The class endpoints still use unencrypted HTTP, and public deployment/actual-host connectivity/Docker runtime/physical-phone checks remain separate unverified concerns.


## Step 3 additions

`POST /api/menu/import` uses the same guest/revision, JSON, Origin and custom-header protection as photo extraction. Public HTTP/HTTPS documents are fetched by a bounded, DNS-pinned transport with validated redirects, no browser cookies/auth or proxy-environment use, and private/internal target denial. Discovery follows only a bounded set of actual same-origin menu anchors; it is not a crawler or JavaScript browser. See `docs/step-3-contract.md` for the full behavior and limits.

Readable HTML/plain text and text PDFs use `settings.menu_text`, explicitly selected by `FORKCAST_MENU_TEXT_SERVICE`, with text-only messages, extraction mode and exact source evidence. This applies to durable jobs, legacy URL import and PDF-upload compatibility; the deterministic Din Tai Fung adapter is unchanged. PDF processing uses pinned `pypdf` in a resource-bounded subprocess, with no script/link execution. Direct menu images and uploaded photos independently reuse validated VISION extraction. Selection does not bypass blocked sites such as IHOP, JavaScript requirements or CAPTCHA; only readable public documents are supported. The downloaded source bytes are not persisted. Imported menu facts carry server-owned requested/final URLs, document type and discovery state; review saves preserve provenance, while explicit manual replacement removes it. No selector-related storage migration is needed.

Per-guest model locking covers fetch, parsing and inference, plus a two-slot global import cap. No database transaction remains open during this work. Final revision checks reject results after another tab saves or clears. Class model/website failures remain sanitized and do not erase a saved menu. Health advertises import support but never fetches websites or calls models. Browser-only preview retains save/open/remove links without importing.

These are local single-worker controls, not a public production abuse-management system. Do not deploy without the existing HTTPS/session/persistent-storage controls and further resource/rate controls. Scanned PDFs, login/CAPTCHA and JavaScript-only websites require direct readable URLs or the existing photo/manual fallback. Run `uv pip sync --python .venv/bin/python requirements-dev.txt` after pulling this checkpoint so the PDF dependency is installed.


## Large-menu jobs and compact review

The normal Read actions now use `POST /api/menu/import-jobs`, with GET status/reconnect and explicit cancel/retry endpoints. See `docs/large-menu-contract.md` for the exact payloads, state machine and independent catalog/display/extraction/ranking limits. `POST /api/menu/import` remains a legacy-compatible synchronous endpoint with its smaller limits; existing integrations need not migrate immediately.

Schema 3 adds guest-owned durable job rows and an active-job uniqueness index, preserving existing guest/workflow rows. Back up an existing SQLite database before upgrading. Keep the single-worker startup configuration; orphaned jobs become interrupted and require explicit retry rather than resuming model calls on startup. Clearing this guest's saved data also removes its cached job text/results; late workers must not resurrect the data.

The job path supports larger bounded documents and page-by-page selectable-text PDF extraction. Metadata and each page run in isolated subprocesses with the existing parser diagnostics, memory/CPU/decode/output guards. Partial page/batch failures remain visible through review and recommendations. A complete processing status is not an inventory guarantee for an entire website. JavaScript-only menus, access restrictions, location selection and image-only PDFs remain real limitations.

Original downloaded bytes are not stored. Bounded extracted public text and verified results are cached privately in SQLite to retry only failed/unattempted work. This cache and backups are not encrypted at rest. Global import slots and per-guest model locks span the job; network/model work never holds a database transaction. Final publication atomically checks the original guest/state/menu revisions and cancellation flag.

Run the large-menu manual checklist separately from older checkpoint checklists. Executed evidence belongs in `docs/large-menu-verification.md`; passing an earlier stage does not verify the extension.


## Step 4: review-linked soft preferences

Schema 4 adds a foreign-key-cascaded `personalization` table with guest-owned canonical reviews, evidence-backed preferences, and an independent revision. The existing guest-state feedback array remains a legacy-shaped mirror; unchanged entries preserve canonical IDs/source snapshots across older-client state saves. A new menu does not rewrite a past meal's snapshot.

See `docs/step-4-contract.md` for endpoint payloads and lifecycle. All new mutations check both guest-state and personalization revisions. Linked review creation additionally checks the current reviewed menu revision/item; client-supplied provenance is not accepted. Review edits/deletes invalidate derived tastes. Reset preferences preserves reviews; clearing history removes its derived tastes. Clear-all, expiry, model failure and stale responses cannot resurrect deleted journal data.

Current review saves automatically analyze that one saved review and activate grounded soft tastes after persistence; there is no separate Suggest/Confirm click. A failure preserves the saved review and an explicit retry performs learning only. Analysis sends bounded eligible saved note text to the explicitly selected personalization service (vision with text-only input in team start), never meal photos or hard-profile fields. Page loads, profile saves, review deletion and reset do not call AI. Proposed terms and evidence must be literal source substrings tied to provided review IDs. Sensitive-context checks apply to the complete originating note, not just a model-chosen excerpt. Legacy pending suggestions do not affect ranking. Active tastes retain the internal confirmed status for compatibility, not as a claim of manual approval; editing/removing tastes remains available; likes/avoidance remain soft and do not override deterministic explicit restrictions.

Model work is guarded per guest, bounded and outside database transactions; the original versions are rechecked before persisting late results. Lazy legacy initialization must be atomic with its guest snapshot, including concurrent first reads, clear and legacy replacement. Backend health now reports schema 4 and implemented preference learning, not live model availability. The public JavaScript module is allowlisted; backend sources and stored data remain private.

Use the step-4 manual checklist and executed verification report alongside earlier regression checklists. Clean-source setup, live-service samples, and physical-device/deployment checks are different kinds of evidence.
