# Step 4: feedback-linked personalization contract

## Scope

This stage adds canonical meal reviews, explicit suggestions of soft tastes, user confirmation/edit/delete/reset, and confirmed tastes in future menu recommendations. It does not add accounts, cross-device identity, deployment, model training, automatic analysis, or medical/dietary inference.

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
- `POST /api/personalization/analyze`: explicitly request suggestions from saved notes.
- `PATCH /api/personalization/preferences/{id}`: edit term/direction/status or explicitly confirm.
- `DELETE /api/personalization/preferences/{id}`: remove one preference.
- `DELETE /api/personalization/preferences`: reset preferences while keeping reviews.

Failed or stale mutations must preserve user input and stored data. Network/model work must not hold a database transaction. Late analysis cannot recreate data after deletion, reset, expiry or a newer workspace mutation.

## Suggestion and confirmation boundary

Only an explicit Analyze sends the last 20 nonempty saved notes, bounded to 1,000 characters each, to the existing class text service. Meal photos and hard-profile fields are not included. The class endpoint is unencrypted HTTP: use sample notes and do not submit private health information.

At most five proposals per request must pass strict output validation: `term`, `polarity` (`like`/`avoid`), and exact `{review_id, quote}` evidence. Each quote must come from a provided saved note, and the proposed term must occur literally within it. Instructions embedded in notes are untrusted data. Unsupported medical/safety/religious/dietary proposals are conservatively excluded. Empty results remain empty; no preferences are invented to fill the UI.

Suggestions are not active. Users can confirm, edit, delete or reset them. Edited terms are labeled user-edited; their original evidence is retained rather than falsely claiming the edited wording was inferred verbatim. Limits are 50 total preferences and 20 confirmed. Learning never mutates allergies, religious rules, dietary requirements, or other explicit profile fields.

## Future recommendations

Only confirmed preferences and a bounded set of supporting review quotes enter recommendation context. Raw journal entries and pending suggestions do not. Full-catalog retrieval gives literal confirmed likes a soft boost and confirmed avoid terms a soft penalty; explicit conflict/budget filtering still runs first. Learned avoidance is not an ingredient or allergy-safety exclusion. Final selection IDs, menu evidence, names, prices and currency remain source-bound.

Confirmed term/direction/ID changes affect the recommendation context digest. Client state adoption updates its revision without overwriting unrelated unsaved profile/craving DOM. Existing dirty menu/review base versions remain protected. No AI is called by save, confirmation, page load, status checks, or reconnect.

## Acceptance

Exercise manual and linked review CRUD, cross-restaurant snapshots, photo retention/removal, evidence/confirmation, reset/delete/clear, existing-state migration, guest isolation, stale tabs, overlapping requests, keyboard/mobile use, and future recommendations. Verify real backend and an explicit live-service sample separately from mocked tests, then clean-source setup and process restart persistence. Finish with a manual checklist; do not proceed to accounts/deployment or commit/push without a new request.
