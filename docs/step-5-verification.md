# Step 5 verification — optional accounts

## Outcome and boundary

Built-in email/password registration, sign-in/out, retained guest mode, explicit new-account-only guest transfer, and account-owned workspaces are implemented. No email service, verification/recovery, social login, account administration, public deployment, commit or push was added in this stage. Email is an unverified identifier. The local HTTP server is for loopback/sample testing, not production authentication.

## Clean-source execution

Verified source snapshot: `forkcast-fresh-29da191e74`, 143 application/source files before this report was added. It excluded private `.env`, real SQLite data, installed dependencies and generated artifacts. New Python/Node environments installed the locked dependencies, and dependency compatibility passed. This was a clean local source snapshot, not a new remote checkout of unpushed changes.

| Layer | Actual result |
| --- | --- |
| Backend validation/storage/auth/security/mocked-model regressions | 549 passed |
| Node unit/transport/packaging tests | 29 passed |
| Browser UI / synthetic-response tests | 216 passed |
| Actual Python/SQLite API and Chrome tests, isolated disposable account database | 18 passed |
| Real process restart, saved guest/menu persistence | Passed |
| Syntax and diff whitespace checks | Passed |

The installed Python 3.12 environment uses locked `argon2-cffi==25.1.0`, `argon2-cffi-bindings==26.2.0`, `cffi==2.1.1` and `pycparser==3.12`; existing pins were preserved. Requirements were compiled with the Python 3.11 target. One existing Starlette/httpx TestClient deprecation warning remains. Docker context/source packaging was tested; a Docker image build/runtime was not performed.

## Actual account/browser/process integration

The independent sample-account process probe `forkcast-accounts-process-64c3762b96` passed with model services disabled:

- Guest craving and canonical review transferred into a new account.
- Account/session, saved state and canonical reviews survived an actual server process restart.
- An independently authenticated HTTP session restored the same account workspace.
- Logout changed identity; an obsolete workspace nonce could not access the new guest context.
- Clearing saved data preserved the account while deleted reviews remained deleted after another restart.

Actual Chrome plus API tests on a separate model-disabled server passed registration without automatic import, explicit source-linked guest transfer, old-guest bearer invalidation, independent-session restoration, logout/revocation, and a real UI Create account → save profile → Sign out → Sign in → restored profile flow. Screenshot/geometry checks covered desktop and 320px; the broader UI suite covers additional widths. The sample email was intentionally long to exercise wrapping. Screenshots were inspected; native narrow-select placeholder truncation was not treated as evidence of broken account functionality. Physical-phone/Safari checks remain manual.

Account-creation live tests require `FORKCAST_ACCOUNT_TESTS=1` and an isolated disposable database. They intentionally do not run by default on the user's database because they create persistent synthetic account rows. Model calls were not necessary for this stage's account checks; existing model behavior is covered by regression/mocked transport tests, not a new claim about current upstream availability.

## Independent reviews and regression fixes

Independent backend review passed 95 auth tests plus 52 additional checks, including 23 revoked-session routes, 23 anonymous raw-account-seed attempts and six security-header/error cases. A delayed Analyze request after A logged out/B registered returned 401 and did not populate B. Independent frontend review passed seven adversarial browser checks of identity-first bootstrap, late-response fencing, dirty input/photo preservation, expired-session locking, cross-tab notification and BFCache behavior. No new blockers remained; these scoped reviews are not production security certification.

The backend implementation also identified a revoked import worker's secondary HTTP 401 while trying to finalize an error receipt. A separate fix agent first reproduced both successful-fetch and source-error variants, then added a narrow 401-only cleanup guard. Both new regressions and 140 focused auth/import tests passed; the final 549-test clean-source run includes these tests. Revoked workers cannot publish a menu or failure receipt; normal reauthentication/job recovery exposes an interrupted receipt.

The existing dashboard photo test checked lazy-image decoding immediately after visibility, which was reproduced on the baseline as well. It now polls actual completed decoding instead of assuming visibility means decoded; no arbitrary fixed delay was added. Stale-revision feedback now mentions ordinary saved-data changes as well as identity/session changes, retaining the reload/input-preservation/no-AI-retry boundary. Legacy live health expectations were updated for `accounts:true` without weakening saved-data isolation checks.

## Local installation handoff

The known port-8014 worker was gracefully stopped after a consistent SQLite backup, then a second final backup was taken after shutdown. Backups are retained outside Git under `~/.local/share/forkcast/backups/`, directory 0700 and files 0600. Private record contents were not displayed.

Started the updated single-worker app at `http://127.0.0.1:8014`. Read-back health confirmed schema 5 and `features.accounts:true`. A read-only comparison against the final pre-upgrade backup verified all existing guest, workflow, personalization and import-job rows were preserved.

All 14 ordinary real-backend browser tests passed on this updated listener. Four account-creation tests were deliberately skipped there; all 18 tests passed in the isolated disposable database above. No user account was silently created or guest workspace silently transferred. Keep the existing hostname/cookies; hard-refresh old tabs before using the new account controls.

## Manual acceptance and remaining work

Use `docs/step-5-manual-tests.md`, which contains sample A/B accounts, transfer/no-transfer flows, cross-session and stale-tab checks, failures/throttling, security inspection, clearing/restart tests, responsive/keyboard checks and existing dining regressions. Do not reuse a real password or send private health details/photos to class AI services.

Public HTTPS hosting, shared deployment/persistent storage, deployed-host model connectivity, verification/recovery email, production abuse controls, physical-device camera/Safari checks and a production security audit remain outside this stage. Separate local installations do not share accounts/databases. Signing out starts a fresh guest workspace; transfer saved guest work during new-account creation if it should belong to that account.
