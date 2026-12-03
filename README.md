# ForkCast

**Your table, your taste.** A restaurant-menu assistant built for the MBAX 6418 group final project.

**Contributors:** Linh · Jamie · Jana · Kelly · Mirina

## What the app does

ForkCast helps you choose a dish from a restaurant menu. The main flow is **Cravings → Restaurant menu → Dish recommendations**: tell the app what you want to eat, add the restaurant's menu, and get suggestions matched to your tastes, dietary needs, and budget. Taste profile and Meal history support the main flow.

## Features

- **Cravings** — choose a food mood (Comforting, Hearty, Refreshing, Light, Adventurous), describe what you want, or both.
- **Restaurant menu** — read a menu from up to 6 photos (JPG, PNG, WebP), a public restaurant link or linked menu document, or enter dishes manually. Extracted dishes are shown for review and editing before anything is saved.
- **Dish recommendations** — generated only from the saved reviewed menu, with a plain-language reason for each suggestion and quoted menu evidence. Unknown prices and currencies stay unknown.
- **Taste profile** — favorites, dislikes, dietary and religious requirements, allergies, spice tolerance, and a per-dish budget. Explicit restrictions always take priority.
- **Meal history** — newest-first reviews, search and restaurant filters, optional meal photo, and automatic taste learning from review notes.
- **Optional accounts** — email/password registration and sign-in with server-side sessions; guest mode remains available.

No AI request happens on page load. Every photo analysis, menu read, recommendation, or learning update is an explicit user action.

## Screenshots

![Home](docs/screenshots/home.png)
*Home — the craving-first starting point.*

![Cravings](docs/screenshots/cravings.png)
*Cravings — choose a mood, describe the craving, or both.*

![Taste profile](docs/screenshots/taste-profile.png)
*Taste profile — dietary needs, preferences, and budget.*

![Restaurant menu](docs/screenshots/restaurant-menu.png)
*Restaurant menu — review and edit the extracted dishes.*

![Restaurant menu saved](docs/screenshots/restaurant-menu-saved.png)
*Restaurant menu — reviewed dishes saved with their prices.*

![Dish recommendations](docs/screenshots/recommendations.png)
*Dish recommendations — suggestions from the reviewed menu with reasons.*

![Meal history](docs/screenshots/meal-history.png)
*Meal history — reviews with search, filters, and taste learning.*

![System status](docs/screenshots/system-status.png)
*System status — connection, storage, and service configuration.*

![Account](docs/screenshots/account.png)
*Account — sign in or continue as guest.*

![Home on mobile](docs/screenshots/home-mobile.png)
*Responsive layout on a phone-width viewport.*

## Run the app locally

Use **Python 3.12** (as specified in `.python-version`) and `uv`, from the repository root. See the [team setup guide](docs/team-setup.md) for the shared configuration, Windows commands, and troubleshooting — every teammate should use the same endpoints and models so results match.

```sh
uv venv --python 3.12 .venv
uv pip sync --python .venv/bin/python requirements-dev.txt
```

Obtain **`.env.team.example` privately from the team lead** and place it at the repository root. It contains the shared service URLs/models with blank API keys; it is ignored by Git and cannot be downloaded from GitHub. Then:

```sh
.venv/bin/python scripts/team_setup.py init   # creates .env only if it does not exist; never overwrites
# Fill your assigned API keys in .env privately
.venv/bin/python scripts/team_setup.py check  # offline validation of Python, dependencies, and service settings
.venv/bin/python scripts/team_setup.py start  # runs the app at http://127.0.0.1:8014
```

On Windows substitute `.venv\Scripts\python.exe`. `npm start` is equivalent to the `start` command above after activating the correct virtual environment.

The normal app runs on **127.0.0.1:8014** with one worker and no access log; `start --port 18015` selects a different test port. The server creates `data/forkcast.sqlite3` and upgrades older databases to schema 5, preserving guest state, menus, jobs, and personalization. Keep the database and use the same browser/hostname to keep the same guest data across restarts. Stop with Ctrl+C in the app's terminal.

> **Do not use `python -m http.server` from the repository root** — it can expose `.env` and the database. For a UI-only preview with no backend, use `python scripts/preview.py --port 18014`.

