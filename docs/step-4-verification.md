# Step 4 verification

Verified November 29, 2026. This stage adds saved-context personalization, not model training, accounts, or public deployment. No commit or push was performed.

## Reproducible clean-source check

The uncommitted application was copied into a clean source snapshot, excluding private configuration, databases, dependencies and generated artifacts. This is **not** a fresh remote checkout: these changes have not been pushed.

Snapshot: `forkcast-fresh-9e8e234bf3` (130 source files). New Python environment and locked Python/Node dependencies installed successfully, dependency compatibility passed, and the restricted preview was tested separately from the actual backend.

| Verification layer | Result |
| --- | --- |
| Backend validation, storage, security and mocked-model tests | 452 passed |
| JavaScript unit tests | 22 passed |
| Browser preview / synthetic-API tests | 179 passed |
| Browser against actual Python/SQLite backend | 14 passed |
| Same guest across actual backend process restart | Passed |
| Secret/configuration/data exclusions | Passed |
| JavaScript syntax and `git diff --check` | Passed |

A nonfatal Starlette/httpx TestClient deprecation warning remains. Docker source-packaging tests pass; no Docker image build is claimed.

## Real class-service checks

Five opt-in live tests passed against a separate temporary database before the final frontend startup guards, using only sample notes, a synthetic menu photo and public restaurant menus:

- Actual Qwen photo extraction → editable review → DeepSeek recommendations.
- Browser photo/review/generate flow.
- Public HTML menu → mandatory review → source-grounded ranking.
- Large DTF menu: 90 imported entries, 4/4 source batches completed, no failed batches, 90 eligible dishes screened and 40 shortlisted, with a grounded recommendation. This verifies processed-source coverage, not the restaurant's entire inventory. Exact extraction counts can vary.
- Saved review **Lime garlic lentils** → explicit Analyze → three pending tastes → explicitly confirmed **lime** → a different restaurant's current-menu **Lime garlic bean bowl** recommendation. One Analyze and one ranking request were observed; saving and confirmation did not call AI.

The class endpoints use unencrypted HTTP. These checks do not authorize sending private health information, personal photos, or real private journals to them.

After the final startup fixes, the individual real Step-4 browser/model flow passed again in 6.4 seconds with three suggestions, explicit lime confirmation, one current-menu recommendation, one Analyze and one ranking call. A later full five-test attempt **did not complete**: the DTF import reported four unverified source batches and the command hit its 600-second limit. This is not recorded as another five-test pass. Subsequent small endpoint probes passed for both services (text 43.072 seconds; vision 0.888 seconds). The latest complete five-test pass remains the earlier run; no validation was weakened to force a result.

## Persistence and privacy regressions

A separate synthetic HTTP/SQLite process probe (`forkcast-learning-process-28f6511022`) passed:

- Confirmed tastes, supporting history and recommendations survived an actual process restart.
- Deleting the source review removed dependent preferences and invalidated recommendations; deletion survived another restart.
- GET, reload and restart did not trigger AI. Exactly two fake model calls occurred, from explicit Analyze and recommendation actions.

An independent backend rereview passed 48 focused tests and 10 additional isolated probes, including:

- Lazy personalization/workflow snapshots racing with clear or legacy replacement cannot resurrect obsolete reviews.
- Concurrent initial reads serialize without uniqueness errors or deadlock.
- Sensitive context in the **full originating note**, including beyond character 1000, cannot be hidden by choosing a harmless-looking short quote. Filtering happens before selecting the newest 20 eligible reviews and truncating model inputs.
- Stored pre-fix sensitive preferences cannot be confirmed or used in ranking.
- All-excluded Analyze does not call a model, change revisions or erase existing data.
- SQLite write transactions do not span model I/O. A state change during inference causes HTTP 409 rather than a stale preference/recommendation publication.

## Integration fixes exercised

- Same-menu-revision refreshes retain catalog search and expanded editors rather than replacing clean editor state.
- The ranking prompt offers `learned` only when confirmed tastes are actually present. A real-service diagnostic reproduced unsupported learned tags for guests without confirmed tastes; the regression was fixed without weakening source/tag validation.
- Offline-save and import-job tests wait for the initial GET-only job-status check before measuring an explicit action. They no longer confuse startup traffic with retries; the actual offline-save and no-retry assertions remain intact.
- Sample screenshots were inspected at desktop/mobile widths, with 320px overflow/keyboard coverage in automated tests. A suspected skip-link overlay was checked against live DOM geometry: its unfocused bounds were above the viewport and the 390px document had no horizontal overflow. No accessibility-link removal was made.

## Handoff status and limits

- Independent frontend review reproduced two startup blockers despite passing suites: delayed initial personalization could hide a newer legacy-saved review, and initial confirmed-context publication could discard an in-flight recommendation response. Initialization now owns the shared write lock until canonical history/context is ready; menu import recovery waits outside that lock. Seven regression/preservation tests were added. The clean-source counts above are for these fixes. Independent frontend rereview passed with no blockers: 61 mocked Chrome tests, two personalized-pipeline tests and one additional strict-validation probe. All seven new startup regressions passed; unsupported learned output without confirmed context still returned HTTP 502 with zero persistence writes.
- Local-app handoff completed with user approval: private SQLite backup created before startup and retained outside the repository under `~/.local/share/forkcast/backups/` (backup file 0600, directory 0700, copy integrity verified). There was no listener on port 8014 when checked, so no process needed stopping. Started the updated app on `127.0.0.1:8014`; read-back health confirmed schema 4 and preference learning enabled. All 14 real-backend browser tests then passed on that listener using separate sample guests.
- Physical-phone camera/Safari testing, public HTTPS deployment, accounts and cross-device identity remain separate later work.
- Use `docs/step-4-manual-tests.md` for concrete acceptance actions and failure signals after the updated local app is started.
