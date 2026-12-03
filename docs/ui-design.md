# ForkCast UI: Corner Diner

## Design intent
A familiar, everyday food companion: warm cream, navy, paprika, subtle checkerboard, and an upright rounded wordmark. Nostalgia comes from color and tactile details, not distressed or italic type. The primary surface is **Configure/Operate**: choose a craving, provide the restaurant menu, then review dish recommendations. Home explains that this is a restaurant-menu assistant before asking the user to begin. Taste profile and meal history are supporting destinations, not prerequisites or competing steps. Use plain-language labels and American English (favorite, flavor, color).

## Recreating the visual system
All screen styling is in `styles.css`; its `:root` block is the source of truth. No CDN, web-font service, framework or build step is required for the UI. Local SVGs live in `assets/`.

| Role | Value |
| --- | --- |
| Page cream | `#fff0cf` |
| Card cream | `#fffaf0` |
| Navy / text | `#213d62` |
| Muted text | `#546076` |
| Paprika / primary action | `#ad371e` |
| Border | `#d5bfa0` |
| Warm accent surface | `#f4d3a0` |
| Standard card radius | `10px` |
| Buttons / fields | `5px` radius |

The chosen wordmark stack is `ui-rounded, 'Arial Rounded MT Bold', 'Trebuchet MS', sans-serif`, weight 900, upright. This mirrors wordmark A approved in the visual studies. Body type is `'Trebuchet MS', Arial, sans-serif`; major headings use bold Arial. These are OS fonts: exact glyphs can vary by device, while sizing, hierarchy, spacing and colors remain defined in CSS. No proprietary font files are redistributed. If identical typography across platforms later becomes a requirement, choose and bundle a properly licensed rounded font.

## Layout and navigation
- Maximum outer width: 1240px, fluid content, 40px desktop side gutters.
- Desktop: Home, Cravings, Restaurant menu, and Dish recommendations in journey order; Taste profile and Meal history have secondary styling.
- Each workflow screen shows the same three-step navigator, with the current step marked explicitly. Saving a craving advances to the restaurant-menu screen only after a successful save. Failed saves retain the input and current step.
- Preserve the stable `#mood`, `#menu`, and `#picks` hashes for existing links, but do not expose ambiguous “My menu” or “Your picks” labels.
- Between 641 and 1000px the header uses a three-column navigation grid to avoid orphaned wrapped items.
- At 900px: tighter gutters and spacing.
- At 640px and below: a labeled Menu toggle, two-column expanded navigation, stacked panels/forms, 20px gutters.
- Without the JavaScript enhancement class, mobile navigation remains visible rather than disappearing. App views and forms still require JavaScript.
- All screens have a heading, breadcrumb and shared footer. URLs use stable hashes (`#overview`, `#profile`, `#menu`, `#mood`, `#picks`, `#feedback`, `#preferences`, `#system`).
- Learned preferences are accessible from the footer and taste profile. The project brief and its navigation links are removed; legacy `#brief` URLs fall back to Home. System status exposes safe app/database checks and configuration presence, not credentials or live inference.

