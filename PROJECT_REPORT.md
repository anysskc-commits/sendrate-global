# Project report: platform expansion

2 January 2027. The expansion was merged to `main` and is live. A follow-up on verifying Priority 1 is described below.

## Coverage

| | Before | Now |
|---|---|---|
| Providers in the directory | Two short hand-written lists | 210 |
| Seen giving live quotes | 33 | 49 |
| Publishing their own rate, read every 30 minutes | 30 | 30 |
| Listed with no rate data, with the reason | not recorded | 131 |
| Known routes | 177 | 443 |
| Routes with three or more providers | 36 | 203 |

Most of the growth comes from surveying the live feed on 331 routes instead of 30. The providers were already reachable, but the site did not know which routes they served.

**Requested providers with rate data:** Wise, Remitly, WorldRemit, Western Union, MoneyGram (some European routes) and Xoom.

**Requested providers without:** Al Ansari, LuLu, Al Fardan, GCC, Enjaz, Tahweel Al Rajhi, STC Bank, Ooredoo Money, Al Mulla, BFC, Oman Exchange, Global Money Exchange and Ria. Their terms forbid automated use, a firewall blocks it, or they publish no rate. These are listed for information only.

**Saudi Arabia is the biggest gap:** no provider has usable rate data there. Two ways to close it: an agreement with a provider, or rates entered by hand in the admin dashboard.

## Status

| Area | Status |
|---|---|
| Side by side comparison, provider search, working back from the amount received, saved comparisons | Built |
| Searchable provider directory, coverage page with source status | Built |
| 47 generated corridor and provider pages, breadcrumbs for search engines, sitemap | Built |
| Provider rate history and charts | Built. Records start on 30 December 2026 |
| Source health, odd-rate checks, alerts as GitHub issues | Built. Live |
| Converter: several currencies at once. Country search | Built |
| Browser alerts, up or down, while the page is open | Built |
| Email alerts, worker, admin dashboard with roles, hand-checked rates, API description | Built and tested locally. Needs a server |
| Telegram bot | Built earlier, not launched |
| Plan limits | Built. No payments |
| Visitor analytics | Only route counts on the API. The static site measures nothing |

## Tested

- Automated: 110+ Python tests, the Node tests, and eight browser suites at phone and desktop width. The backend tests use real HTTP and a local mail server.
- Live feeds, 2 January 2027: 72 of 72 conversion checks. In a real browser, USA to India showed 8 live quotes, France to Morocco 6, and UAE to India 1 live and 8 published. Saudi Arabia to India showed none, correctly.

**Not tested:** the Docker images (this environment cannot run Docker; CI builds and starts them), the changed workflows on GitHub, a real mail provider, physical phones, other browser engines, and a full accessibility audit.

## Priority 1 verification

`tests/live_corridors_test.py` opens real routes on the live site and compares every displayed quote with the exact feed answer that page received. It runs daily in `live-production.yml`.

On 2 January 2027 it covered 24 routes and the published Gulf rates. Payout, fee, rate, order and best deal matched the feed on every route that had quotes (132 quotes on 21 routes). Qatar, Saudi Arabia and Kuwait had no live quotes, and the page said so.

USD 1,000 to Nepal, from the feed at 10:01 UTC: Remitly 148,570.00 NPR, Western Union 148,257.18, Wise 147,334.00, Xoom 144,932.26. Wise had the best exchange rate but came third after its fee.

"Best" means best among the quotes the feed returned, not among every provider in the country.

| Sign-off point | State |
|---|---|
| Works across countries and currencies | Yes: 237 countries with test data, 24 routes with real quotes |
| Best deal ranked by actual payout | Yes |
| Fees, delivery and payout methods disclosed | Partly. Fees on every live quote. The feed gives a delivery time only for Wise, and no payout method for any of the 132 quotes, so both show "Not disclosed" |
| Old quotes cannot pass for live | Yes. Fixed here: a quote over 48 hours old shows its age, comes last and cannot be the best deal |
| Mobile and desktop in real browsers | Chromium only. Not tested on a physical phone, Safari or Firefox |
| Sharing and back/forward | Yes |
| Refresh | Live quotes yes. Published rates depend on when GitHub starts the job, which can be late |
| Deployed site matches the source | Yes, checked by `live_production_test.py` |

Mobile speed on the live site, simulated slow 4G and a slowed processor: first paint about 1.2 seconds, first real quote about 2.8 seconds, 298 KB. Pages that jumped while loading are fixed.

The Remitly calculator now refuses requests from the backend, so it cannot be relied on for payout methods. Real payout data needs an agreement with Remitly, Western Union or another provider.

## Needs the owner

1. A server, a domain and a mail account, for email alerts and the admin dashboard ([DEPLOYMENT.md](DEPLOYMENT.md)).
2. A Telegram bot token.
3. Written permission from Wise for this use of its comparison feed. Most live quotes depend on it.
4. Partner agreements: for the Gulf, and for payout methods.
5. A payment provider and terms, if Premium is to be sold.
