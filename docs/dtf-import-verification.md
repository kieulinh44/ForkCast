# DTF large-menu import regression

## Reproduced failure

Input: `https://dtf.com/en-us/menu`.

The real public fetch succeeded: HTML, 1,543,984 bytes, 18,989 extracted visible characters. The configured text service returned HTTP 200, complete final JSON (`finish_reason: stop`), no reasoning output, and 85 entries. The old `TextMenu` schema rejected the entire result because its item list exceeded 40; the API returned sanitized HTTP 502 and the browser displayed its generic unusable-response message. This was not a site-blocking or JavaScript-only failure.

An isolated sample-database API script reproduced the exact failure without using the user's guest cookie. A deterministic synthetic 41-entry regression also failed with the same 502 before the fix.

## Fix and boundaries

- Internally accept at most 200 text-extraction candidates under the unchanged final-response byte limit.
- Validate the complete response schema and exact source support for **every candidate**, including any discarded tail, before retaining the first 40. Invalid or ungrounded tail entries still fail closed; 201 entries safely reject.
- Keep stored/edited/client menu payloads limited to 40. Exactly-40 and smaller successful results retain their previous shape.
- Oversized valid results carry server-owned `extracted_item_count` plus an explicit partial-menu warning. This is a count of verified AI-extracted entries, not a guaranteed count of all dishes on the website.
- Preserve the receipt/warning through ordinary review, reload and recommendations; do not duplicate the recommendation warning. Explicit manual/photo replacement removes the old receipt.
- Keep URL security, original source links, revisions, guest isolation, response caps, model prompts and mandatory review unchanged. Clients cannot provide the count or other provenance fields.

## Observed verification

After the fix, the same real isolated DTF API request passed: all 85 entries had source support, 40 were imported, source URL was unchanged, and review remained required.

The explicit real-browser/model regression then read the same DTF URL, verified the 40-entry editor and partial warning, saved/reloaded the review, generated one source-backed recommendation using sample preferences, and verified that the partial warning/count remained in results. A screenshot showed the explicit “first 40 of 85” notice and the caveat that this is not a guaranteed website total. Price/currency uncertainty remained visible. Only the test guest was cleared.

Final secret-free clean-source setup and regression run:

| Check | Result |
| --- | --- |
| Backend | 270 passed |
| JavaScript unit/packaging | 20 passed |
| Browser regressions | 118 passed |
| Real-backend browser tests | 12 passed |
| Explicit real-AI suite, including DTF | 4 passed |
| Isolated process restart persistence | Passed |

The 4-test AI run was explicitly enabled with `FORKCAST_LARGE_MENU_URL=https://dtf.com/en-us/menu`. Without that environment variable, the large-menu live test is skipped; ordinary suites remain offline. Existing Qwen photo/API and browser flows and the two-bookmark saved-link read case also passed in that live run.

A pre-existing test-only Starlette/HTTPX deprecation warning remains. No user workspace was replaced, no private dietary data was submitted in these tests, and no Git commit or push was made. The local app server was restarted to load the fix.

## Independent review

Independent focused review passed with no security concerns, logic errors or suggestions. The reviewer reran 61 offline tests and verified complete candidate validation before limiting, safe rejection of invalid tails/201-item results, unchanged client limits, server-owned receipts, notice persistence, replacement cleanup, and existing provenance/revision/operation guards.
