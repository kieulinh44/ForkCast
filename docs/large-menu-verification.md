# Large-menu verification

## Final acceptance gate

Complete. The five original recovery/source-consistency defects were independently reproduced and confirmed fixed. A follow-on candidate-metadata/fallback issue was corrected and covered by two additional regressions. Final clean-source suites and actual-process restart checks pass. The updated main app is running on localhost:8014 with schema 3 after private pre-migration backups.

## Executed functional evidence — November 28–29, 2026

- Backend suite: **401 passed**, with the existing test-only Starlette/httpx deprecation warning.
- JavaScript unit suite: **20 passed**.
- Restricted-preview Chrome UI suite: **146 passed**.
- Browser-to-real-backend/SQLite suite: **13 passed**, including a 500-dish save/edit/paging/reload tracer.
- Original opt-in real-service suite: All four flows passed on the restarted main server: the large DTF import, actual Qwen photo extraction, the full photo-review/recommendation UI, and an author-published public HTML practice menu. One full-photo UI generation returned a sanitized server/AI failure during the combined run; its explicit isolated rerun passed in 10.2 seconds without a code/guard change. This is not a claim of an uninterrupted 4/4 combined run. The large-menu test is skipped in ordinary opt-in runs unless its URL is explicitly configured.
- Explicit large-menu Chrome UI test: **1 passed** against `https://dtf.com/en-us/menu` and the actual configured class services. It processed **4/4 batches**, retained **88 source-verified entries**, required saved review, screened **88 eligible entries**, sent **40** to the ranking shortlist, and returned one grounded recommendation (String Beans with Garlic). Unknown prices/currency remained unknown. The synthetic guest was cleared afterward. This is extraction evidence, not a guarantee of the restaurant's entire inventory.
- Actual-process synthetic PDF probe: **12 pages / 120 dishes**, killed during the second model batch, restarted with the same cookie/database, recovered interrupted status without AI, explicitly retried without rerunning the successful first batch, completed 12/12 pages, saved review/ranking with counts **120/120/40**, restarted again, and restored identical results. The source and model transport in this probe were synthetic; the server and SQLite persistence were real.
- Clean-source snapshot `/Users/Jana/.hermes/cache/scratch/forkcast-fresh-75db44979c`: **111 files**, no `.env`/real database/dependencies copied, new locked Python/Node installs succeeded, dependency check and backend/unit/UI/live suites passed, and actual-process guest/menu restart persistence passed. This refreshed snapshot includes the recovery fixes; it is a clean-source verification, not a fresh remote checkout of uncommitted changes.

## Independent reviews

- PDF isolation, 500-item schema, review provenance and full-catalog ranking: **passed**, no blocking findings. A repeated-review → photo-replacement receipt regression was subsequently added permanently and passed.
- Compact catalog and import-job UI: **passed**, no blocking findings, with **99 focused Chrome tests**. This included actual backend-shaped error objects, preserved partial explanations, lost-response recovery, locks/cancel/clear, and the publication-revision guard for already-reviewed reloads.
- Import-job backend: initial review **blocked** on unfinished PDF planning, unfinished adaptive postprocessing, changed-document repair, contradictory batch metadata, and category/page-aware deduplication. A separate fix agent added planning markers, durable postprocessing disposition, source fingerprints, metadata reconciliation, and scope-aware deduplication. Independent rereview executed and confirmed all five original cases fixed, including repeated crashes and exhausted postprocessing budgets. It exposed one follow-on ordering issue: metadata consistency had to be checked before accepting a discovered source. That validation now runs inside candidate rejection/fallback; two real-synthetic-PDF regressions verify both second-link and original-page fallback. The 15 recovery cases and refreshed 401-test backend suite pass. The reviewer did not run another full review after that final one-line integration correction; the parent verified the exact required branch and the final full suites.

## Bugs found and corrected during integration

- Fixed overlap framing that cut a dish name into `hicken` at a batch boundary. The source validator correctly rejected the resulting quote; bounded complete-line overlap fixed the input instead of weakening grounding. Three RED regression cases preceded the fix; batching/job tests then passed.
- Accepted backend-shaped `{batch_id, page?, detail}` job errors instead of assuming `string[]`, preventing a false perpetual reconnect/write lock. Errors remain rendered as text.
- Kept a partial import's failed-page explanation visible after loading its review.
- Prevented an old published job receipt from treating a subsequently reviewed menu as an invalid fresh import on reload.
- Restored reduced-motion-aware scrolling and a single announced status region.

## Visual inspection

Real DTF review screenshots at desktop and 320px retain the Corner Diner design and show ten compact rows, full-catalog controls, source links, pagination and a sticky reviewed-save bar. Automated DOM checks found no horizontal overflow or page errors. A screenshot interpretation suggesting a floating skip-link overlap was disproved by DOM geometry: the unfocused skip link was entirely above the viewport. The search input's clipped placeholder is not document overflow. Physical-phone camera, Safari, full accessibility, deployment-host connectivity and Docker execution remain unverified.

## Evidence artifacts

Scratch artifacts (not committed or publicly served): `forkcast-large-real-report.json`, `forkcast-large-menu-ui/`, `forkcast-job-process-2e4ed1acf8/report.json`, `forkcast-fresh-verification.json`, and `forkcast-source-manifest.json`. Temporary probes use synthetic guests/databases and never print service credentials or model reasoning. SQLite/backup files are private but not encrypted at rest.

No commit or push was performed. See `large-menu-manual-tests.md` for user-facing acceptance steps and `large-menu-contract.md` for intended behavior and limits.


## Local handoff

The existing backend was stopped gracefully after verifying its command/port. Private SQLite backups were created before stopping and again after shutdown, with mode 0600 and without displaying guest data. The final backup is `/Users/Jana/.hermes/cache/scratch/forkcast-pre-schema3-final-backup-a1ec85a1ebe4437c8fd9bf0b5e18fe47.sqlite3`. Do not restore it over newer work without reviewing the consequences.

The updated single-worker backend is running at `http://127.0.0.1:8014`; health readback returned database schema 3 with both class services configured. Actual live-backend browser tests passed 13/13 against this main instance using isolated synthetic guests. The existing `.env` was preserved. No private guest content was inspected or globally cleared. Test-only source/model fixtures and failure injection are not enabled in this running app.
