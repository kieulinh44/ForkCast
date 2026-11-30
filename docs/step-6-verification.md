# Step 6 — verification and remaining acceptance checks

Verified on November 29, 2026. This stage supplies a protected temporary classroom web demo, not production hosting, an App Store app, permanent availability, or physical-phone certification. No Step-6 commit/push or paid hosting resource was created.

## Implemented boundary

- Separate loopback demo backend and persistent sample SQLite database; the ordinary port-8014 application and its database are not tunneled or copied.
- Shared native browser authentication before pages, assets and API routes, plus existing independent ForkCast guest/account identity protections.
- Private generated access files, exact assigned tunnel hostname, verified HTTPS certificates, loopback-only proxy trust, and Secure cookies.
- Start/status/stop supervisor with a held port reservation, concurrent-start lock, exact live UID/start-time/full-command matching, and private run-specific shutdown receipts. Unconfirmed shutdown blocks restart and never reports URL closure just because the supervisor exited.
- Canonical script paths/interpreter options work with identity checking. The reserved socket permits owned TIME_WAIT reuse without SO_REUSEPORT. No arbitrary listener is killed.
- Both normal and fallback health reads are size bounded. Readiness is rechecked against the retry deadline before publication. The 90-second retry window is not a hard wall-clock guarantee across in-flight socket operations and cleanup.

## Executed evidence

| Check | Actual result |
|---|---|
| Backend regression suite | 602 passed |
| Launcher lifecycle/security tests | 65 passed; mocked external processes/network/ports |
| Combined Python run | 667 passed, one existing Starlette/TestClient deprecation warning |
| JavaScript unit tests | 32 passed |
| Clean-source browser-only UI suite | 216 passed |
| Clean-source actual-backend browser/account suite | 18 passed on rerun; the preceding run passed 17 and failed one intermittent catalog reload/search check (see caveat below) |
| Clean-source setup | New Python environment, locked Python dependencies, dependency check and npm ci passed; no private .env, database, node_modules or Hermes configuration copied |
| Clean-source actual process restart | Saved guest profile and reviewed menu survived restart; clear persisted |
| Public HTTPS acceptance suite | All 5 passed together, including explicit real model actions |
| Public model flow | Synthetic image produced 5 dishes; reviewed-menu recommendations worked; saved review explicitly analyzed, lemon taste confirmed, and recommendations produced from a different current menu |
| Actual demo lifecycle | Start/status, verified stop, URL/code rotation and saved sample account/review restoration exercised across actual supervisor/tunnel/backend restarts |
| Ordinary application | Port 8014 remained healthy after demo shutdown; demo uses separate storage |
| Visual check | Actual HTTPS 320px profile screenshot inspected; no clear blocking layout/overflow defect. This is not a physical-device check |

The independent gate/proxy/isolation security review found no blocker: its focused suite passed 102 tests and 32 separate in-process checks. Its independent lifecycle review found two issues: valid invocation spellings were not recognized by status/stop, and failed child reaping could still be reported as successful shutdown. These were repaired with regression tests, followed by the final launcher/combined suites and actual lifecycle checks above. The original reviewer did not independently rerun the final fixes; do not describe that earlier verdict as final-version lifecycle approval.

## DNS and harness failures — not hidden

New Quick Tunnel hostnames intermittently failed normal system DNS in Node/Chrome. Automated public tests used an explicitly supplied, independently resolved public IPv4 destination. Chrome retained the real HTTPS hostname; Node's callback AND promise lookup paths were overridden only for that assigned hostname. Playwright's dual-stack API client uses the promise resolver, so changing only dns.lookup was insufficient. Three isolated JavaScript regressions cover the child-process preload, promise lookup and rejection of loopback destinations.

This is a test-process-only workaround, not a system DNS change, simulated API response, TLS bypass or proof that another device/network can resolve the URL. The real edge/gate/app/model requests and original Host/SNI/certificate verification were retained. A physical phone and the class network still need the manual checks below.

Other investigated failures included a test client inheriting valid gate credentials in its supposedly unauthenticated context, abbreviated cookie-header access, a restart probe racing initial guest bootstrap, and a busy socket immediately after an older supervisor stopped. The harness now isolates missing credentials, reads full response headers, awaits app initialization and uses safe socket-address reuse. A legacy supervisor without a shutdown receipt correctly produced an unconfirmed-shutdown warning when stopped by the newer CLI; later new-version lifecycle checks used matching receipts.

## Reproduce

From the repository root, after the README setup:

```sh
.venv/bin/python -m pytest tests/backend tests/test_demo_launcher.py -q
npm test
npm run test:ui
# Use a disposable backend/database for account-creating live tests:
FORKCAST_ACCOUNT_TESTS=1 FORKCAST_LIVE_URL=http://127.0.0.1:<sample-port> npm run test:live

# Only against an intentionally running sample demo:
FORKCAST_DEMO_ACCESS_FILE="$HOME/.local/share/forkcast/demo/access.json" \
  npx playwright test --config playwright.demo.config.cjs
# Explicitly opt in to real class-model calls:
FORKCAST_DEMO_ACCESS_FILE="$HOME/.local/share/forkcast/demo/access.json" \
  FORKCAST_DEMO_AI=1 npx playwright test --config playwright.demo.config.cjs
```

Default public tests intentionally skip the model test. If system DNS fails, an independently resolved global IPv4 may be provided through FORKCAST_DEMO_RESOLVED_IPV4 for this test process only. Do not copy a stale address blindly or disable certificate checking. No credentials belong in command arguments, logs, screenshots, source control or this report.

## Known remaining regression caveat

One clean-source live run failed the 500-dish catalog test after reload: a search was cleared during startup and the single Edit locator consequently matched ten rows. The unmodified full live suite subsequently passed all 18 tests, and diagnostic-only isolated repeats passed 20 plus 100 times. No production frontend fix was made, and passing repeats do not establish that this intermittent behavior is resolved. The report retains the failed attempt separately. Watch for a disappearing search immediately after reload; let startup finish and retry the search if it occurs. This is a known remaining bug/testing risk, not evidence of a fully bug-free app.

## Still manual / not claimed

- Actual iPhone/Android access, cellular/classroom network resolution, camera/gallery permissions/cancellation and Safari behavior.
- Independent teammate/professor installation and acceptance; the clean-source run used a new environment on the implementation Mac, not a second person's computer.
- Docker execution, Windows launcher support, production security certification, load testing and durable public deployment.
- Guaranteed AI service uptime, correctness on every restaurant menu, allergy safety or cross-contact verification.
- End-to-end encrypted AI transport: the unchanged class model endpoints use HTTP. Use fictional profiles, nonpersonal sample images and sample notes only.

Use step-6-manual-tests.md for demo-specific acceptance, manual-bug-checklist.md for the complete dining workflow, and step-5-manual-tests.md for account edge cases. Perform destructive clear/stop tests last. The README documents the operating limitations and private access procedure.
