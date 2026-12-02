# Step 3 manual bug-testing checklist

Run the actual app at `http://127.0.0.1:8014`, not a static-only preview. Use a separate sample guest/private window if you want to keep your current work. These are **expected behaviors to check**, not a claim that every restaurant site is supported. No step-4 learning/accounts/deployment is included. Report the input URL, action, exact message, browser/viewport, and expected-versus-actual result; omit cookies, keys, personal restrictions and private links.

## Sample setup

Save a sample craving such as `Something light with tomatoes` and an optional sample profile: vegetarian, favorites `Tomatoes, herbs`, budget `20 USD`. Use public menus only. The class AI services use unencrypted HTTP, so do not enter private information. A public practice menu is `https://himeshkohad.github.io/Cafe-Menu/` (an MIT-licensed practice page by Himesh Kohad, not a verified operating restaurant). Availability/content can change. A public PDF practice input is `https://www.cafebarcarizma.com/_files/ugd/1ce820_f0ded2f3862d4f8d83e73c13181a556e.pdf`; compare the import with the current PDF rather than treating any listed price as a current offer. The included `tests/fixtures/sample-menu.png` remains the photo regression fixture.

## Main functionality

| Check | Action | Expected behavior / bug signal |
| --- | --- | --- |
| Explicit action | Paste a public menu URL; save the link or reload without clicking Read menu from link. | No website/AI import occurs automatically. Save/Open/Remove link still work independently. |
| Saved-link reading | Save two different links, confirm the input clears, then choose Read saved menu on the second entry. | Only the selected link is imported. Both bookmarks remain, review is still mandatory, and cancel/failure must preserve any separately typed URL. |
| Current URL | Save one URL, then type a different public menu URL without saving it. Click Read menu from link. | Import uses the current input, not the stale saved link. |
| Direct HTML menu | Read the practice menu or a small public text menu. | Named dishes appear for editing; source link matches the document actually read. No invented ingredients/prices/currency. A dollar sign alone is treated as USD; other currencies require their literal ISO code. |
| Large menus | Read a public menu with over 40 entries, such as `https://dtf.com/en-us/menu`. | Do not reject an otherwise valid oversized extraction. Import at most 40 source-verified entries with an explicit partial-menu warning/count when limited; retain that notice after review, reload, and recommendations. Do not assume every website dish is included. |
| Homepage discovery | Paste a small restaurant homepage containing a same-site menu link. | Import attempts its actual menu anchor and displays the final menu document, not just the homepage. If no readable same-site menu exists, give its direct URL or use photo/manual fallback. |
| Text PDF | Paste a direct public PDF menu with selectable text, no more than five pages. | Dishes appear with PDF provenance and mandatory review. It must not pretend the file was a photo upload. |
| Direct menu image | Paste a direct public JPEG/PNG/WebP menu URL. | Vision extraction works, while provenance remains a website import with the actual image URL. No auto-review. |
| Import feedback/focus | Start an import from a narrow viewport, including after a long existing menu. | Progress/errors appear beside the link action. Success brings review into view and focuses its first field; failure/cancel preserves input and does not jump focus. |
| Review gate | After import, try to proceed to recommendations without saving. | Generate/continue cannot use an unreviewed imported menu. |
| Correct/save | Correct a name, price, description or currency; add/remove a dish; save reviewed menu; reload. | Your changes and actual URL provenance remain; missing prices are blank/null, not zero. |
| Generate | Generate after saving the review. | At most three dishes, all from the saved imported menu. Names/prices match it, source remains visible, and unknown budget comparison is explicit. No allergy-safety guarantees. |
| Stale context | Change/save your craving/profile or edit a dish after generating. | Old recommendations become stale/hidden; unsaved changes must be saved before regeneration. |
| Ordinary provenance | Correct an imported dish and save. | Still identified as a website menu; the original requested URL and final source remain associated. |
| Manual/photo replacement | Replace an imported menu with manual entry, then separately with the sample photo. | Confirm first. On successful replacement, source becomes manual/photo respectively and no old website URL is presented as the new menu source. |

