# SendRate: status against the directive

**Audit:** static site (`web/` source, `docs/` published) calling Frankfurter and Wise from the browser; Python/SQLite Telegram bot, not deployed.
`sendrate-global` started with a README and a placeholder page.

| Area | Status |
|---|---|
| Converter, search, swap, favourites, history, shareable links | Built |
| Charts, historical table, markets, dashboard | Built |
| Provider comparison and directory | Built; limited by data access |
| Dark and light themes | Built |
| Currency directory, country list, 12 new pair pages | Built |
| Security hardening, CI, secret scan, monitoring | Built; CI not yet run on this repository |
| SEO: titles, descriptions, canonical, Open Graph, sitemap | Partial: no structured data |
| Full design-system refinement, performance and accessibility review | Not done |
| Provider abstraction / server side | Not done |
| Accounts, new alerts, premium, payments | Design only |
| Pull request, deployment, live verification | Not done: needs repository access or owner action |
| Additional languages, partnerships, custom domain | Not started |

**Testing:** browser, theme, feature and static tests with simulated rates. Not tested: live services, real devices, bot with real libraries, Docker build.
**Next phase:** publish, verify live, then fix what real use shows.
See `architecture/` and `SECURITY.md`.