## Components and states
- Failed menu-link imports use stable public failure categories to distinguish an inaccessible restaurant website from an AI reader that is busy, unavailable, timed out, rejected the request or returned an unusable extraction. Keep saved menus and typed links intact. Display only fixed public messages for these categories, never raw provider responses or exception text; unknown/older receipts retain the generic fallback. A website-access failure can occur before any model request and is not fixed by switching AI services.
- Account uses a compact, single-column form with Sign in/Create account selectors, a full-width primary action, Show/Hide password and a separate Continue as guest action. Use task-specific headings and plain-language guidance, not workspace/identifier terminology. Keep guest-transfer opt-in unchecked, with its consequences explained beside the checkbox and in action-specific confirmations. Put verification/recovery limitations and demo-password guidance in a collapsed About accounts disclosure. Preserve the existing 6–128-character password acceptance without advertising the maximum as an expected length; visibility resets on mode changes, close and auth outcomes. Authentication, isolation, reload fencing and shared locks are unchanged.
- Home stays task-focused: keep the existing hero, primary craving action, secondary menu shortcut, three journey cards and optional taste-profile entry. Omit preview/development feature summaries, redundant journey taglines and generic AI-availability disclaimers from Home. Keep actual storage/service status and contextual safety/privacy notices in their existing locations; removing introductory copy must not imply services are always available or alter any workflow.
- Cravings uses concise input guidance: “Choose a mood, describe a craving, or use both.” Do not narrate server storage or the next navigation step under its form. Keep Save craving & continue right-aligned on larger screens and full-width on phones; retain all five choices, free-text-only input, validation, failed-save draft preservation and successful-save-only advancement. Scope these action styles to the craving form.
- Taste profile uses the same right-aligned desktop/full-width phone save-action treatment as Cravings. Remove technical database/account-storage footer narration in both HTML and runtime copy; keep save/error feedback and actual account/storage status. Retain all eight fields, validation, currency choices, shared locks, saved-state semantics and learned-preference navigation. Keep a concise allergy/cross-contact safety note associated with the allergy field through aria-describedby; preserve sample-data privacy guidance.
- Primary: paprika fill, navy 2px border, small navy offset shadow; no large pill buttons.
- Secondary: light surface, navy outline.
- Major controls target at least 44px height; text inputs use 16px type for mobile readability.
- Forms stack on phones; no fixed-width forms or desktop-only hover interactions.
- Selected moods include a checkmark; state does not rely on colour alone.
- Focus rings, native form labels, skip link, live feedback, and reduced-motion support are retained.
- The local ForkCast logo in the hero is branding, not a restaurant dish image. Do not show it as recommendation evidence.

## Honest feature boundaries
Dish recommendations uses real saved reviewed-menu results in server mode; its browser-only preview remains unavailable. Step 4 adds explicit evidence-backed taste suggestions with separate confirmation; only confirmed tastes affect ranking. Step 5 adds optional email/password accounts alongside guest mode, without verification emails, password recovery or deployment. Never render fake recommendation/learning/account success. Website importing is explicit, never automatic link saving. Only saved reviewed-menu IDs/evidence may become recommendation cards. A synthetic endpoint checker remains separate from the dining workflow. The Python app persists data in the active guest/account workspace; the restricted preview remains browser-only with accounts unavailable. Selecting a menu photo is local preview only; explicit analysis sends it to the configured vision service. Old local drafts migrate only after explicit approval.

Future backend work should populate these screens rather than replace the design system. Explicit dietary requirements take priority; unsupported ingredients, prices and safety claims must not be invented.

## Mobile and independent reproduction
Run the Python backend as documented in README. Never serve the repository root with `http.server`: it contains ignored configuration and user data. Use `python scripts/preview.py --port 18014` for a restricted browser-only preview. Install test dependencies with `npm ci`, then run `npm test` and `npm run test:ui` (installed Chrome required). Tests cover the eight screens at 320, 390, 768 and 1440px widths, plus functional regressions and mobile navigation.

For an optional trusted-LAN phone preview, binding the backend to `0.0.0.0` and allowing the computer's LAN hostname/IP exposes the app to the network and needs separate approval/setup. Account use at non-loopback hostnames requires HTTPS and Secure cookies; do not transmit sample passwords over a plaintext LAN address or treat development hosting as production. This has not been enabled automatically. Localhost on a phone is the phone itself. Camera behavior depends on the browser/device; physical-phone and Safari checks remain separate. Anonymous guests are browser/hostname specific. Accounts restore a workspace only on the same backend/database; separate local checkouts do not share data. Public deployment is a later stage.

## Visual self-audit
The composition prioritizes a concrete task and real saved state. No gradients, glass panels, fake statistics, generated testimonials or equal-weight SaaS feature tiles. The rounded system font is a deliberate brand choice. Checkerboard and illustration appear only at the entry point; forms remain restrained. Functional screenshot and contrast checks supplement, but do not replace, a full accessibility audit or physical-device testing.

