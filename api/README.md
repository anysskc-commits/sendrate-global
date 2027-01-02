# SendRate Global — Multi-Source Quote Engine & Server-Side API

Zero-dependency Python 3.12 server-side quote comparison engine with independent provider & bank adapters, source-specific TTL caching, per-source rate limiting, exponential-backoff retries, and strict data-type labeling.

## Architecture

- `api/models.py` — Normalized quote schema (`NormalizedQuote`, `SourceStatus`, `UnavailableEntry`) and consistent payout recalculation (`recalculate_payout`).
- `api/cache.py` — Thread-safe `TTLCache` (with stale-on-error fallback), `SourceRateLimiter`, and `fetch_url_with_retry`.
- `api/adapters/wise.py` — `WiseComparisonAdapter`: queries Wise Comparison API v4 for country-verified transfer service quotes and customer bank wire quotes (e.g. Wells Fargo, Chase).
- `api/adapters/remitly.py` — `RemitlyDirectAdapter`: queries Remitly's public Calculator API v3 directly (server-side only, 20s rate-limit cooldown + 10-min cache to respect Remitly's 429 limits).
- `api/adapters/central_banks.py` — Official bank-published rate adapters (never mixed with customer transfer quotes):
  - `BankOfCanadaAdapter` — Bank of Canada Valet API daily published FX rates.
  - `EcbReferenceAdapter` — European Central Bank daily XML reference rates.
  - `NrbOfficialAdapter` — Nepal Rastra Bank official forex API (NPR corridors; handles maintenance gracefully).
- `api/adapters/frankfurter.py` — `FrankfurterReferenceAdapter`: indicative central-bank blend reference rate.
- `api/adapters/registry.py` — Honest corridor-eligible directory for providers and commercial banks without open public quote APIs (TapTap Send, Xe, Ria, MoneyGram, Bank of America, Barclays, HSBC UK, SBI, HDFC, Nabil, Global IME, Bangkok Bank, KBank).
- `api/engine.py` — `QuoteEngine`: parallel adapter execution, cross-source deduplication, payout sorting, and graceful failure recovery.
- `api/server.py` — Standard-library HTTP server. Every endpoint is described in `api/openapi.json`, also served at `/api/v1/openapi.json`.
- `api/public_alerts.py`, `api/mailer.py` — Email alert sign-up, signed links and sending.
- `api/worker.py` — The 30-minute job: refresh data files, check alerts, delete expired records.
- `api/admin.py` — Private admin dashboard, on its own port.
- `api/rate_entry.py` — Checks rates typed in by administrators or sent by visitors. Nothing is public before an administrator approves it.
- `api/standard.py` — `/api/v1/compare`: every kind of price for a route in the shape defined by `scripts/quote_model.py`, ranked by category.
- `api/store.py`, `api/plans.py`, `api/settings.py`, `api/feeds.py` — SQLite storage, plan limits, environment variables, and the site's data files.

Deployment, roles and backups: [DEPLOYMENT.md](../DEPLOYMENT.md).

## Running Locally

```bash
python3 -m api.server
# Default: http://127.0.0.1:8787
curl "http://127.0.0.1:8787/api/v1/quotes?send=US&receive=IN&amount=1000&sc=USD&tc=INR"
```

## Connecting the Static GitHub Pages Frontend

Set `window.SENDRATE_CONFIG.quoteApi` in `docs/config.js` (and `web/config.js`) to your deployed HTTPS backend origin (e.g., a free Render, Fly.io, or Cloud Run instance) and add that origin to the page CSP `connect-src`. When `quoteApi` is empty, the static GitHub Pages frontend automatically runs its built-in CORS-safe browser adapters (Wise Comparison API v4, Bank of Canada Valet API, and Frankfurter API v2).

## Secrets & Security

- No API keys, tokens, or credentials are stored in the repository or frontend JavaScript.
- Optional partner keys (such as `WISE_API_TOKEN`) are read exclusively from server environment variables.
