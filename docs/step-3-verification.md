# Step 3 verification record

Observed locally on November 27, 2026. Baseline: `f606fbf`; step-3 work is local and uncommitted/unpushed. This file records execution, not a guarantee that arbitrary restaurant sites will work.

## Real external checks

- The public author-published practice page `https://himeshkohad.github.io/Cafe-Menu/` was fetched through the actual DNS-pinned/certificate-verified transport: HTML, 2,403 bytes. Its nine listed names and numeric prices were compared against the actual source. There is no explicit currency code: currency remained null, and a USD budget was not treated as comparable.
- The explicit Playwright AI suite exercised public-page import → unreviewed editor → saved review → reload/source persistence → actual configured DeepSeek ranking. Recommended names/prices matched this menu, and unknown currency/budget warnings remained. The sample guest was cleared afterward. These are real model/network results, not simulated API responses.
- A separate fresh-process API check imported `https://www.cafebarcarizma.com/_files/ugd/1ce820_f0ded2f3862d4f8d83e73c13181a556e.pdf` through the real fetcher/PDF subprocess/configured text service. It returned 27 menu entries, null currency, required review, and preserved actual PDF provenance when saved. Its isolated sample database/guest did not touch an existing user workspace. The PDF may contain variants/supplements and must be compared with the original; listed prices are not claimed as current offers.
- An additional parser-only check fetched the Living Desert Bighorn Cafe PDF (619,413 bytes) and extracted 6,824 characters after adding the required fontTools dependency. This was a parser check, **not** a full AI import/ranking claim for that PDF.
- The separate explicit AI suite also reran the existing actual Qwen photo/API flow and complete photo-review-ranking browser flow. All three explicit AI tests passed again after the final discovery-fallback/resource-bound fixes. The real public PDF API check also passed again with those fixes.

## Regression and independent setup evidence

The final clean-source run after the discovery-fallback/resource-bound fixes passed **245 backend tests, 18 JavaScript tests, 95 browser regressions, and 11 real-backend browser tests**. A source snapshot excluding private `.env`, real databases, installed dependencies and Hermes state installed its locked dependencies in a fresh Python 3.12 environment and ran without class credentials. Reviewed menu/profile persistence survived a real isolated server OS-process restart.

Ordinary suites mock external websites/model HTTP where needed; they do not call class services. Fetch transport tests exercise actual `http.client` plumbing with mocked sockets/TLS, including numeric IP pinning, original-host SNI, certifi verification, redirects, DNS/public-address checks, framing/size/deadlines and detached TLS response bodies. PDF tests exercise real short-lived subprocesses with synthetic documents.

Existing test-only warning: Starlette's HTTPX test-client deprecation. No inference uses reasoning as a fallback or treats truncated output as success.

## Issues caught and addressed during integration

- Python 3.12's local default CA store failed public HTTPS validation: use the pinned certifi store, retaining hostname verification and `CERT_REQUIRED`; never disable TLS.
- A valid nonzero PDF cross-reference subsection triggered an overly broad warning rejection. Only the exact verified benign diagnostic was exempted; mismatched object IDs and other parser diagnostics remain rejected.
- Embedded CFF fonts required fontTools for full text mapping; the dependency is declared and locked, rather than ignoring missing-font diagnostics or accepting possibly partial text.
- Integer menu prices must survive even when currency is unknown. Text-extraction instructions now explicitly preserve integer prices and exact source casing.
- Default reasoning could consume the entire extraction budget without final JSON. The configured DeepSeek/vLLM service was explicitly verified with `reasoning_effort: none`; fact extraction requests that mode. Ranking/photo protocol behavior is unchanged. Only complete, model-matching final JSON and source-verified facts are accepted.
- Raw HTML can contain large inert scripts/styles while its visible menu is short. Keep the raw-byte bound and apply the 60,000-character bound to extracted visible text, not discarded assets.
- Redirect/final URLs must fit the same 2,048-character source contract that the browser can render safely.
- Import progress/errors need a visible status beside the link action; successful imports move focus to review, while cancellation/failure preserves input and focus.

## Review status and final rerun

Implemented and regression-verified: HTML structural bounds and discovery fallback correction. The final clean-source run and explicit real-model reruns passed. All three independent review scopes **passed**, including the final orchestration/UI rereview after its 94 focused tests. No blocking security or logic findings remain in the reviewed step-3 scope. The independent PDF worker review **passed** (28 focused tests plus extra protocol/resource checks; no blocking issues), and the independent SSRF/HTML rereview **passed** after independently rerunning all 44 focused tests and the original adversarial input. A synthetic embedded-font compatibility regression was suggested as nonblocking; real font compatibility was checked separately after installing the locked fontTools dependency. The fetch/security reviewer independently reproduced the HTML unmatched-closing-tag CPU issue (no concrete SSRF/DNS-pinning/TLS bypass found); its separate focused fix now rejects the same 450,000-byte reproduction with HTTP 422 in 0.00168 seconds. The orchestration reviewer reproduced the first-unreadable-candidate discovery issue; its separate focused correction now validates each candidate before selection, retries within the explicit budgets, and preserves original-page fallback. The counts above include both final fixes.

## Visual/manual boundary

Actual imported-menu review and recommendations were captured at desktop and 390px widths. Source links and unknown-currency/budget warnings were visible, without clipping. The paprika dish-editor border is a shared brand accent, not an error state (confirmed in CSS). Automated responsive checks include all eight views at 320/390/768/1440px. Physical-phone Safari/camera behavior, deployment-host connectivity and Docker runtime were not exercised in this checkpoint.

One-level same-origin discovery, up to 40 extracted dishes, text-only PDFs and explicit photo/manual fallback remain intentional limits. No login/CAPTCHA bypass, JavaScript execution, learning, accounts, deployment, currency conversion or food-safety certification is implemented.

Added-code static checks found no matched common credential/private-key patterns, shell-enabled subprocess calls, eval/exec, pickle loading or formatted-SQL patterns. `.env` and real SQLite data remain Git-ignored. This is a targeted scan, not a claim of exhaustive security assurance.
