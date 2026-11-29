# Step 4 manual bug tests

Use the actual Python app at `http://127.0.0.1:8014`, not a browser-only preview. Use an incognito/sample guest so you do not clear or alter someone else's saved work. The class service uses unencrypted HTTP: use the sample notes below, never private health information. Accounts and cross-device identity are not part of this stage.

## 1. Manual and menu-linked reviews

- In **Meal history**, save a manual review: dish **Tomato soup**, restaurant **Sample cafe**, rating **4**, notes **I loved smoky tomato flavor.** It should show a manual origin and survive reload. Saving must not call AI or add learned preferences.
- With a saved, reviewed menu, use **From saved menu** or a recommendation's **I ordered this**. Dish/restaurant should come from the selected menu, not be freely relabeled as another menu. Save rating **5** and notes **I loved lime and garlic. I disliked sweet sauce.**
- Replace the current menu with a different restaurant. The previous review should keep its original restaurant/menu snapshot and listed price/currency; unknown facts must stay unknown.

**Bug signals:** automatic AI on Save; a source link to an unrelated menu; the old review being renamed when the current menu changes; a meal attached to the wrong dish after filtering or refresh.

## 2. Explicit suggestion and confirmation

- Open **Learned preferences**. Before clicking Suggest, there should be no newly inferred tastes.
- Click **Suggest preferences from my reviews**. Wait for pending suggestions. Each should show a Like/Avoid term, an exact quote, and the source review.
- Check a quote against your saved notes. Pending suggestions must not appear in the active confirmed context yet.
- Confirm one appropriate Like suggestion (for example, **lime**). It should move into Confirmed tastes, survive reload, and become available to future recommendations.
- Change the current restaurant menu and generate explicitly. Results must still use current-menu IDs/names/prices—not dishes from your old review. A preferred dish is not guaranteed to win; the confirmed taste is one soft ranking input.

**Bug signals:** invented quotes; active suggestions before confirmation; profile restrictions rewritten; a recommendation copied from meal history rather than the supplied current menu.

## 3. Edit, delete, reset and changing tastes

- Edit a pending term/direction and save. It should remain pending and be labeled **Edited by you**. Saving an edit is not the same as confirming.
- Edit a confirmed preference. Its explicit saved edit should persist; source quotes should not be rewritten to pretend the edited wording was inferred verbatim.
- Delete one preference. Other preferences and reviews should remain.
- Reset learned preferences and reload. Pending/confirmed tastes should be gone, but meal history should remain. No automatic Analyze should recreate deleted preferences.
- Edit or delete a source review. Preferences derived from it should be removed, not left citing an obsolete note. Suggest again only if you choose.

## 4. Safety and privacy boundaries

- Use a **synthetic**, not personal, note such as **I avoid peanut because of anaphylaxis.** Medical context must not be turned into a soft taste merely by selecting a short innocuous quote. No learned preference may edit explicit allergy/dietary/religious fields.
- Try a rating-only review or unrelated notes. An empty suggestion result is valid; the app must not invent preferences to fill the screen.
- Add an optional meal photo. It should save/display with the review but never be sent in the learning request. Remove it while editing, save and reload; it should stay removed.
- The filtering is conservative and not a medical classifier. It is not permission to submit sensitive notes or a guarantee of allergy-safe dishes.

## 5. Failures, dirty edits and stale tabs

- Begin editing a review. Suggest/confirmation actions should ask you to save or cancel that draft first, rather than making your own draft silently stale.
- Temporarily go offline or block the review PATCH in DevTools. Failed Save must retain notes, rating, photo and original base revision. Restore connectivity and retry without silently overwriting newer data.
- Open two tabs for the same guest. Save a newer review/profile/preference in tab A, then try an old unsaved edit in tab B. Expect a conflict and retained input, not an overwrite.
- Double-click Suggest/Save/Confirm. The shared busy lock should prevent duplicate writes/model calls. A photo finishing preparation must not unlock other writes during analysis.
- A lost request outcome is uncertain. Refresh saved history before manually retrying; the app must not silently run AI again.

## 6. Clear, migration, isolation and restart

- Cancel any local edit, then **Clear meal history** with confirmation. Reviews and derived preferences should disappear; profile, craving and current menu should remain.
- **Clear saved data** for the sample guest. All history, learned tastes, editing fields, retained photos and evidence should stay cleared after reload; late requests must not restore them.
- An older saved journal should migrate as manual reviews without inventing old restaurant/menu links or automatically analyzing it.
- Another incognito guest must not see this guest's reviews/preferences. Keeping the same browser cookie and restarting the backend should preserve confirmed tastes and their evidence.

## 7. Phone-width, keyboard and regression checks

At 320px/390px, test manual/menu source fields, review/photo actions, evidence, preference editors and buttons. Long terms/notes must wrap without horizontal overflow. Tab/Enter/Space should work, with visible focus and keyboard cancel. Verify existing cravings, menu import/search/pagination, photo analysis and recommendations still work. Physical-phone camera/Safari checks remain separate from viewport emulation.