## Step-2 workflow components
- `menu-flow.js` shares the app’s exclusive save/AI operation lock and guest revisions. All async completions respect the existing meal-photo/save lock.
- The editable menu uses labeled native fieldsets: two columns on desktop, one column on phones. Test actual label geometry, not a browser-specific computed CSS grid string. Prices are nullable, currency is explicit, and generation is blocked while edits are unsaved.
- Cards use current menu names/prices and exact source quotes. Context labels distinguish favorites, dislikes, dietary needs and allergies. Unknown price/currency and staff-confirmation cautions remain visible, never safe/certified badges.
- Selecting a photo is local; Analyze sends a resized metadata-free JPEG only on explicit action. No original menu-photo file persists. Saving the reviewed menu is distinct from Generate.
- New profile/craving or menu edits invalidate prior results; late reads from an older locally saved revision are ignored rather than mislabeled as another-tab conflicts.
- Saving a link remains save-only. Step 3 adds a separate explicit Read menu from link action; see its contract and checklist.

## Step-3 public-link import
- Preserve the craving-first three-step journey and photo/manual editor; website menus are an additional source, not a new competing tab.
- Read the current URL only on explicit action; confirm replacing saved/dirty work. Saved entries offer an explicit Read saved menu action beside Visit/Remove, preserving a separately typed URL. Keep bookmark saving separate from extraction. Browser-only preview cannot import.
- Imported menus remain unreviewed until saved. Ordinary edits retain the server-owned final source URL/type; manual/photo replacement removes old URL provenance.
- Show the actual used source link in review and recommendation context. Render untrusted text with textContent and safe DOM anchors, never injected markup.
- Reuse the app-wide save/AI lock and dirty-editor base-revision guard. Failed imports preserve URL/input/saved work, and messages offer a direct menu URL, photo, or manual fallback.
- One-level same-origin discovery and text-only PDFs are deliberate bounds; do not imply all websites or scanned PDFs work. Source content can be outdated. Background link imports support a 500-dish review catalog; single-photo extraction and the compatible legacy endpoint retain smaller limits.
- Acceptance: `docs/step-3-manual-tests.md`; exact API/security contract: `docs/step-3-contract.md`.


## Large-menu review extension
- Keep the existing Corner Diner tokens and craving-first navigation; this is not a redesign.
- Use ten compact rows per page, full-catalog name/description/category search, category and unknown-price filters, and one expandable editor at a time. The stable-ID JavaScript catalog—not the visible DOM—is the complete draft.
- Preserve off-page edits, failed-save inputs, base revisions and manual-replacement intent. Show changed-dish counts and sticky reviewed-save controls. Review remains mandatory after importing.
- Show job phases, processed batches/pages, retained dishes, sanitized errors, cooperative cancellation and explicit retry. Reconnect by reading status; do not restart AI on reload or claim a job stopped because polling lost its connection.
- Preserve server-owned source/page receipts and partial-coverage warnings. An import finishing is not proof of the entire website inventory.
- Recommendation counts distinguish the entire catalog screened from the at-most-40 AI shortlist; never imply all 500 dishes were sent to DeepSeek.
- Acceptance and exact boundaries: `large-menu-manual-tests.md` and `large-menu-contract.md`. Physical-phone/Safari behavior remains separate from automated viewport checks.


## Step 4: review-linked personalization
- Preserve the Corner Diner palette, typography, stable routes, and craving-first primary journey. Meal history and learned tastes remain secondary.
- Reviews support manual entry or a server-verified saved-menu dish, including an I ordered this entry point on grounded recommendations. Capture restaurant/menu facts at save time; do not relabel old meals when a new menu is read.
- Separate Pending suggestions from Confirmed tastes, with exact source quotes and review links. Confirmation is explicit; user edits are labeled rather than falsely attributed to the original quote. Explain that learning means saved-information personalization, not model training or medical inference.
- Keep shared locks, original dirty edit versions, photo prerequisites, and visible save/error states. Read-only refreshes do not advance a dirty save base or overwrite unrelated unsaved profile fields. Clear/reset must remove editing fields, retained photos, quotes, and stale async callbacks.
- Show the class-service unencrypted-HTTP privacy warning before explicit analysis. Only notes are analyzed, not meal photos or hard-profile fields; no automatic model calls on save/load/confirmation.
- Wrap long notes/terms and keep evidence/edit controls keyboard-usable at 320px. See the step-4 contract and manual tests for acceptance boundaries.

