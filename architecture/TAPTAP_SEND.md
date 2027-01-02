# Taptap Send: feasibility report

Checked 2 January 2027. Decision: **no automated connector**. Taptap Send stays in the directory with a link to its site, and its quote is shown as unavailable.

## Why

The US and UK user agreements both say:

> You may not duplicate, publish, modify, create derivative works from, participate in the transfer or sale of, post on the internet, or in any way distribute or exploit the Taptap Send website, App, Services or any portion thereof for any public or commercial use without our express written permission. You may not: (i) use any robot, spider, scraper or other automated device to access the App or the Services

That covers both collecting a rate by machine and showing it here. Only written permission changes it.

## What was checked

| Question | Finding |
|---|---|
| Public pricing | The website has a calculator. Support articles give fees, payout methods and speed |
| Documented API | None. The app's own address is undocumented. It was not called and must not be |
| Corridors | 37 sending countries are recorded in `config/provider-research.json` |
| Third-party sources | The Wise comparison feed gave no Taptap quote on the routes surveyed. OnlineMoneyTransfer.co.uk had only old, indicative UK rates, and our connector skips them |
| Lawful dated data | World Bank survey, August 2025: routes from France, Germany, Italy and the UK. Shown as past prices |
| Paid data | FXC Intelligence covers 250+ providers. Ask whether Taptap Send is included and may be displayed |

## Pilot: USD 1,000 to Nepal

| Field | Result | Source |
|---|---|---|
| Fee | USD 1.99 under USD 500, none from USD 500. So none at USD 1,000 | Taptap Send's Nepal support article, updated 23 December 2026 |
| Payout methods | Bank transfer; IME Pay, Khalti and Prabhu Pay wallets; cash pickup at CityExpress and IME | Same |
| Speed | 95% of transfers in under 5 minutes, by its own account | Same |
| Exchange rate | **Not available to us.** Shown only in the app and calculator | |
| Amount received | **Unknown.** It cannot be worked out without the rate | |

The World Bank survey has no Taptap Send entry for the US to Nepal. The site therefore shows no rate or payout on this route.

## Ways forward

1. Written permission from Taptap Send to display its rates, ideally with a data feed.
2. A licensed data supplier whose contract allows public display.
3. Do not enter Taptap rates by hand in the admin dashboard without that permission: the ban on publishing applies to people too.

To lift the block after permission arrives, record it in `config/provider-research.json` and add a connector for owner approval.
