# ForkCast: full manual bug checklist after Step 4

**Later checkpoint:** optional accounts are now implemented in Step 5. Use `docs/step-5-manual-tests.md` for account/identity tests and current account limits; the list below preserves the Step-4 dining-flow regression checks and its historical stage boundaries.

Use http://127.0.0.1:8014 on this Mac. Hard-refresh existing tabs first. Test in a disposable guest, not your real journal. Use fictional profile restrictions and sample notes/photos only: class AI services use unencrypted HTTP. Do destructive checks last.

Tick a box only after checking the expected result. When a result differs, record the exact steps, expected/actual behavior, screenshot, browser, and whether reloading changed it. Do not include credentials, cookies, private notes or personal health information in bug reports.

## A. Startup and navigation

- [ ] Open Home, Cravings, Restaurant menu, Dish recommendations, Taste profile, Meal history, Learned preferences and System status. Each opens the correct view; Back/Forward and reload retain the selected hash route.
- [ ] System status shows server storage and available preference learning, not browser-only mode. Configured models are not a promise that upstream services are responding right now.
- [ ] Reload on a slow connection, including directly on Meal history or Dish recommendations. Saves/generation should wait for initial canonical history/context; controls must unlock when initialization finishes. No AI should run just from loading a page.
- [ ] Repeat while notes or a menu editor are visible. Delayed background reads must not erase current input, search, pagination or an expanded editor.

## B. Existing profile and craving flow

- [ ] Save a fictional profile: name Sample Tester, currency USD, budget 20, favorites lime and garlic, dislikes mushrooms. Reload: saved values remain.
- [ ] Choose a mood without entering free text; save and continue. It should be valid and advance to Restaurant menu.
- [ ] Save a text craving such as Something light with lime. Reload: it remains saved.
- [ ] Change a profile/craving without saving. It must not be falsely labeled saved or silently used as saved ranking context.
- [ ] Once startup is complete, use DevTools Network → Offline and attempt a save. An error appears, input remains, and a failed craving save does not advance. Restore Online and retry explicitly.

## C. Menu links, photos and editable review

- [ ] Save two public menu bookmarks. Saving alone must not fetch/analyze them. Visit and Remove work on the selected link only; unrelated profile/review saves retain remaining bookmarks.
- [ ] Type a different URL without saving it, then use a bookmark's Read saved menu. It should read the selected bookmark while preserving the separately typed URL.
- [ ] Explicitly Read a readable public HTML menu. Progress is visible; imported dishes are unreviewed and recommendations require saving the review first. Compare names, prices and currency against the source.
- [ ] Try a readable text PDF menu separately. A scanned/image-only PDF or JavaScript-only site may be unsupported; expect an honest error, not invented dishes.
- [ ] Try a malformed URL or http://127.0.0.1/private-menu. It must be rejected without replacing the previous menu/results or losing the typed URL.
- [ ] Analyze tests/fixtures/sample-menu.png. Check all five sample dishes, currency and the intentionally missing salad price against the image. Missing price must stay unknown, not zero.
- [ ] Correct a name/price, add a dish and remove a dish; Save review and reload. All changes remain. Merely editing a photo/website extraction must preserve its provenance; explicit manual replacement must be labeled as manual.
- [ ] Invalid/unsupported photo selection or a failed model request must leave the previous saved menu and editable input intact.

## D. Long menus and import recovery

- [ ] Use a readable large menu. Search for a dish outside page one, change categories, visit later pages and expand/collapse editors. There should be compact pages rather than hundreds of simultaneous form fields.
- [ ] Edit a dish, navigate to another page, edit another dish, search, then save and reload. Both off-page edits survive; saving must not submit only the visible page.
- [ ] Search or expand an unchanged saved menu while background context finishes loading. The filter/editor must not unexpectedly reset.
- [ ] During an import, conflicting writes stay locked, while supported Cancel/Check status controls remain usable. Cancel and Retry must be explicit; repeated clicks must not start duplicate imports.
- [ ] Reload while an import is running. It should reconnect to existing progress, not start another import. Briefly disconnect/reconnect: status may be uncertain, but must not falsely claim completion/cancellation.
- [ ] For partial imports, read the missing/failed-batch notice. Completed-source coverage is not proof of the entire restaurant inventory. Failures must not be hidden as full success.
- [ ] Generate from a catalog larger than 40 dishes. Where counts are shown, all eligible dishes should be screened before a smaller shortlist is sent to AI, not just the visible page/first 40.