## Recommendation context and service errors
- Keep the checked-out visual system; this focused readability change does not restore an older theme.
- Separate restaurant/source/review status from labeled craving, budget and preference/restriction fields. Explicitly show unknown/not-provided values and no-currency-conversion wording; do not compress them into a single prose paragraph.
- Use safe text nodes and semantic label/value groups that wrap at 320px. Preserve source provenance, partial-coverage notices, navigation, saved revisions and all shared operation locks.
- Distinguish recommendation timeouts, unavailable/busy service, unusable model output and stale state using static, sanitized explanations. Never echo provider bodies/keys/URLs or invent fallback dishes; retry remains explicit.
- Photo, manual and website menu sources share the reviewed-menu ranking contract. See `recommendations-troubleshooting.md` for the observed upstream timeout and remaining live-service verification limits.
- Menu reading and recommendation generation share a native, theme-token-based progress component: rounded cream track, solid accent fill, matching labels and reduced-motion support. Show measured completed/total parts for link jobs, or explicitly labeled completed workflow steps for opaque photo/PDF/AI requests. Never invent an AI completion percentage, ETA or timer-driven fill. Retain a static completion bar after validated success; reset on error/clear/invalidation and stop elapsed timers. Partial imports retain measured coverage and an explicit partial label.

## Review-triggered learning
- Saving a new or edited review saves the review first, then updates active learned tastes from that review's eligible notes under one shared write lock. No separate Suggest/Confirm step is required. Preserve other unsaved form drafts and original edit revisions.
- Disclose before Save that eligible sample notes go to class AI over unencrypted HTTP; do not send meal photos or hard-profile fields for learning. Ratings alone are not taste evidence, and full sensitive notes are excluded server-side.
- Show “Review saved. Updating preferences…” followed by the outcome. A failed learning request must not pretend the review failed or invite another review creation. Offer Retry preference update only for known retriable HTTP failures; uncertain network outcomes require a saved-history refresh, never an automatic retry.
- The learned-preferences page shows Active learned tastes with evidence and edit/delete/reset controls. Keep earlier pending suggestions compatible without implying newly automatic tastes were manually confirmed. Do not show a separate Update preferences button. Re-saving a review on Meal history is the explicit re-analysis action. Clear praise or criticism of food qualifies even without “I like” wording; neutral descriptions must not create tastes. Show an honest no-new-tastes outcome when extraction is empty.
- Keep Clear, identity/revision fencing, operation locks and safe error text across both requests. Active learned tastes are soft context only and never override explicit profile restrictions.

## Meal history layout
- Use one Upload meal photo input for JPEG/PNG/WebP up to 10 MB, with existing resizing, metadata removal, preview/removal, busy-state protection and saved-photo retention. Do not expose a separate camera/capture choice. Keep photo help short and preserve a concise visible unencrypted-HTTP/sample-notes warning before automatic review learning.
- Review source can remain manual or use Choose restaurant & dish: select a restaurant, search its dishes, then select the dish. The app stores one current reviewed menu, not a menu archive for every restaurant bookmark. Current-menu choices retain server-validated item IDs and the originally captured menu revision. Restaurant-grouped past meals supply only previously reviewed dish names, copied into a new manual review with explicit provenance; never claim they are current menu facts or fetch a bookmarked menu automatically.
- Show newest meals first, five per page, with full-history search and restaurant filtering. Keep full notes in native Read notes disclosures and photos as compact thumbnails; Edit/Delete stay accessible. Preserve the active page/filter and open notes during same-data refreshes. Preference-evidence links must reveal and focus an off-page review rather than become broken links.
- Put Clear meal history in a collapsed History options menu beside Your meals, never as a standalone button between the form and history. Retain destructive confirmation, existing scope (reviews and derived tastes only), busy locks and close the menu after successful clearing.
- Retain automatic save-to-learning, learning-only retry after partial failure, manual-entry compatibility, immutable review snapshots, original edit revisions, guest/account isolation and Clear fencing. Pagination/search are presentation-only and make no model requests. No backend schema, archive or provider change is part of this refactor.

