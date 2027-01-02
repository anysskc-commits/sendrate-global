# SendRate Global

Compares what a recipient actually gets when you send money abroad. Free, read-only and independent: it never holds, sends or exchanges money.

Live site: https://anysskc-commits.github.io/sendrate-global/ (GitHub Pages, served from `docs/` on `main`).

- [PROJECT_REPORT.md](PROJECT_REPORT.md): what is built, what is tested, what is missing
- [DEPLOYMENT.md](DEPLOYMENT.md): running the API, alerts, admin dashboard and Telegram bot
- [architecture/](architecture/): how the parts fit together, [how rates are obtained](architecture/RATE_ACQUISITION.md), [Taptap Send](architecture/TAPTAP_SEND.md)
- [SECURITY.md](SECURITY.md), [api/README.md](api/README.md), [bot/README.md](bot/README.md)

## The kinds of rate

The site never mixes these, and never shows a made-up number.

| Kind | Where it comes from | Shown as |
|---|---|---|
| Quote | Wise Comparison API v4, asked again for every comparison. Wise's own price is called live. Other providers' prices are labelled "collected by Wise" | Ranked by amount received after fees |
| Published rate | The provider's own public rate page, read about every 30 minutes by GitHub Actions | Ranked only when the fee is also published. Otherwise listed by rate, marked "before fees" |
| Past price | World Bank survey (CC BY 4.0), refreshed monthly by `benchmarks.yml` | Dated, in its own panel, never ranked |
| Market reference | Frankfurter, ExchangeRate-API, central banks | A yardstick, never a provider offer |

An unknown fee is shown as unknown, never as zero. A quote collected over 48 hours ago shows its age, is listed last and is never the best deal. A published rate disappears after 48 hours, or if it is more than 5% from the market reference.

## Layout

```
web/        The site. Plain HTML, CSS and JavaScript, no build tools. Edit here.
docs/       Exact copy of web/, served by GitHub Pages. Never edit by hand.
web/data/   Written by the refresh job: rates, directory, coverage, history, source health
scripts/    Rate collectors, source approval, monitoring, page builder
config/     Approved sources, and the research record for every provider without rates
api/        Optional backend: quote API, email alerts, worker, private admin dashboard
bot/        Telegram alert bot (not launched)
tests/      Python, Node and browser tests
```

## Working on it

```bash
cd web && python3 -m http.server 8765
```

After changing anything in `web/`, rebuild the generated pages, the footer links, the sitemap and `docs/`:

```bash
python scripts/build_pages.py
```

The builder makes a corridor page only where three or more providers publish a rate, and a provider page only where a provider publishes three or more routes.

### Every 30 minutes (`.github/workflows/gulf-rates.yml`)

1. `fetch_published_rates.py` reads every approved source and checks each rate.
2. `rate_monitor.py` rebuilds the directory, coverage and history, counts failures, looks for odd rates and updates `acquisition.json`, which records how each provider's prices are obtained.
3. `build_pages.py` updates the pages. The job commits only when something changed.
4. If a source fails six times in a row, or the job breaks, an issue called "Rate collection alert" is opened or updated.

### Adding a provider

- **With a public rate page:** check its robots file and terms, add a parser and a saved sample page, then run `python scripts/admin_approval.py scan`. The repository owner approves it by commenting `/approve <id>` on an issue. Until then its rates are not published. Also add its host to `GULF_HOSTS` in `web/home.js`.
- **Without one:** add it to `config/provider-research.json` with the reason. It appears in the directory as "No rate data".
- **Live-feed coverage:** refresh it now and then with the command below. It writes nothing if too many routes fail.

```bash
node scripts/build_provider_db.mjs
```

## Tests

```bash
python -m unittest discover tests
```

```bash
node tests/test_priority1.mjs && node tests/test_provider_registry.mjs && node --test tests/test_cost_model.mjs
```

```bash
python verify_security.py && python scripts/build_pages.py --check
```

Browser tests (`tests/*_test.py`) need `pip install playwright==1.63.0`. All of them run in `.github/workflows/security.yml`. `tests/test_universal_fx.mjs`, `tests/live_production_test.py` and `tests/live_corridors_test.py` use the real feeds.

## Security on GitHub Pages

GitHub Pages cannot send custom headers, so every page carries a strict Content-Security-Policy and referrer policy as `<meta>` tags: scripts only from the site itself, connections only to the listed rate services. `web/vercel.json` and `web/_headers` hold the full header set for a host that supports them ([CLOUDFLARE.md](CLOUDFLARE.md)). Secrets are only ever read from environment variables on the server.
