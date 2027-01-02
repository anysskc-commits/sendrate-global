# Data sources
| Source | Used for | Limits |
|---|---|---|
| Wise Comparison API v4 | Live quotes for dozens of providers and banks | No guaranteed public access: permission for this use is still to be confirmed. Few or no quotes from the Gulf |
| 30 provider rate pages | Published rates, read every 30 minutes | Most publish no fee. Each is approved in `config/approved-sources.json` |
| Frankfurter v2, ExchangeRate-API | Market reference and history | Daily. Not transfer offers |
| Bank of Canada, ECB, Nepal Rastra Bank | Official reference rates | Working days only |
| Remitly calculator | Backend only | Often answers "too many requests". Cached for 10 minutes |

Reviewed and not used: `config/provider-research.json` records each provider, the reason and the date. Common reasons are terms that forbid it, a firewall, or rates only inside an app. None of these is worked around. The World Bank's Remittance Prices site also blocks automated access.

## How data flows
```
provider pages -> fetch_published_rates.py -> published-rates.json -> rate_monitor.py -> directory, coverage, history, health
live survey    -> build_provider_db.mjs    -> providers-db.js     ----^                       |
                                                                     site (docs/) <-----------+-----> api/worker -> alerts
visitor's browser -> Wise, Frankfurter (live, per comparison)
```

## Cost rules (`web/cost-model.js`)
Payout = (amount - fee) x rate - recipient fee, with surcharges and first-transfer offers when known. If any part is unknown the result is marked incomplete and ranked after complete ones.
