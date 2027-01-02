# How rates are obtained

One pipeline, several independent connectors. A provider that answers no email can still be covered if it publishes its price and its terms allow reuse.

```
every 30 min  approved connectors -> checks -> published-rates.json -> monitor -> directory, coverage, health, acquisition.json
monthly       World Bank survey -> benchmark-XX.json (past prices)
per visit     Wise comparison feed -> ranking in the browser
backend       admin entry, visitor submission -> review -> manual rates
```

## Categories

`scripts/quote_model.py` holds the shared quote shape, the checks and the ranking.

| Category | Meaning | Best deal? |
|---|---|---|
| Verified provider quote | An actual quote for the amount, from an authorised source | Yes |
| Observed provider rate | Shown publicly, collected by a permitted method or checked by hand | No, listed separately |
| Estimated rate | Worked out from disclosed assumptions. None exist today | No |
| Market reference | A benchmark nobody offers | No |

**A judgement call.** Wise collects other providers' prices about hourly and adjusts them to the current market, which its documentation calls a realistic estimate. They still count as verified quotes here, because the amount, fee and payout come from the feed. They are labelled "collected by Wise" and never "live". Reading the definition strictly would leave only Wise's own price able to win.

## Checks

A rate is refused when a required field is missing, a number is invalid, the currencies are the same, the fee exceeds the amount, the payout does not fit the rate and fee, the payout method is unknown, it is over 48 hours old or expired, it is more than 5% from the market, or it moves more than 3% against the market between two refreshes. A move that large is held back once, with the old rate marked stale, and accepted if it is seen again.

The website's existing ranking engine was kept. The collector, the admin forms and `/api/v1/compare` use the shared model.

## Failures

- Each connector runs on its own. One failing does not affect the others.
- One retry, after 3 seconds, for network errors and server faults. Never for a refusal or "too many requests". At most 10 retries per run.
- Runs share one concurrency group, so two never overlap. The job stops after 12 minutes.
- A failed source keeps its last rate marked stale, for up to 48 hours. Six failures in a row open an issue.
- GitHub can start scheduled jobs late. The site shows the real collection time.

## Provider matrix

[acquisition-matrix.csv](acquisition-matrix.csv) lists all 210 providers. The same data is in `web/data/acquisition.json`, rebuilt on every refresh.

| Class | Meaning | Providers |
|---|---|---|
| A | Live quote source in use | 49 (1 is Wise itself, 48 are collected by Wise) |
| B | Public rate API in use | 5 |
| C | Public price page in use | 25 |
| D | Needs permission or paid data | 40 |
| E | Site blocks automated reading. Check by hand | 39 |
| F | No public price found, or not reviewed | 52 |

## Sources examined

| Source | Cost | Reuse | Decision |
|---|---|---|---|
| Wise comparison API | Free | Its documentation says every request needs authentication. The site calls it without a key | In use. **Permission is needed: this is the largest risk to the site** |
| 30 providers' own rate pages | Free | Checked one by one in [PUBLISHED_SOURCES.md](../scripts/PUBLISHED_SOURCES.md) | In use |
| World Bank Remittance Prices Worldwide | Free | CC BY 4.0, with credit. It keeps a list of restricted data that could not be fully checked | In use, as past prices |
| OnlineMoneyTransfer.co.uk | Free | Commercial use allowed with a visible link, time and status | Connector built, **waiting for approval**. It had no current rate on 50 routes checked; its last capture was 28 October 2026 |
| Profeco (Mexico) | Free | Personal, non-commercial use only | Not used. Needs written permission |
| FXC Intelligence | Paid, price on request | By contract. 250+ providers, 17,000+ routes | Strongest paid option |
| MoneyTransfers.com API | Closed beta | By agreement | Ask for access |
| Send Money Pacific | Free to view | No licence found | Not used |
| Finansportalen (Norway) | | Needs an agreement | Not used |
| Remitly calculator | | Refuses requests | Not used for collection |
| Taptap Send | | Forbidden | [Feasibility report](TAPTAP_SEND.md) |

## Running it

| Task | How |
|---|---|
| Switch a connector on or off | Comment `/approve <id>` or `/reject <id>` on an issue, or use Sources in the admin dashboard |
| Refresh now | Collection in the admin dashboard, at most every 10 minutes, or Run workflow on GitHub |
| Correct a provider | Comment `/provider <id> website=https://... send=GB,US reason=terms_restrict`, or use Providers |
| Enter a quote by hand | Rates in the admin dashboard. An administrator approves it. Shown for at most 48 hours |
| Visitor submissions | `POST /api/v1/submissions`. Stored as unverified, deleted after 14 days unless approved, never the best deal |

The dashboard, the submission form and hand-entered rates need the backend to be hosted. Until then the form stays hidden.

## Prepared for paid plans

`api/plans.py` lists which features belong to the free, premium and business tiers, what data each needs, and whether it exists. Nothing is sold, no affiliate link is active and no partnership is claimed.
