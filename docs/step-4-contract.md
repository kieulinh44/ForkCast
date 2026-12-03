# Step 4: feedback-linked personalization contract

## Scope

This stage adds canonical meal reviews and evidence-grounded soft tastes. The current review-save flow supersedes the original manual Suggest/Confirm workflow: an explicit review save first persists the review, then requests one automatic active-taste update for that review. Users retain edit/delete/reset control. It does not add model training or medical/dietary inference. Existing legacy API saves and analysis without the new apply field retain compatibility.

## Canonical data and compatibility

SQLite schema 4 adds one guest-owned `personalization` row containing a revision and bounded review/preference JSON. Existing guest profiles, workflows and import jobs are preserved. Existing `state.feedback` stays a legacy-shaped mirror (`dish`, `rating`, `notes`, optional JPEG photo), so old clients and browser-only drafts still work.

A new review has a server-generated ID, integer creation/update timestamps, dish, optional restaurant name, rating 1–5, notes up to 5,000 characters and an optional resized JPEG. At most 100 reviews fit within the existing workspace byte cap. Manual entries are labeled manual; selecting a current reviewed-menu dish captures server-owned item/menu revision and restaurant/dish/price/currency/source facts. Replacing the current menu does not rewrite historical snapshots. A linked review's dish/restaurant cannot be silently edited into unrelated provenance.

Unchanged legacy entries retain canonical IDs/source metadata. Editing/removing an entry invalidates preferences derived from it. Clearing the guest removes its canonical history/preferences as well as existing state/workflows/jobs. Guest cookies are still not accounts.

## Versioned API

All mutations use the existing same-origin JSON/custom-header/session protection, with `{state_revision, personalization_revision}`. They atomically update both revisions and return `{state, revision, personalization}`; a read returns only the personalization envelope `{state_revision, personalization_revision, reviews, preferences}`. A read must not silently advance a dirty client's save base.

- `GET /api/personalization`: read history and preferences, with lazy legacy migration and **no AI**.
- `POST /api/feedback`: save a manual review or link one using `item_id` and current `menu_revision`.
- `PATCH /api/feedback/{id}`: save full editable review fields; keep a photo by including it, remove it by omitting it.
- `DELETE /api/feedback/{id}`: remove one review and dependent preferences.
- `DELETE /api/feedback`: clear history and derived preferences.
- `POST /api/personalization/analyze`: analyze eligible saved notes. Optional strict `apply: true` activates validated proposals directly; optional `review_id` restricts input to that saved review. Omitted apply keeps legacy suggested-only behavior. An absent requested review returns 404.
- `PATCH /api/personalization/preferences/{id}`: edit term/direction/status or explicitly confirm.
- `DELETE /api/personalization/preferences/{id}`: remove one preference.
- `DELETE /api/personalization/preferences`: reset preferences while keeping reviews.

Failed or stale mutations must preserve user input and stored data. Network/model work must not hold a database transaction. Late analysis cannot recreate data after deletion, reset, expiry or a newer workspace mutation.

## Suggestion and confirmation boundary

Saving a review in the app sends one versioned analysis request with `apply: true` and its saved ID, under the same client operation lock. There is no manual Update preferences button in the app; re-saving an older review analyzes it again. Legacy untargeted API analysis still supports the last 20 eligible notes. Each input is bounded to 1,000 characters; the full note is excluded first if sensitive. Meal photos and hard-profile fields are never included. `FORKCAST_PERSONALIZATION_SERVICE` explicitly selects the configured text or vision class service, with text-only messages in either case and no fallback/retry. The endpoint uses unencrypted HTTP: use sample notes and do not submit private health information. The pre-save UI discloses this transfer.

At most five proposals per request must pass strict output validation: `term`, `polarity` (`like`/`avoid`), and exact `{review_id, quote}` evidence. Each quote must come from a provided saved note, and the proposed term must occur literally within it. Instructions embedded in notes are untrusted data. Unsupported medical/safety/religious/dietary proposals are conservatively excluded. Empty results remain empty; no preferences are invented to fill the UI.

Apply-mode proposals become active immediately using the compatible internal `confirmed` status, without falsely claiming the user manually confirmed them. Earlier suggested-only records remain available for confirmation/edit/delete. Apply promotes only exact matching suggestions among the current validated model response, not unrelated pending tastes or user edits. Edited terms retain original evidence and a user-edited label. Limits remain 50 total and 20 active; exceeding them is an atomic failure, not silent eviction. Learning never mutates explicit profile fields.

## Future recommendations

Only confirmed preferences and a bounded set of supporting review quotes enter recommendation context. Raw journal entries and pending suggestions do not. Full-catalog retrieval gives literal confirmed likes a soft boost and confirmed avoid terms a soft penalty; explicit conflict/budget filtering still runs first. Learned avoidance is not an ingredient or allergy-safety exclusion. Final selection IDs, menu evidence, names, prices and currency remain source-bound.

Active term/direction/ID changes affect the recommendation context digest. State adoption updates revisions without overwriting unrelated unsaved profile/craving DOM. Existing dirty menu/review/preference base versions remain protected. A successful review save remains successful if subsequent analysis fails; show that partial outcome and retry only learning after a known HTTP failure. A lost response remains uncertain and must not cause automatic retry. Clear/auth/stale-state fencing covers both requests. No AI is called by GET, profile save, confirmation, deletion, reset, page load, status checks or reconnect; the only automatic chain follows the user's explicit new/edit review save.

## Acceptance

Exercise manual and linked review CRUD, cross-restaurant snapshots, photo retention/removal, evidence/confirmation, reset/delete/clear, existing-state migration, guest isolation, stale tabs, overlapping requests, keyboard/mobile use, and future recommendations. Verify real backend and an explicit live-service sample separately from mocked tests, then clean-source setup and process restart persistence. Finish with a manual checklist; do not proceed to accounts/deployment or commit/push without a new request.