## E. Manual and menu-linked meal reviews

- [ ] In Meal history, save Manual entry: restaurant Sample cafe, dish Tomato soup, rating 4, notes I loved smoky tomato flavor. It shows manual origin and survives reload. Save alone creates no learned taste and makes no AI request.
- [ ] Use From saved menu to choose a saved dish. Dish/restaurant context comes from the chosen menu rather than an unrelated typed label.
- [ ] From a recommendation, click I ordered this. The correct dish/source opens for review; this action alone must not save a review or call AI.
- [ ] Save a linked review with rating 5 and notes I loved lime and garlic. I disliked sweet sauce. Reload and verify notes, rating and source.
- [ ] Replace the current restaurant/menu. The old review retains its original restaurant/dish snapshot rather than being renamed or linked to the replacement menu. Unknown facts remain unknown.
- [ ] Edit notes/rating, save and reload. Cancel a separate edit: the saved review must remain unchanged. Cancel a new unsaved review: it must not appear in history.
- [ ] Add a sample meal photo, save/reload, edit and remove the photo, save/reload again. It stays removed. Meal photos must not be sent in preference-analysis requests.
- [ ] Try a blank dish/missing rating and overlong input. Invalid input must not save or clear the form; notes up to the supported 5000-character limit and dishes up to 200 characters must not be silently truncated.

## F. Explicit preference learning

- [ ] Open Learned preferences before clicking Suggest. There must be no newly inferred tastes merely from saving, navigating or reloading.
- [ ] Click Suggest preferences from my reviews. Pending suggestions appear only after that explicit action. Exact terms/counts can vary; each must have a Like/Avoid direction, an exact supporting quote and the correct source review.
- [ ] Follow/check evidence against the saved notes. No invented quotes or unrelated sources; photos and hard-profile fields must not be included in the analysis payload.
- [ ] Leave a suggestion pending. It must not be treated as confirmed ranking context. An omitted/different recommendation alone is not proof of learning; check the actual status/evidence.
- [ ] Confirm an appropriate Like term, such as lime. It moves to Confirmed tastes and survives reload.
- [ ] Edit a pending term or direction and save. It remains pending until explicitly confirmed and is labeled as user-edited.
- [ ] Edit a confirmed taste and reload. The saved change persists; source quotes must not be rewritten to pretend your new wording was the original AI evidence.
- [ ] Delete one taste. Other tastes and reviews remain; it stays deleted after reload.
- [ ] Reset learned preferences, first canceling confirmation, then accepting it. Cancel changes nothing; acceptance removes pending/confirmed tastes but preserves meal history. Reload must not silently infer them again.
- [ ] Edit/delete a source review after confirming a derived taste. Dependent tastes must be removed/inactivated rather than keep obsolete evidence. Analyze again only if you choose.
- [ ] Use rating-only/unrelated notes in a disposable guest. An empty result is valid; the app must not fabricate tastes to fill the screen.
- [ ] Optional synthetic exclusion check: save I avoid peanut because of anaphylaxis. Do not use real health details. That medical source must not become a soft taste just because the AI could quote only I avoid peanut. Conservative filtering is not a medical classifier or safety guarantee.

## G. Future recommendations and hard-rule priority

- [ ] Confirm lime from the sample review, then use a DIFFERENT reviewed menu containing Lime garlic bean bowl, description Beans with lime and garlic, price 12, plus a plain alternative. Generate explicitly. Results must come only from this current menu, never copy the old reviewed dish into it.
- [ ] A learned reason must refer to a real confirmed preference and current-menu facts. Names/prices/currency come from the saved menu. A preferred dish need not always win: learning is a soft ranking signal.
- [ ] With fictional explicit dislikes/dietary restrictions, test an obvious conflict such as mushrooms when mushrooms are disliked. Confirmed tastes must not override hard filters. Never use this as a test of real allergy safety or guaranteed religious compliance.
- [ ] Change the menu, craving or confirmed taste. Previous results must be invalidated or require explicit regeneration, not silently appear current. No automatic replacement model call.
- [ ] Try a menu with no eligible dishes and an unknown price/currency. Expect a clear empty/uncertain result, not invented eligibility, affordability or safety.