## Errors, overlaps, and data protection

| Check | Action | Expected behavior / bug signal |
| --- | --- | --- |
| Cancel replacement | Make unsaved edits, click Read menu from link, then cancel confirmation. | Keep all edits, the URL input, saved menu and prior results. No import request. |
| Invalid scheme | Try a blank value, `javascript:alert(1)`, `file:///etc/passwd`, or a malformed URL. | Clear validation failure; no website/AI request or saved-data change. |
| Local/private targets | Try `http://127.0.0.1/` or `http://169.254.169.254/latest/meta-data/`. | Refused as non-public targets. No internal content is fetched or shown. |
| Unsupported website | Try a login/CAPTCHA/JavaScript-only or non-menu page. | Explain that the menu cannot be read, offer direct URL/photo/manual entry, and never invent a plausible menu. |
| Unsupported PDF | Try a scanned/image-only, password-protected, malformed or over-five-page PDF. | Explicit failure/photo fallback, without clearing prior work or pretending OCR succeeded. |
| Size/timeout | Try a very large document, slow site, or broken URL. | Bounded failure; the app unlocks for retry and prior input/menu/results remain. |
| Offline/retry | In DevTools Network, select Offline before importing; then return Online and retry. | Friendly error with retained input/work. A later retry can succeed; no permanent busy state. |
| Duplicate clicks | Click Read repeatedly while a request is pending. | One active import. The button and conflicting operations remain locked. |
| Other actions while busy | During import, try Analyze photo, manual replacement, clearing, saving profile or feedback. | No overlapping save/AI operation or accidental re-enable when a photo finishes decoding. |
| Stale tab | Open the same guest in two tabs; save menu changes in A, then import from stale B. | B reports a conflict rather than overwriting A; unsaved B input remains. |
| Late result after a change | In A start a slow import; in B change/save the craving/menu or clear the guest. | The late import must be rejected, not resurrect old data or overwrite newer work. |
| Guest isolation | Import in a regular browser window, then open a separate private guest. | Private guest cannot see the original guest's menu/results. |
| Restart | Save an imported reviewed menu, refresh/reopen the browser, and ask Hermes to restart the local app. | Menu, review state and source URL survive in the same guest. |
| Clear | Cancel clearing once; then confirm Clear saved data in a sample guest and refresh. | Cancel preserves everything; confirmation clears only that guest, including imported menu and source/results. |
| Safe rendering | Use a manually entered dish containing `<img src=x onerror=alert(1)>`; or import a page with markup-like visible menu text. | It appears as literal text and executes nothing. |
| Mobile/keyboard | Check 320/390px widths, long URLs, source links, expanded navigation, keyboard Tab/Enter/Escape. | No horizontal overflow, hidden action labels, unreachable controls or broken focus. |
| Existing features | Retest photo extraction/review/ranking, manual menus, link Save/Open/Remove, profile/craving saves and meal reviews. | No regressions. Project brief remains absent. |
| Static preview | Open the restricted browser-only preview, if running. | Import is unavailable and honestly labeled; saving/opening a link still works, without fake AI output. |

## Intentional limits, not bugs

- One-level, same-origin discovery, not a complete site crawler. Paste third-party menu URLs directly.
- No JavaScript execution, login/CAPTCHA bypass, or guaranteed restaurant-site compatibility.
- Text PDFs only; no scanned-PDF OCR. Use a menu screenshot/photo instead.
- At most 40 extracted dishes; inspect completeness against the linked source.
- No currency conversion, inferred missing prices, certified religious compliance or allergy-safety guarantees.
- Physical-phone Safari/camera behavior and deployment connectivity remain separate from viewport testing; a phone's localhost is not this computer.
