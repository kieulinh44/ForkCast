# Dish recommendations: readable context and service failures

## Context presentation contract

The recommendations page must present the restaurant/source/review status separately from labeled saved-context fields: craving, per-dish budget, favorites, dislikes, dietary requirements, allergies, and spice preference. Preserve explicit unknown/not-provided states, no-currency-conversion wording and the original source link/coverage notices. This is a readability fix within the current visual theme, not an aesthetic redesign.

Long values must wrap at narrow widths. User-provided text is plain text, never HTML. Saved allergy information is a restriction, not an allergy-safety certification. Keep the existing requirement to review/save the current menu before generating, and retain the existing account, revision and busy-operation checks.

## Why a successfully uploaded photo can still have failing recommendations

Menu-photo reading uses the vision service. Recommendations use the explicitly selected service with **text-only saved reviewed-menu records**: `FORKCAST_RECOMMENDATION_SERVICE=text` (default) selects the text endpoint; `vision` selects the already-configured vision-capable endpoint for text-only ranking. The same ranking path is used for photo-, manual-, and website-derived menus; the original JPG/PDF is not sent again for recommendation generation. This setting changes ranking only, not photo extraction, importing or preference analysis.

A service appearing in GET /models proves model listing/configuration, not that a completion can finish. App/database health is also not an inference test. Do not solve a text-service outage by repeatedly uploading the same image, replacing the saved menu, disabling restrictions, silently using another provider or inventing fallback recommendations.

## Safe user-facing failure categories

Recommendation errors should distinguish:

- **504 / timeout:** the selected ranking AI service did not respond in time. Keep the reviewed menu; retry explicitly later.
- **503 / unavailable:** the selected ranking AI service is unavailable. Saved work remains intact.
- **502 / unusable response:** the service response could not be validated against the reviewed menu. Do not display unsupported dishes or unsafe claims.
- **429 / busy:** another request or a service limit prevents completion. Wait before an explicit retry.
- **409 / changed data:** reload/review the stale state before trying to save/generate again; preserve drafts.
- **422 / invalid ranking input:** check saved menu/context, rather than blaming the original photo file.

Never echo raw provider responses, endpoint addresses, authorization headers, keys, cookies or model reasoning into the browser. A timeout may mean an upstream request is still executing even though the client stopped waiting; do not automatically retry or double-click Generate. Do not extend timeouts indefinitely as a substitute for fixing an unhealthy service.

## Loading/progress contract

While an explicit recommendation request is pending, show an accessible indeterminate loading bar and elapsed time. The service does not report reliable per-request progress, so do not invent a percentage or an estimated completion time. Loading feedback must not issue additional requests. Hide/reset the bar and stop its timer on success, error, clearing or invalidation; an old completion must not erase a newer request's feedback. Keep conflicting actions locked, prior saved results/menu intact and retries explicit. Respect reduced-motion settings.

## Investigation evidence for the reported failure

On working base commit 4585903, a read-only copy of the reported reviewed 21-dish photo menu was tested with a fictional regression profile matching the reported constraints. No original saved profile, journal, guest credential or photo was exported, and the original workspace was not modified.

- Local filters left four eligible dishes and excluded seventeen; the reviewed photo source was accepted by the shared ranking path.
- The real text-service request timed out after approximately 90 seconds, before response headers arrived; the backend classified it as 504.
- A separate model-list request returned 200 and included the configured model in approximately 0.24 seconds.
- A tiny unrelated synthetic completion also produced a read timeout at 20 seconds.

These observations establish a real upstream completion-availability/latency problem at the time of diagnosis, not that the original file type caused ranking to fail. They do not identify whether the upstream cause is queueing, model execution or another server problem. The later explicit service selection below restores application generation without claiming that DeepSeek recovered.

## Generation recovery: explicit class-service selection

A bounded differential probe tried the current request, a minimal compatible request, and explicit non-thinking template options against the original text service. All timed out before response headers. A streaming probe obtained headers but no completion event before its read timeout. By contrast, the existing configured Qwen service returned the exact expected synthetic final JSON with `finish_reason=stop` in about 1.3 seconds.

`FORKCAST_RECOMMENDATION_SERVICE` now selects `text` (default) or `vision` for recommendation ranking only. `vision` names the existing configured endpoint, **not an instruction to resend an image**. Both choices receive exactly the same saved reviewed-menu text and context for photo/manual/website/PDF-origin menus. Invalid selector values fail configuration validation. Extraction, importing and preference analysis are unchanged. There is no automatic failover, retry, invented local substitute, relaxed selection validation or new third-party provider. The selected role appears in health without contacting AI or exposing credentials.

The normal port-8014 app was backed up consistently, gracefully restarted with the explicit `vision` selection, and read back successfully. Its existing `.env` was not changed. Real browser-to-backend-to-Qwen generation checks then returned:

