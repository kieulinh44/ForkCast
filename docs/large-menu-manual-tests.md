# Large-menu manual bug checklist

Use `http://127.0.0.1:8014` with the Python backend running. Use a separate browser profile/incognito guest and sample preferences; do not clear someone else's workspace. The class AI services use unencrypted HTTP: avoid personal dietary/medical information and private photos. Site contents and service availability can change.

## 1. Large real menu → compact review

1. Open **Restaurant menu**, paste `https://dtf.com/en-us/menu`, and click **Read menu from link**. Saving the URL alone must not read it.
2. While it runs, confirm phase/batch/item progress appears, other writes are locked, and Cancel remains available. Do not expect a large import to finish instantly.
3. When finished, expect **10 compact dishes at most**, a total count, page controls, a source link, and an unreviewed status—not dozens of permanently open forms. This public menu previously contained more than 40 dishes; check the current source instead of assuming a fixed restaurant inventory.
4. If some batches/pages failed or a limit was reached, a **partial import** notice must be visible. It must never silently imply that a retained subset is the complete restaurant menu.

**Bug signals:** only 40 retained without a coverage explanation; a huge stack of editors; the previous menu disappearing before success; fabricated prices/currency; an enabled recommendations action before review/save.

## 2. Off-page editing, search, categories, unknown prices

1. Expand one dish, change its name, and move to another page without saving.
2. Edit a second dish's price/description. Search for a dish from a later page, then change the category filter and the unknown-price checkbox. Clear the filters.
3. Return to both edited dishes: changes must remain. Only one editor should be expanded at a time; Escape should close it without losing text.
4. Save the reviewed menu, reload, and find both changes again. Confirm the total catalog has not shrunk to the visible 10 or the search results.
5. Remove a dish on a later page, save, and reload. It should stay removed; unrelated off-page dishes should remain.

**Bug signals:** editing the wrong dish after paging; disappearing off-page edits; a false Saved label; removing filtered-out dishes; a category/price filter unexpectedly restricting recommendations.

## 3. Full-catalog recommendations

1. Pick an actual dish from the last review page. Save sample favorites/craving using distinctive words from its name or description.
2. Save the reviewed menu, open **Dish recommendations**, and generate explicitly.
3. Check catalog-screened/eligible/AI-shortlisted counts. Only the shortlist is sent to the AI, but retrieval must consider the entire catalog, not the visible page or first 40 dishes.
4. Recommendations must use existing reviewed-menu names/prices and exact supporting text. A specific favorite is not guaranteed to win, and unknown ingredient/allergy/currency details must remain uncertain.
5. If the import was partial, the warning must still appear after review, reload, and generation.

**Bug signals:** a new invented dish, changed price, an unseen/foreign menu ID, claims of allergy safety, or an implication that the AI read all 500 dishes when it received only a shortlist.

## 4. Multi-page PDFs and unsupported sites

1. Use a direct public **selectable-text** PDF menu with more than five and at most 30 pages. Compare early and late pages against the imported catalog, source-page labels, and coverage counts.
2. Check a menu with an unreadable/scanned page: it should report that page/coverage problem rather than call an incomplete result complete. An entirely scanned PDF needs a menu photo or manual entry; OCR is not implemented.
3. Try `https://www.thecheesecakefactory.com/menu`. Its public response was observed to be a JavaScript-only shell in this environment. If it still is, expect an honest unsupported/readability failure and preserved work—not invented dishes. A directly linked readable PDF is a different input from that interactive website.
4. Try an over-limit PDF or an invalid/private URL such as `http://127.0.0.1/`. Expect a clear rejection/failure, no internal content, and no replacement of the saved menu.

## 5. Cancel, explicit retry, reload, and connection loss

1. Start a large import and cancel while it is running. Cancellation can wait for the in-flight bounded request, but it must prevent additional batches/publishing. The old menu/results should remain.
2. If retry is offered, click it explicitly. Successful cached batches should not be analyzed again; failed/unattempted work may be retried. A permanently unreadable source may fail again. If the document has changed since the cached attempt, expect a clear instruction to start a fresh Read rather than a mixture of old and new dishes.
3. Reload during a running import. The browser should reconnect by reading job status, not start a second model job.
4. In DevTools, temporarily switch the browser offline during polling, then restore connectivity. It must not falsely claim the import stopped or permit an unsafe competing write. Reconnect/check-status should use GET, not silently rerun AI.
5. Double-click Read/Retry. Expect one job, not duplicates. Confirm the typed URL and all unrelated saved bookmarks remain unchanged when reading a particular saved link.

## 6. Failed save, stale tab, guest isolation, clear

1. Make edits, temporarily block `PUT /api/menu` in DevTools, and save. Expect an error and retained changes. Restore the request and retry; edits should save with their original base revision.
2. Open the same guest in two tabs. Save a newer menu in tab A, then try saving tab B's old unsaved version. Expect a conflict, not an overwrite.
3. Change saved profile/craving in another tab during an import. Late results must not overwrite a newer workspace revision.
4. Open another incognito guest: its menu, import job, preferences, and results must be separate.
5. Cancel the import, then clear saved data for the **sample guest** and reload. Its menu/jobs must stay gone. The advanced clear-during-worker race is covered by automated API tests; the normal UI keeps conflicting writes locked during an import. A new import must not inherit previous website receipts after explicit manual/photo replacement.
6. With a sample guest, restart the backend and reload. Saved reviewed dishes should persist; an interrupted job should need an explicit retry, never automatically call AI after restart.

## 7. Phone-width and keyboard use

At 320px and 390px widths, check search/filter controls, page buttons, Edit/Remove, source links, job progress/Cancel/Retry, and the sticky Save reviewed menu bar. There should be no horizontal scrolling or overlapping controls. Tab/Enter/Space/Escape should work with visible focus. Real-phone camera/Safari checks remain separate from viewport emulation.
