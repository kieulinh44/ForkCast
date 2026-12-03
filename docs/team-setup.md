# Shared team environment and local start

Use this workflow for every teammate's local ForkCast installation. It standardizes Python, production dependencies, service URL/model identities, and local launch defaults—not provider uptime. Separate local installations still have separate SQLite data, accounts and browser sessions. No Hermes installation is required.

## 1. Use the same source and Python

Work from the repository root on the team's agreed Git commit. Record it with `git rev-parse HEAD` when comparing results. Use **Python 3.12**, as specified by `.python-version` (the checker validates the actual interpreter's major/minor, not just this file).

macOS/Linux:

```sh
uv venv --python 3.12 .venv
uv pip sync --python .venv/bin/python requirements-dev.txt
```

Windows PowerShell:

```powershell
uv venv --python 3.12 .venv
uv pip sync --python .venv\Scripts\python.exe requirements-dev.txt
```

Both requirements files contain resolved pins; the team checker compares installed production packages with `requirements.txt`. Sync through the explicit interpreter so a different activated environment cannot receive the dependencies accidentally. Dependency installation may require network access; the checker itself does not.

## 2. Obtain the private team template

Ask the team lead privately for **`.env.team.example`** and place it at the repository root. It supplies the common TEXT and VISION service URLs/models, with API keys blank. The lead distributes this artifact privately; it is ignored by Git and **cannot be downloaded from GitHub**. The public `.env.example` deliberately has blank service values. Neither template publishes real credentials.

For a new installation:

```sh
.venv/bin/python scripts/team_setup.py init
```

On Windows use `.venv\Scripts\python.exe` instead. `init` uses the private template when present, otherwise the blank public template, and creates `.env` only if it does not already exist. Fill the required VISION settings and assigned key in `.env` privately. The current all-vision profile does not require TEXT settings; keep any existing unused values rather than rewriting them. Different assigned accounts may use different keys; keys are not hashed into the shared profile or published.

**Existing installation? Keep your existing `.env`.** Running `init` will not overwrite it. If the checker flags an endpoint/model mismatch, manually correct only those URLs/models against the private template; fill any missing assigned keys privately. Do not replace the whole file or discard local data/settings. The helper never rewrites existing `.env` bytes.

## 3. Run the offline team check

```sh
.venv/bin/python scripts/team_setup.py check
```

The check verifies:

- Actual Python major/minor is 3.12.
- Installed production dependencies match `requirements.txt` pins.
- The VISION triplet is present: `FORKCAST_VISION_BASE_URL`, `FORKCAST_VISION_MODEL`, and `FORKCAST_VISION_API_KEY`. Photos always require VISION. TEXT's corresponding triplet is required only when a shared menu-text, recommendation or personalization operation explicitly selects text.
- Each required service's URL/model identity matches the credential-free hash in `config/team-environment.json`. The hash covers endpoint and model identity, **not the API key**.
- No required service setting has a conflicting process-environment override, including an explicitly blank override. Identical overrides are not a conflict. Remove stale shell/IDE overrides from the launching environment instead of sending anyone the values.

Unused TEXT settings—including missing values, differing model aliases, invalid old URLs or stale process overrides—do not block an all-vision launch. Their report is `required: false, checked: false`; this is not a claim that the unused endpoint is valid. If any shared operation selects text, its triplet and conflicts are strictly checked again. Do not disable the active VISION checks to bypass an error.

Reports name offending variables without exposing their values. Shared local defaults take effect in the launch environment; the report lists names of overridden defaults, not their former values.

**This is offline: no network requests, model inference or database calls.** A passing check establishes local configuration alignment only. It cannot establish provider availability, authorization, key correctness, response quality or future uptime. It does not repair a stalled TEXT endpoint.

## 4. Start the canonical team app

```sh
.venv/bin/python scripts/team_setup.py start
```

Open `http://127.0.0.1:8014`. Keep this terminal open; Ctrl+C stops the foreground app. The launcher checks the team environment before starting a single Uvicorn worker, binds only `127.0.0.1`, and disables the access log. Stop an existing listener gracefully before starting another on the same port; do not kill an unrelated process. For an alternative test port:

```sh
.venv/bin/python scripts/team_setup.py start --port 18015
```

A different port alone does not isolate the database. Keep synthetic tests separate from private workspaces/data.

`npm start` is a convenience alias for `python scripts/team_setup.py start`, not a Python environment installer. First activate the correct 3.12 environment:

