# Latest-main and step-3 integration

## Preserved work and source versions

- Fast-forwarded local `main` from `f606fbf` to `5865473` (PR #3, including `eae0764`: multiple saved menu links, logo, and menu-flow integration).
- Preserved the original uncommitted step-3 work in recovery stash `6d80ffadfacf88e417c8245986d4156c8eb5b752` before updating. The stash remains available; ignored private configuration and real SQLite data were not removed/replaced.
- Reapplied step 3, resolved the two text conflicts, and left the combined changes **uncommitted and unpushed**. No merge commit was needed for the fast-forward.

## Reconciliation decisions

- README: retain both the complete 50-link/legacy-compatibility description and step-3 importing/limits/privacy disclosures. The older disclosure omitting website reads was superseded.
- Restaurant-menu controls: Read menu from link remains primary; saving a bookmark is secondary. Remove the obsolete single-link Open/Remove controls because individual saved rows provide Visit/Remove.
- Preserve the upstream logo, saved-link list, URL normalization/deduplication, legacy `menuUrl` compatibility, optional `menuUrls` persistence and failure-safe saved-list behavior.
- Each saved row now has an explicit **Read saved menu** action. It imports that selected URL through the same existing guarded path, does not overwrite a separately typed URL, and does not change the bookmarks. Saving still clears the input without fetching or analyzing a website.
- Preserve all photo/manual/public HTML/PDF/image import, review, source provenance, recommendation, guest-isolation, clearing, timeout, and stale-revision behavior. No Project brief tab or later-stage learning/accounts/deployment was added.

## Executed verification

A clean source snapshot excluded `.env`, real user databases, installed dependencies and Hermes state; installed the locked Python/Node dependencies into a fresh Python 3.12 environment; and passed:

| Check | Result |
| --- | --- |
| Backend suite, including incoming branding/multiple-link coverage | 255 passed |
| JavaScript unit/packaging suite | 20 passed |
| Browser regression suite, including both original branches and integration cases | 117 passed |
| Real-backend browser suite | 12 passed |
| Real Qwen/DeepSeek API/browser suite | 3 passed |
| Isolated OS-process restart preserving reviewed menu/profile | Passed |
| JavaScript syntax and Git whitespace | Passed |

The live website case now saves two bookmarks, verifies that saving clears the input, explicitly reads the second entry, checks nine source names/prices with null currency, saves/reloads the review, and generates only source-backed recommendations with unknown-budget warnings. The unselected bookmark is not imported. These were actual configured-model/public-page requests; ordinary network tests remain explicitly mocked.

Twelve integration browser cases cover exact selected URL/revision, saved-list persistence, mandatory review/provenance, cancel/502/409 input preservation, duplicate/overlapping action protection, readiness/clear races, browser-only preview, and 320px keyboard/layout. The existing 31 import cases still pass.

Desktop homepage and 320px saved-list screenshots were captured and inspected: the upstream logo and diner theme remain coherent, all three row actions are readable/tappable, images load, and the 320px DOM has no horizontal overflow. Actual imported review/recommendation screenshots were also captured by the live AI case. Tests use separate sample guests and clear only their own state.

A pre-existing test-only Starlette/HTTPX deprecation warning remains. Physical-device Safari/camera testing, public deployment, and a Docker runtime build were not exercised.

## Independent review

Independent integration review **passed**: no blocking security or logic errors. The reviewer independently ran all then-existing 42 focused import/integration browser tests plus 20 unit tests. One nonblocking saved-link help-text clarification was addressed with a separate observed RED→GREEN browser regression; the final clean-source run above includes that additional case. No runtime behavior changed after the review.
