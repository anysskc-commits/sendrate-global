# SendRate Global — Priority 1 verification report

Production site: https://anysskc-commits.github.io/sendrate-global/
Production baseline commit: 57fe683 (PR #26).
Fix branch: verify/priority1-live-foundation.

## Scope

The deployed production site was opened in Chromium using Playwright and checked against independent requests to the live Frankfurter and ExchangeRate-API services. Only checks marked **(intercepted)** altered network responses, in order to test outages and edge cases. The currency-coverage checks also blocked remittance-provider traffic, while leaving exchange-rate feeds live. The proposed fixes were then tested by serving the changed files locally, still using live rate feeds. The fixes have not been merged or deployed, so the production site still contains the baseline behaviour.

- https://anysskc-commits.github.io/sendrate-global/ — 2026-12-29 18:42 NPT to 2026-12-29 18:43 NPT
- https://anysskc-commits.github.io/sendrate-global/ — 2026-12-29 18:43 NPT to 2026-12-29 18:44 NPT
- https://anysskc-commits.github.io/sendrate-global/ — 2026-12-29 18:44 NPT to 2026-12-29 18:46 NPT
- https://anysskc-commits.github.io/sendrate-global/ — 2026-12-29 18:48 NPT to 2026-12-29 18:48 NPT
- https://anysskc-commits.github.io/sendrate-global/ — 2026-12-29 18:49 NPT to 2026-12-29 18:49 NPT
- http://127.0.0.1:38907/ — 2026-12-29 18:46 NPT to 2026-12-29 18:47 NPT
- http://127.0.0.1:38907/ — 2026-12-29 18:48 NPT to 2026-12-29 18:49 NPT

## Results by area

| Area | Deployed production (before fixes) | Proposed fixes (local server, live feeds) |
|---|---|---|
| A. Conversions and selection | 15/24 passed, 9 failed | 24/24 passed |
| B. Rate feeds and fallback | 16/17 passed, 1 failed | 17/17 passed |
| C. Historical data | 13/14 passed, 1 failed | 14/14 passed |
| D. Currency coverage | 0/2 passed, 2 failed | 4/4 passed |
| E. Production quality | 10/13 passed, 3 failed | 12/12 passed |
| **Total** | **54/70 passed, 16 failed** | **71/71 passed** |

These are counts of test checks; some checks cover many currencies or pages. The two interruptions caused by errors in the initial test script are excluded from these counts; both sections were rerun.

## Individual checks

| Area | Check | Production before fixes | Proposed fixes (local) | Evidence from proposed-fix run |
|---|---|---|---|---|
| A | Forward and inverse rates are reciprocal within 2% | PASS | PASS | {"pairs": 169} |
| A | Browser Back and Forward restore the selected route | PASS | PASS |  |
| A | Changing sending or receiving country updates currency, including shared EUR and USD | PASS | PASS | {"changes": 18} |
| A | Live currency catalogue loaded | PASS | PASS | {"currencies": 169} |
| A | KRW converted amount uses 0 decimal places | FAIL | PASS | {"displayed": "165,025 KRW"} |
| A | Reload restores the shared route | PASS | PASS | ['EC', 'JP', 'USD', 'JPY', '250'] |
| A | Cross-rate rejects legs dated 10 days apart (intercepted) | PASS | PASS |  |
| A | Boundary amount 1000000000 USD→NPR is displayed without losing value | PASS | PASS | {"displayed": "149,580,000,000.00 NPR"} |
| A | Swap exchanges countries and currencies and preserves unrelated URL parameters | PASS | PASS |  |
| A | Every catalogue currency converted in both directions by the deployed FX engine | PASS | PASS | {"currencies": 169, "conversions": 338, "methods": {"direct": 322, "direct-secondary": 16}} |
| A | JPY converted amount uses 0 decimal places | FAIL | PASS | {"displayed": "20,079 JPY"} |
| A | KWD converted amount uses 3 decimal places | FAIL | PASS | {"displayed": "38.369 KWD"} |
| A | Converter rejects partially numeric input and clears previous data | FAIL | PASS |  |
| A | OMR converted amount uses 3 decimal places | FAIL | PASS | {"displayed": "47.467 OMR"} |
| A | INR converted amount uses 2 decimal places | PASS | PASS | {"displayed": "11,529.00 INR"} |
| A | Boundary amount 0.000001 IRR→USD is displayed without losing value | FAIL | PASS | {"displayed": "0.00000000000049506 USD"} |
| A | Boundary amount 0.01 USD→KWD is displayed without losing value | PASS | PASS | {"displayed": "0.003108 KWD"} |
| A | Converter does not silently replace an unsupported requested currency | FAIL | PASS |  |
| A | Boundary amount 1000000000 USD→IRR is displayed without losing value | PASS | PASS | {"displayed": "2,019,949,000,000,000.00 IRR"} |
| A | Cross-rate via USD uses real legs and is labelled calculated (intercepted direct pair) | PASS | PASS | {"displayed": "1,087 JPY"} |
| A | Converter accepts a valid amount after invalid input | PASS | PASS | 1,250.5 USD = 187,049.79 NPR |
| A | BHD converted amount uses 3 decimal places | FAIL | PASS | {"displayed": "46.417 BHD"} |
| A | Homepage rejects amount above 1,000,000,000 | FAIL | PASS |  |
| A | URL restores country, currency and amount | PASS | PASS | ['FR', 'EC', 'EUR', 'USD', '250'] |
| B | Homepage displays live rate, converted amount, source and date for USD→AED | PASS | PASS | {"displayed": "4,533.70 AED"} |
| B | Homepage displays live rate, converted amount, source and date for GBP→INR | PASS | PASS | {"displayed": "147,386.96 INR"} |
| B | Homepage displays live rate, converted amount, source and date for SGD→CHF | PASS | PASS | {"displayed": "820.72 CHF"} |
| B | Homepage displays live rate, converted amount, source and date for CAD→OMR | PASS | PASS | {"displayed": "330.624 OMR"} |
| B | Nepal/India independence: NPR failure does not affect INR (intercepted) | PASS | PASS |  |
| B | A 40-day-old upstream observation is not presented as a current rate (intercepted) | FAIL | PASS |  |
| B | Homepage displays live rate, converted amount, source and date for EUR→JPY | PASS | PASS | {"displayed": "214,396 JPY"} |
| B | Homepage displays live rate, converted amount, source and date for AUD→BHD | PASS | PASS | {"displayed": "301.934 BHD"} |
| B | Nepal/India independence: INR failure does not affect NPR (intercepted) | PASS | PASS |  |
| B | Engine rates and dates match independent live Frankfurter and ExchangeRate-API responses | PASS | PASS | {"compared": 338, "mismatchCount": 0} |
| B | Both feeds down without cache: no invented rate (intercepted) | PASS | PASS |  |
| B | Homepage displays live rate, converted amount, source and date for AED→KWD | PASS | PASS | {"displayed": "104.477 KWD"} |
| B | Both feeds down: cached rate is labelled stale with original date (intercepted) | PASS | PASS |  |
| B | Homepage displays live rate, converted amount, source and date for USD→NPR | PASS | PASS | {"displayed": "184,656.51 NPR"} |
| B | Homepage displays live rate, converted amount, source and date for JPY→BRL | PASS | PASS | {"displayed": "43.05 BRL"} |
| B | Frankfurter outage falls back to live ExchangeRate-API (intercepted primary) | PASS | PASS | {"displayed": "149,654.44 NPR"} |
| B | Homepage displays live rate, converted amount, source and date for QAR→PKR | PASS | PASS | {"displayed": "93,866.44 PKR"} |
| C | Analytics 30-day browser response matches independent API request | PASS | PASS | {"observations": 62} |
| C | Unavailable converter history clears previous result and chart data (intercepted) | FAIL | PASS |  |
| C | Converter historical limits: live USD→IRR history is available | PASS | PASS |  |
| C | Converter 90-day history: dates, table, change, chart and source match live API | PASS | PASS | {"observations": 91, "tableRows": 91} |
| C | Converter 7-day history: dates, table, change, chart and source match live API | PASS | PASS | {"observations": 8, "tableRows": 8} |
| C | Converter sorts reversed history and does not invent missing dates (intercepted) | PASS | PASS | {"chartPoints": 21, "supplied": 21, "displayed": 21} |
| C | Analytics 7-day statistics and source match live response | PASS | PASS | {"series": 2} |
| C | Analytics 90-day browser response matches independent API request | PASS | PASS | {"observations": 182} |
| C | Analytics 30-day statistics and source match live response | PASS | PASS | {"series": 2} |
| C | Converter 30-day history: dates, table, change, chart and source match live API | PASS | PASS | {"observations": 31, "tableRows": 31} |
| C | Analytics 90-day statistics and source match live response | PASS | PASS | {"series": 2} |
| C | Analytics 7-day browser response matches independent API request | PASS | PASS | {"observations": 16} |
| C | Currency-pair page latest rate, date and 30-day data match live API | PASS | PASS |  |
| C | Analytics unavailable history shows an error and clears old chart (intercepted) | PASS | PASS | Historical data is unavailable right now. Please try again later. |
| D | 1440px: sending-side symbols or currency codes for representative currencies | Not run | PASS | {"checked": 9} |
| D | 1440px: whole currency catalogue renders converted amounts and symbols | FAIL | PASS | {"catalogue": 169, "checked": 169, "failureCount": 0} |
| D | 390px: whole currency catalogue renders converted amounts and symbols | FAIL | PASS | {"catalogue": 169, "checked": 169, "failureCount": 0} |
| D | 390px: sending-side symbols or currency codes for representative currencies | Not run | PASS | {"checked": 9} |
| E | 390px: all pages return 200, have no console errors and no horizontal overflow | PASS | PASS | {"pages": 44} |
| E | 1440px: page language, single main heading and labelled visible controls | PASS | PASS | {"pages": 44} |
| E | Internal fragment links point to existing elements | FAIL | PASS | {"fragments": 42} |
| E | Local web/ source and docs/ deployment files are byte-identical | PASS | PASS | {"files": 73, "differences": []} |
| E | Deployed HTML, JavaScript and CSS match the checked-out docs/ files | PASS | Not run |  |
| E | 1440px: all pages return 200, have no console errors and no horizontal overflow | PASS | PASS | {"pages": 44} |
| E | All internal links and referenced scripts/styles return HTTP 200 | PASS | PASS | {"uniqueUrls": 259} |
| E | Homepage light mode text contrast spot-check | PASS | PASS | {"checked": 77, "failureCount": 0} |
| E | 390px: page language, single main heading and labelled visible controls | PASS | PASS | {"pages": 44} |
| E | Keyboard navigation: skip link, logical calculator order and visible focus | PASS | PASS |  |
| E | Every local JavaScript and CSS reference has one consistent cache-busting version | FAIL | PASS | {"assets": 20} |
| E | Homepage dark mode text contrast spot-check | FAIL | PASS | {"checked": 77, "failureCount": 0} |
| E | Dark and light theme choices persist across pages and reloads | PASS | PASS |  |

## Bugs found and fixed in the proposed changes

1. Homepage amounts ignored currency-specific decimal places. JPY and KRW showed two decimals; KWD, BHD and OMR also showed two. Amounts now use each currency's ISO 4217 precision. Fractional market conversions below 1 retain extra precision so their value remains visible.
2. Very small rates and amounts were displayed as zero, for example 1 IRR = 0.00 USD. They now show significant digits (1 IRR = 0.00000049506 USD at the time of verification).
3. A successfully downloaded rate dated 40 days earlier was displayed without a stale label. The FX engine now marks observations older than 14 days, or without a valid date, as stale and shows the original date.
4. The homepage rejected amounts above 1,000,000,000 in the calculator but still displayed a market conversion for them. Both parts now reject such amounts. When no rate is available, the empty receiving preview now shows a dash instead of a loading ellipsis.
5. The standalone converter silently replaced an unsupported requested currency with another currency (USD → FOK became USD → EUR). It now keeps the requested currency and explains that it is unsupported there.
6. The standalone converter accepted partially numeric input such as 12abc as 12. It now rejects it.
7. The standalone converter left the previous historical table in place when new history was unavailable. The table is now cleared.
8. Fourteen pages had a broken skip-to-main-content link because the main element lacked the required ID. The IDs were added.
9. Several local JavaScript and CSS references had no cache-busting version, and some versions differed between pages. Every reference now has a version, consistent for each asset across all pages. web/ and docs/ remain synchronized.

## Test corrections and false failures

- The deployed-file comparison passed on the production baseline. It was skipped for the local fixed server because those fixes are not deployed.
- The first baseline run had test-script errors: inverse conversions were paired by completion order, the pair-page check opened usd-to-npr.html (which does not use the pair chart), and some browser waits conflicted with the site's Content Security Policy. These were corrected and rerun.
- The initial currency-coverage check required every receiving preview to start with a currency symbol. Market-only previews instead append the ISO currency code, which is unambiguous. The corrected check accepts either representation and checks decimal precision for every currency.
- The initial contrast check ran immediately after switching themes and included the visually hidden skip link. After the transition, the sampled dark-mode text met the contrast thresholds. The focused skip link also has sufficient contrast. The test now waits and focuses the skip link.

## Limitations

- The site does not ingest Nepal Rastra Bank or Reserve Bank of India data. Nepal Rastra Bank is only an external reference. Independence was tested for separate NPR and INR market-rate requests.
- The standalone converter, analytics and pair pages use Frankfurter for historical data. Only the homepage universal converter has the ExchangeRate-API fallback. The standalone converter supports a smaller currency list than the homepage.
- Mobile testing used a 390 px Chromium viewport, not a physical phone. Other browser engines were not tested.
- Accessibility checks covered labels, headings, keyboard focus and a contrast spot-check; this was not a full accessibility audit.
- Cross-rate behaviour was tested by withholding direct responses and using real USD legs.
- This verification covers the Priority 1 conversion foundation and does not certify remittance-provider quotes.
- The production site must be retested after these proposed changes are merged.

## Reproduction

    pip install playwright==1.63.0
    python -m playwright install chromium
    python tests/live_production_test.py --output /tmp/sendrate-live-results.json

A separate daily/manual workflow, .github/workflows/live-production.yml, runs this test without blocking normal pull-request CI.