```sh
# macOS/Linux
source .venv/bin/activate
npm start
```

```powershell
# Windows PowerShell
.venv\Scripts\Activate.ps1
npm start
```

If activation is restricted by local shell policy, use the explicit interpreter commands above instead of changing security policy just for this alias.

### Explicit shared service roles

`config/team-environment.json` supplies explicit `local_defaults` to the child process:

- Menu-text selector: `vision`, receiving extracted HTML/plain text and readable PDF text, including durable jobs and legacy compatibility paths.
- Actual menu photos and direct image links: always VISION, independently of the menu-text selector.
- Recommendation selector: `vision`, with text-only saved reviewed-menu/context messages for every menu source.
- Personalization selector: `vision`, with text-only eligible review notes after an explicit new/edit review save.
- Secure cookies: false for local HTTP; insecure LAN access: false; allowed hosts: the local/test allowlist `localhost,127.0.0.1,testserver`.

These defaults override old selector/default settings for this launch without modifying `.env`; overridden names are reported. They are intentional independent role selections, **not automatic fallback**. `FORKCAST_MENU_TEXT_SERVICE=vision` selects the existing VISION service for text-only website/PDF extraction; changing ranking/learning alone does not change menu extraction. The sanitized check report and health expose `menu_text_service`, `recommendation_service` and `personalization_service` as role names only. No automatic retries, weaker source verification or provider repair are introduced.

Only readable public documents are supported. Selecting VISION cannot make a blocked site such as IHOP return an accessible menu, execute JavaScript, bypass CAPTCHA/sign-in, or read a scanned PDF. Use an accessible direct menu document, photo or manual entry instead. Only required services are identity-checked; with the current roles this means VISION, not unused TEXT. The supplied course guide reserves port 9000 for Hermes agentic use; ForkCast's basic text/vision processing belongs on the approved port-9001 application service. Do not change a valid Qwen configuration just to match an unused DeepSeek model alias. Private values are never published.

Storage, migrations, guest isolation, optional account behavior and privacy limits are unchanged. Keep the same database and browser/hostname to retain guest work across restarts. Account restoration requires the same backend/database, not another teammate's installation. Existing class model HTTP transport remains unencrypted: use sample menus, notes and photos, never sensitive dietary/health details.

### Advanced manual mode is different

Direct `python -m uvicorn backend.main:app ...`, Docker and low-level `Settings.from_env` retain their original precedence: process environment overrides `.env`, and absent menu-text/recommendation/personalization selectors default to `text`. The public `.env.example` explicitly selects `vision` for all three, but an older existing `.env` is never rewritten. Each selector strictly accepts only `text` or `vision`; a missing/unavailable selected service fails rather than contacting the other. Manual mode does not automatically apply the canonical team profile/checker. The README retains explicit manual selector instructions; they are not equivalent to `team_setup.py start`. The separate HTTPS classroom-demo launcher has its own security and data boundary; do not restart it or change its defaults silently.

## Comparing teammates and reporting failures

Share the **sanitized JSON emitted by `check`**, the Git commit, the command used, and a short description of the failed action. Do not share `.env`, `.env.team.example`, API keys, raw process environments, databases, backups or private workspace records. Check reports do not certify providers are live. Review any screenshot or attached file before sharing.

- **Wrong Python/pins:** use the explicit 3.12 environment and sync command above, then rerun the check.
- **Missing service settings/identity mismatch:** consult the private template and assigned key privately; preserve the existing `.env` and correct only the flagged settings.
- **Conflicting process override:** remove the named stale variable from the launching shell/IDE, including blank variables, then check again. Do not paste its value into chat.
- **Defaults overridden:** expected when old selectors/local defaults differ; team start applies the shared manifest values without rewriting the file.
- **Check passes but AI fails:** configuration identity is not live inference. Preserve saved work and report the action/selected role; do not repeatedly click, re-upload as an outage fix, or silently switch providers.

The separate opt-in `.venv/bin/python -m backend.check_endpoints` makes real synthetic network/model requests; run it only when intentionally diagnosing live connectivity. It is not part of team setup/check/start validation, and a previous success is not a current availability guarantee. See [backend documentation](backend.md) and [recommendation troubleshooting](recommendations-troubleshooting.md).

Never use `python -m http.server` at the repository root: it can expose ignored secrets and databases. The restricted browser-only preview is a separate mode, not the canonical team backend.
