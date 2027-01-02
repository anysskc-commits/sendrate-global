# Project report: platform expansion

2 January 2027. Branch `claude/jolly-maxwell-tkr4fj`, not merged, so the live site is unchanged.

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
| Source health, odd-rate checks, alerts as GitHub issues | Built. Runs on GitHub only after merging |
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

## Needs the owner

1. Merge the branch. Schedules and the live site change only then.
2. A server, a domain and a mail account, for email alerts and the admin dashboard ([DEPLOYMENT.md](DEPLOYMENT.md)).
3. A Telegram bot token.
4. Written permission from Wise for this use of its comparison feed. Most live quotes depend on it.
5. Partner agreements, for the Gulf first.
6. A payment provider and terms, if Premium is to be sold.
