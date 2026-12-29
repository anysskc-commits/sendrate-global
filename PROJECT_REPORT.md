# SendRate: status against the directive

**Audit:** static site (`web/` source, `docs/` published) calling Frankfurter, ExchangeRate-API Open and Wise from the browser; Python/SQLite Telegram bot, not deployed.
`sendrate-global` started with a README and a placeholder page.

| Area | Status |
|---|---|
| Converter, search, swap, favourites, history, shareable links | Built |
| Charts, historical table, markets, dashboard | Built |
| Provider comparison and directory | Built; limited by data access |
| Dark and light themes | Built |
| Currency directory, country list, 12 new pair pages | Built |
| Security hardening, CI, secret scan, monitoring | Built; all 5 CI jobs passed for production baseline 57fe683 |
| SEO: titles, descriptions, canonical, Open Graph, sitemap | Partial: no structured data |
| Full design-system refinement, performance and accessibility review | Not done |
| Provider abstraction / server side | Not done |
| Accounts, new alerts, premium, payments | Design only |
| Pull request, deployment, live verification | Deployed to [SendRate on GitHub Pages](https://anysskc-commits.github.io/sendrate-global/); live verification performed on 2026-12-29 |
| Additional languages, partnerships, custom domain | Not started |

**Testing:** The existing browser, theme, feature and static regression tests use simulated rates. In addition, `tests/live_production_test.py` runs Chromium against the deployed site with live rate feeds; only labelled failure and edge-case checks intercept requests. A separate daily/manual workflow runs this live test without blocking normal pull-request CI.

**Live verification, 2026-12-29:** Production baseline `57fe683` was checked in a real browser. All 338 conversions across 169 currencies, in both directions, succeeded and matched independent Frankfurter or ExchangeRate-API responses (322 Frankfurter, 16 ExchangeRate-API). The 7-, 30- and 90-day histories, fallback and cached-rate checks worked as recorded in [the verification evidence](verification/priority1-verification-report.md). All 44 pages returned 200 at desktop and mobile widths with no console errors. Some checks failed because of display, stale-data labelling, converter validation and navigation bugs; overall, 54 of 70 production checks passed.

The proposed fixes on `verify/priority1-live-foundation` were tested on a local server using live feeds: 71 of 71 checks passed. Existing local regression suites, including the browser tests, also passed. These fixes are not yet merged or deployed and must be reverified on production after deployment.

**Not tested:** physical phones and other browser engines (mobile checks used a 390 px Chromium viewport), a full accessibility audit, and the Telegram bot with real users. Nepal Rastra Bank is an external reference link; the site does not ingest its data.

**Next phase:** review and merge the Priority 1 fixes only after owner approval, then rerun the live production test.

See `architecture/` and `SECURITY.md`.