## H. Concurrency, offline errors and delayed responses

- [ ] Double-click Save, Suggest, Confirm or Generate. There should be one intended operation; pending status is honest and controls eventually unlock.
- [ ] Start preparing a sample meal photo, then save a different form. Photo completion/error must not unlock writes during another pending save or cause your feedback form to clear.
- [ ] Begin editing a review, then try Suggest/Confirm. Save/cancel guidance should preserve that draft and its original revision.
- [ ] Open two tabs for the SAME guest. In B start an edit, in A save a newer review/profile/preference, then save B. Expect a conflict with B's input retained, not an overwrite of A.
- [ ] Repeat with a dirty menu in B and a menu change in A. A background refresh must not silently rebase B's old input onto A's new revision.
- [ ] After startup has finished, block a save/PATCH request or go offline. An error retains notes, rating, photo/source and unsaved edits. Restore connectivity and retry explicitly. A lost outcome is uncertain: inspect saved history before resubmitting.
- [ ] On a slow initial load with an existing confirmed taste, try Generate early. It should wait until confirmed context is ready. A successful generation must render its saved results, not disappear and invite another AI call.
- [ ] Optional DevTools Network check: opening pages, GET refreshes and restarting must not issue POST Analyze/recommendation calls. Only explicit user actions may invoke them.

## I. Isolation, clearing and persistence — do last

- [ ] Cancel Clear meal history: nothing changes. Accept it: reviews and derived tastes disappear, but profile/craving/current menu remain. Reload to verify.
- [ ] Cancel Clear saved data: nothing changes. Accept it for the disposable guest: profile, craving, menu, history, tastes, evidence and retained editors/photos reset and remain cleared after reload.
- [ ] If another tab had a request in flight before clear, allow it to finish and reload both tabs. Deleted records must not return; stale publication must fail rather than resurrect data. Clear controls may intentionally wait while the same tab is busy.
- [ ] Test guest B in a DIFFERENT browser/profile/session, not merely another incognito window of the same browser (those may share cookies). B must not see A's data, and clearing A must not erase B.
- [ ] Keep a sample guest's cookie, save a confirmed taste and review, then ask for a controlled backend restart and reload. History/evidence/confirmation persist. Delete the source and repeat: deletion stays deleted. Do not start a second server on the same port or delete SQLite to simulate a restart.
- [ ] If an older saved journal is present, it appears as manual reviews without invented menu/restaurant links and without automatic AI analysis. Browser-local drafts must not migrate without explicit approval.

## J. Small screens, keyboard and known limits

- [ ] At desktop, tablet, 390px and 320px widths, inspect all views. Long notes/taste terms wrap; controls/evidence are readable; no horizontal scrolling or missing buttons. Diner styling stays consistent.
- [ ] Mobile Menu opens, selection closes it, Escape works; desktop does not show a redundant mobile toggle.
- [ ] Tab/Shift-Tab, Enter/Space and keyboard cancel work with visible focus. The skip link appears on focus and can reach content.
- [ ] Check real Safari separately if available. Physical-phone camera/gallery permissions and cancel behavior require a real device, not just viewport emulation. Phone localhost points to the phone, not this Mac; trusted-network/HTTPS access needs a separately approved setup.
- [ ] Accounts, cross-device identity, public HTTPS deployment and model fine-tuning are NOT implemented in Step 4. Clearing browser cookies changes guest identity; it is not the same as deleting that guest's database records.

## Reporting a bug

Record: test checkbox/section, browser/device, exact sample inputs, steps, expected result, actual result, whether reload changes it, screenshot and sanitized visible error. For slow/failed AI, note time and operation; upstream service failures can occur despite successful earlier checks. Never report an unverified import as a complete menu, and do not paste authorization headers, cookies, private photos or private notes.