### Team configuration (endpoints and models)

The app uses the two course-provided **OpenAI-compatible services** (DeepSeek text and Qwen vision), configured server-side in the gitignored `.env`. All AI calls are `POST {base}/chat/completions` requests triggered only by explicit user actions.

| Use case | Service | When it runs |
| --- | --- | --- |
| Menu photo → editable dish list | Qwen (vision) | User reads a menu photo |
| Public website/PDF text extraction; direct image links | Selected menu-text role (team: VISION with text-only input); VISION for images | User explicitly reads a menu link |
| Dish recommendations with quoted menu evidence | Explicit recommendation selector (team: VISION, text-only) | User clicks Generate recommendations |
| Taste learning from saved meal-review notes | Explicit personalization selector (team: VISION, text-only) | After an explicit review save |

Photos always use VISION. Reading a website sends the page's readable text — no screenshots. The canonical team start explicitly selects **VISION for menu-text extraction, recommendations, and preference learning** with text-only messages; only the VISION service settings are required for the checker, and unused TEXT settings do not block startup. The course reserves port 9000 for Hermes agentic use; ForkCast's basic text/vision processing uses the approved application service on port 9001. The class services use **unencrypted HTTP** — use sample data, never sensitive dietary details or private photos.

## Check the class services

Run only when you intend to make small synthetic API requests:

```sh
.venv/bin/python -m backend.check_endpoints
```

It verifies the configured models are listed and gets complete answers from a harmless text prompt and a generated colored square, prints a sanitized report, and exits nonzero on failure. It does not send profiles, menus, meal photos, or credentials. System status → Refresh connection status checks the app, database, and configuration presence without calling either model.

## Tests

Install Node.js 22+ and Google Chrome for the browser tests, then:

```sh
npm ci
npm test                    # frontend state tests (32)
.venv/bin/python -m pytest tests/backend -q   # backend tests (751)
npm run test:ui             # browser-only preview on port 18014, simulated API failures
npm run test:live           # real backend on 8014, disposable sample guests
```

`test:ui` starts an isolated restricted browser-only preview using simulated responses only; it never touches a live workspace or calls AI. `test:live` exercises the real API and database with independent sample guests and clears their saved state afterward. Backend tests use temporary databases and simulated upstream responses. The optional [AI suite](playwright.ai.config.cjs) makes real model calls using the synthetic menu in `tests/fixtures/` and is not part of the ordinary test commands.

## Temporary class demo

For a classroom demo accessible from phones, use the Cloudflare Quick Tunnel launcher instead of paid hosting. Run the app on the presenting computer, keep the terminal open, and share the assigned URL/access code privately with the class:

```sh
.venv/bin/python scripts/demo.py start   # prints the URL and private access-file path
.venv/bin/python scripts/demo.py status  # verify it is running
.venv/bin/python scripts/demo.py stop    # close it afterwards
```

The demo runs on its own loopback port and private database (default `~/.local/share/forkcast/demo/forkcast.sqlite3`) — it never publishes your local data. The browser asks for username `demo` and the generated code. The URL changes on each restart and works only while the computer stays running, awake, and online. See [the plain-language guide](docs/demo-group-guide.md) for group and phone testing details.

## Privacy and known limits

- Guest data is stored per browser cookie in SQLite; clearing cookies starts a new guest and does not erase the old server record. Optional accounts restore their own workspace through server-side sessions. Separate local installations do not share data.
- Original downloaded pages, PDFs, and image bytes are not stored; reviewed menu facts and source URLs are. Menu photos are sent to the vision service only on explicit analysis; meal-review photos are never sent to AI.
- The class services use unencrypted HTTP, and SQLite/backups are not encrypted at rest. Keep `.env`, the database, and backups private. Use sample data.
- Scanned or image-only PDFs, JavaScript-only or blocked websites, and sign-in/CAPTCHA-protected pages may not be readable — use a photo, a direct readable document, or manual entry. ForkCast does not guarantee every restaurant website.
- Recommendations do not verify food safety, allergens, or religious compliance; confirm with restaurant staff.
- The feature contracts, verification reports, and step checklists are under [docs/](docs/), and the [architecture diagram](docs/architecture.svg) shows the full build.