## Dish recommendation layout
- Keep setup compact: restaurant and review status remain visible; saved craving, budget, restrictions, spice and active learned tastes stay available in a collapsed Preferences and budget disclosure. Preserve the disclosure's open state during background refreshes.
- Show compact responsive cards (three columns on wide screens, two on tablets, one on phones). Display each description once, name and price together, budget status, and server-provided match reasons as a Why this fits list. Do not invent more specific rationales than the saved result supplies.
- Consolidate the standard allergy/cross-contact/religious-compliance caveats into one visible shared notice. Keep dish-specific cautions visible. Preserve exact additional menu evidence, neutral Menu note text, and detailed price/budget uncertainty in optional Menu details; do not infer that a price-note string necessarily describes prices or spice. Keep exclusion reasons and catalog counts in expandable screening details; retain source links and nonstandard warnings.
- Remove the redundant Your next order and Good matches, not made-up dishes sections. After a current explicit generation succeeds, focus and reveal Recommended for you (or the no-match heading) only while the user remains on the recommendations view. Never scroll for passive reloads, stale completions or another view; failures retain prior results and retry remains explicit.
- Keep measured progress and elapsed time. Use a compact completed bar labeled Recommendations ready without repeated explanatory copy. Preserve generation/learning routing, source validation, hard restrictions, drafts, shared locks, revisions, saved results and I ordered this handoff. No backend or model-prompt change is part of this layout refactor.

## Menu setup and review layout
- Keep one primary Upload menu action below compact JPG/PNG/WebP photo and restaurant-link inputs. Manual entry is a tertiary action. Preserve existing WebP support, but do not reintroduce the removed PDF-file upload option. Existing document support behind restaurant links and meal-photo handling are separate and unchanged. Selecting an input or saving a restaurant remains non-AI; reading is explicit.
- Place measured progress and import controls directly beside the upload action. Explicit reads reveal progress in the viewport; passive recovery must not unexpectedly scroll the page.
- Keep Saved restaurants as a separate, collapsed, small-heading disclosure after the menu review, never between the input and extracted dishes. Preserve Save link, Read, Visit, Remove, storage isolation and busy locks.
- Put Save reviewed menu and Continue to dish recommendations together at the top of the review in a viewport-sticky action bar. Emphasize Save for unreviewed/dirty menus and Continue once saved. Continue is a non-submit button and remains gated by a successful explicit save; extracted menus are not automatically approved.
- Keep ten compact dish summaries per page. Full descriptions remain in native Description disclosures and the edit fields; search, category filters, off-page edits and the authoritative 500-dish model remain intact. Do not render per-dish source links; retain server provenance and the single menu-level original-source link and coverage warnings.
- Show review-save errors beside the sticky controls and preserve edits after failure. Use `overflow: clip` on the rounded shell rather than `overflow: hidden`, which traps sticky positioning in a non-scrolling ancestor. Allow scroll margin for editors below the action bar and retain keyboard/focus/touch affordances.
- Remove repeated Next/check/save instructions, technical bookmark explanations and the sample-menu/HTTP notice beneath the upload controls. Keep essential source-coverage and staff-confirmation warnings; transport privacy remains documented in System status and the README.

## Plain-language menu review
- Keep instructions short: “Check the dishes and prices. Edit anything that needs fixing.” Keep a separate concise staff-confirmation allergy caution; do not repeat the removed sample-menu/HTTP notice under the upload panel.
- Show “Reviewed menu saved” separately from source/coverage. Keep the original source link and one brief missing-dishes warning visible. Place file type, batch/page counts, limits, detailed errors and original warnings in keyboard-accessible native Import details/Menu notes disclosures; omit meaningless 0/0 page counts.
- Preserve all provenance, server-owned warnings and scope limits in the underlying data; simplifying presentation must not imply complete coverage or verified safety.
- Do not let full-width action styles resize visually hidden legacy buttons to viewport width. They can create horizontal overflow even when clipped; primary upload and progress controls must fit at 320px.
