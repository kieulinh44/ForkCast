# Large-menu acceptance contract

This extends step 3; it does not add accounts, learning, deployment, JavaScript execution, or scanned-PDF OCR. The earlier synchronous import endpoint remains compatible with its original limits. The normal link-reading UI uses the background job API.

## Four different limits

- **Saved/reviewed catalog:** 1–500 dishes, with an optional category copied from the source or edited by the user.
- **Visible review:** 10 compact rows per page. Search spans the entire catalog's names, descriptions, and categories. Category and unknown-price filters do not delete or exclude off-screen dishes from saves or recommendations.
- **Text extraction:** bounded, overlapping source batches, with a 40-dish target per model request. Oversized results must never be silently truncated and called complete. Every retained candidate must pass schema and source verification.
- **Ranking:** deterministic conflict/budget filtering and retrieval consider the entire saved catalog. At most 40 eligible candidates are sent to DeepSeek; at most three grounded selections are returned. `catalog_counts` distinguishes catalog screening from the smaller AI shortlist.

Repeated entries from genuinely different categories, source pages, or documents retain their distinct facts; exact repeated overlap within one scope is deduplicated. Conflicting restaurant names or explicit currencies across merged scopes must not be silently assigned the first batch's metadata. Unknown currency remains unknown.

Cached retry work belongs to a specific source version. A refetched document must match the original content fingerprint before successful cached results can be reused; if it changed, preserve the existing menu and require a fresh explicit Read. Unfinished planning and unfinished adaptive postprocessing cannot count as completed coverage after restart.

A job finishing successfully means its selected source/batches were processed, **not** that every menu, variation, location, or dish on an entire website was discovered. Confirm source coverage and prices yourself.

## Review state

The JavaScript catalog, keyed by stable dish IDs, is authoritative; rendered form fields are not the complete catalog. Paging, filtering, closing an editor, and failed saves preserve off-page changes. Only one dish editor is expanded at a time. Changed-dish counts and a sticky save bar keep review/save status visible. Import success remains unreviewed until the user explicitly saves the reviewed menu.

Ordinary review preserves server-owned source URLs, import coverage, and per-item page/source metadata. Clients cannot submit fabricated provenance or coverage receipts. Explicit manual/photo replacement clears old website metadata. A dirty editor keeps its original base revision if another tab changes the menu.

## Background-job API

All writes require the existing same-origin/JSON/request-header protections and current guest cookie. Start/retry also require current menu/state revisions.

| Operation | Request | Response |
| --- | --- | --- |
| `POST /api/menu/import-jobs` | `{url, menu_revision, state_revision}` | HTTP 202, `{job}` |
| `GET /api/menu/import-jobs/active` | None | `{job: null}` or the guest's latest job |
| `GET /api/menu/import-jobs/{id}` | None | `{job}`; another guest's ID is not readable |
| `POST /api/menu/import-jobs/{id}/cancel` | `{}` | `{job}`; cancellation is cooperative |
| `POST /api/menu/import-jobs/{id}/retry` | `{menu_revision, state_revision}` | HTTP 202, a new `{job}` using cached successful batches |

Summary fields: `id`, `status`, `phase`, `total_batches`, `completed_batches`, `failed_batches`, `total_pages`, `processed_pages`, `item_count`, sanitized `errors`, `cancel_requested`, `committed`, and an optional published `menu_revision`.

Active statuses: `queued`, `running`, `cancelling`. Terminal statuses: `complete`, `partial`, `failed`, `cancelled`, `interrupted`. A partial job can publish verified dishes with a persistent coverage warning. A completely failed, cancelled, or interrupted job must not replace the old menu/results. Publishing rechecks the original guest/state/menu revisions transactionally; network/model work never holds that transaction.

GET/poll/reconnect must never call a model. Refresh can reconnect to an already running job. Retrying failed work is an explicit POST, not an automatic page-load action. A lost network response is not evidence that the server stopped: the UI must recover status without starting another import or permitting a competing save. Cancellation prevents future batches and publishing; an already running bounded model call may take time to finish.

SQLite schema 3 adds durable jobs without replacing existing guest/workflow rows. Orphaned jobs become interrupted rather than automatically resuming AI work. Clearing this guest's saved data removes its jobs as well as its workflow; late workers cannot resurrect either.

## Resource and security boundaries

The job path allows at most 10 MiB per public document, 30 selectable-text PDF pages, 250,000 aggregate source-text characters, and 60 extraction batches/model calls across a cached retry chain. Each model call has a 90-second deadline within a 15-minute overall job deadline. Retention keeps the newest five jobs per guest (the new active job plus four recent terminal jobs); explicit retry copies successful results before pruning. The legacy path retains its smaller defaults. Original downloaded pages, PDF files, and image bytes are not stored; bounded extracted text and verified batch results can be cached privately in SQLite for explicit retry.

Keep the existing two global import slots, per-guest operation guard, request/body limits, DNS/IP validation and pinning for every redirect, original TLS Host/SNI with certificate verification, no proxy/cookie/credential forwarding, standard ports only, depth/tag limits, and isolated PDF subprocess resource/decode/output guards. Discovery is one level, at most two actual same-origin menu links, and accepts a source only after model/schema/source validation succeeds; readable original-page fallback remains available.

Some sites expose only a JavaScript shell, require a location/login, block automated requests, or publish image-only PDFs. Return a truthful failure/coverage warning and preserve the user's work. Do not invent dishes or bypass restrictions. Provide a direct selectable-text PDF/menu-image URL, upload a menu photo, or enter dishes manually instead.

## Verification and manual acceptance

See `large-menu-manual-tests.md` for concrete manual checks and `large-menu-verification.md` for executed evidence. Earlier checkpoint reports do not establish that this extension passed.