- Copied reviewed 21-dish reported photo menu, fictional reported $15/dairy context: **HTTP 200 in 0.759 seconds**, no matching selections, seventeen exclusions. This is a valid no-match result, not proof that the remaining dishes are allergy-safe. No restrictions were relaxed or substitutes invented.
- A separate two-item synthetic positive control: **HTTP 200 in 0.846 seconds**, one menu-grounded recommendation with a current allowed ID and listed $12 price; the $30 dish remained excluded.
- Each browser action made one recommendation POST containing revisions only; opening the page made none. Generated results matched a subsequent saved-workflow GET, progress stopped, controls recovered, and neither page had JavaScript errors or horizontal overflow. Screenshots were inspected at 320px and desktop width. This does not certify physical-phone/Safari behavior.
- The original user's saved menu was not replaced; diagnostics used isolated guests. Existing temporary demo processes need a separate intentional restart to adopt backend settings; a normal-app restart does not update the public demo or its URL.

Independent review found no security or logic blockers. Its two test-coverage suggestions were added: both service roles now exercise timeout/invalid-selection preservation, and an unconfigured selected vision role must return 503 without contacting text. All **24 focused routing/source tests passed**. Current backend regression: **639 passed and the same two baseline failures** listed below. Node state tests: **32 passed**. Actual normal-app live suite: **14 passed, 4 account-creating cases intentionally skipped**. Source-independent tests now exercise both explicitly selected services; no raw image or original URL is needed for ranking. No commit/push was performed.

## Regression verification

`tests/backend/test_recommendation_source_independence.py` adds nine synthetic protocol checks across photo/manual/website sources: eligible saved facts are ranked through the text service; timeouts make one call and do not publish/modify the menu; invalid selections are rejected instead of replaced with invented results. These are offline tests, not evidence of a recovered live model service.

The initial complete backend run returned 624 passed and two failures. Both failures were independently reproduced in a secret-free archive of unchanged commit 4585903:

1. The auth-route coverage matrix omits the newly added `/api/menu/import-upload` route.
2. A photo-extraction protocol assertion still expects 4096 output tokens, while the newer extraction implementation requests 16384.

Neither was introduced by this readability/error-handling change. Do not describe the full backend suite as entirely green. No unrelated production/backend policy is weakened to hide those baseline failures.

The initial full UI run produced 230 passes and six failures: two expected old-copy assertions affected by the new context/error wording, plus four unrelated failures. The four unrelated cases were independently reproduced against the unchanged archived base: two tests expect a Breadcrumb navigation removed by the upstream redesign, and two feature-copy tests expect no `.preview-note` element despite one already existing in that base. Those four are baseline failures, not evidence that the new recommendation layout broke navigation. The affected recommendation assertions must be updated to verify semantic labels and the new specific failure category without weakening draft/result preservation checks.

## Final app-side verification

- 29 focused recommendation context/loading/error browser checks passed in the parent rerun.
- 9 source-independent ranking checks passed for photo/manual/website menus, timeouts and rejected unsupported selections.
- 14 real local-backend browser checks passed; 4 account-creating cases were intentionally skipped on the existing local database.
- Final full UI run: 242 passed and the same 4 independently reproduced baseline failures; no new failing cases. The full backend result remains 624 passed and the 2 baseline failures described above.
- Updated `menu-flow.js` and `styles.css` were fetched from the actual port-8014 app and matched the edited files. App/database health remained good. Synthetic mobile loading/context screenshots were inspected; desktop viewport tests do not certify physical-phone behavior.
- A second live ranking diagnostic on the copied reviewed menu again timed out at approximately 90 seconds before response headers. The app-side changes do not establish recovery of the upstream text service. No automatic retry, alternative provider, fabricated selection or weaker restriction checks were introduced.
- No commit/push was performed for this fix.

## Manual acceptance

- [ ] With a reviewed menu, inspect every context label/value at desktop and 320/390px widths. Long values wrap; missing fields remain explicit.
- [ ] Verify restaurant/source/review status and website source/partial-import notices remain correct.
- [ ] Simulate or observe a timeout: a specific message appears, the reviewed menu/previous saved work remains, controls recover, and no automatic retry occurs.
- [ ] Repeat once with an available text service: recommendations use only current reviewed-menu IDs/facts and still honor the existing conflict/budget filters. This final live-service success is not implied by passing mock tests.
- [ ] Switch between equivalent photo/manual/website menu facts in a disposable workspace. Generation must use the same saved-menu ranking contract, not require re-uploading the original file.
- [ ] Coordinate tests with the host; do not clear another teammate's workspace or send private health information/photos to the unencrypted class endpoints.
