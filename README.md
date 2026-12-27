# sendrate-global
Global currency conversion and international money transfer comparison platform

The published site is in `docs/` (source: `web/`). The root `index.html` is the original placeholder.

# SendRate — remittance comparison for Nepal (NPR) & India (INR)

SendRate is a free, independent, read-only information service. Its promise: **know how much your family will actually receive before you send money.** It never holds, sends or exchanges money and does not deal in crypto.

Live site: https://anysskc-commits.github.io/sendrate-global/ (GitHub Pages, deployed from the `docs/` folder on `main`).

## Coverage

- **21 origin countries / 42 corridors:** USD (USA), GBP (UK), AUD (Australia), CAD (Canada), EUR (Europe), AED (UAE) and JPY (Japan) are shown as flag pills; KRW, QAR, SAR, MYR, KWD, OMR, BHD, SGD, NZD, HKD, CHF, SEK, NOK and DKK are under **More countries**. Each origin is compared against both NPR (Nepal) and INR (India).

## Live data pipeline (two sources)

1. **Indicative Market Rate (Reference) — Frankfurter API v2** (`https://api.frankfurter.dev/v2/rates`, no key).
   Daily central-bank-blend reference rates (updated daily at the central-bank close) and 7 / 30 / 90-day history for all 21 origins → NPR and INR.
   These are benchmarks, not provider checkout quotes.
   **Lazy per destination:** on page load only the active destination's 21 corridors are requested (21 Frankfurter requests instead of 42); the other destination is loaded the first time the user switches to it. Frankfurter v2 cannot batch several base currencies in one request, and inverting a `base=NPR` batch drifts from the direct rates (checked 26 Dec 2026), so each corridor keeps its own exact direct request.
   **Nepal and India load independently:** each destination's latest rate and history is fetched, cached (`localStorage`, per source + destination) and failed separately, so a missing or failing NPR rate never hides INR and vice versa. The Telegram bot (`bot/rates.py`) uses the same per-destination approach.
2. **Estimated bank-transfer quotes — Wise Comparison API v4** (`https://api.wise.com/v4/comparisons`): informational third-party provider estimates currently fetched from Wise's comparison endpoint. It is not treated as a guaranteed unauthenticated public production API; partner authorization and a server-side proxy are planned before scaling.
   Per-provider exchange rate, transfer fee, estimated amount received, delivery estimate and collection time (refreshed roughly hourly).
   Providers are ranked by estimated amount received after fees (highest first).

Verified on 26 Dec 2026: **30 of 42 corridors** return live non-bank provider quotes from Wise — USD, GBP, AUD, CAD, EUR, AED, JPY, MYR, SGD, NZD, HKD, CHF, SEK, NOK and DKK → both NPR and INR.
Wise returns **0 providers** for KRW, QAR, SAR, KWD, OMR and BHD (HTTP 200). Those origins are marked `wise: { NPR: false, INR: false }` in `web/config.js`,
so the site does not call Wise for them and shows:
"Live provider quotes aren't in the Wise API feed for this corridor yet — showing live indicative market rate & provider directory".

## Live provider cards

In normal send-amount mode each live quote card shows:

- **Recipient gets** — the hero figure (estimated amount received after fees).
- **Total paid** — "You pay" + the send amount (the fee is deducted from the send amount: `receivedAmount = (sendAmount − fee) × rate`).
- **Exchange rate** and **Transfer fee**.
- **Delivery method** — always **"Bank transfer"**. Wise Comparison API v4 quotes are bank-transfer estimates and carry no payout-method field, so they do not say whether the same rate applies to cash pickup, a mobile wallet or UPI. Each provider's full list of supported payout methods (from `config.js`) is shown only in the separate **"Other popular providers"** directory, which is a general provider directory, not a quote card.
- **Estimated delivery** — Wise's `deliveryEstimation.duration` (ISO-8601, e.g. `PT30M`, `PT48H`) formatted human-readably ("Within minutes", "Minutes – 1 hr", "~2 days", "1–2 days"). When Wise omits the duration (most non-Wise providers), the card shows "Varies by payment method".
- **Quote timestamp** — collection time in UTC.

Each card shows the provider's **official logo** from the Wise Comparison API (`logos.normal.svgUrl`, PNG fallback); if no logo loads, a styled two-letter monogram is shown instead, so broken-image icons never appear.

**1-unit rate mode** stays compact: exchange rate, fee note (on the 1,000-unit quote) and quote time only.

## Behaviour

- Destination cards (Nepal / India) and country-of-origin flag pills + "More countries" selector.
- Amount input accepts any positive number including decimals; quick amount presets are currency-aware (3-decimal presets for KWD / OMR / BHD, whole units for JPY / KRW).
- Best-payout summary inside the calculator shows the #1 provider, estimated amount received and the Frankfurter mid-market reference, with a "Compare all X providers" jump link.
- **Sending from** selector: when the Wise feed for the current corridor has quotes from two or more sending countries (e.g. EUR with DE, FR, ES, IT, NL…), a compact selector appears above the comparison. Default is the currency's primary country (DE for EUR) when present, otherwise the country quoted by most providers. Providers are ranked only on the selected country's quotes (country-neutral quotes without `sourceCountry` are kept); the selector is hidden for single-country corridors such as USD or AUD.
- Retail banks hidden by default, optional "Include retail banks" toggle. Instarem is excluded.
- Providers not in the Wise feed for a route are listed separately as "Live quote not in API feed — check rate directly". No rates are guessed.
- Loading uses shimmer skeletons. If a live fetch fails, cached data is shown labelled "Showing cached data from <timestamp> — live fetch failed" with "Retry live fetch"; with no cache, "Live rate temporarily unavailable" + Retry.
- Nepal mode links to Nepal Rastra Bank's official forex page. The NRB API is not called from the browser because it fails CORS in real browsers.
- **Telegram alerts are an upcoming feature:** while `telegram.ready` is `false` in `web/config.js`, the Telegram card shows an "Upcoming feature" badge and "launching next" copy (no disabled buttons). Setting `telegram.ready: true` automatically restores the bot and channel buttons.
- Footer trust note (home, About, Methodology): "Market reference rates update daily (central-bank close) · Provider quotes refresh hourly from Wise Comparison API." Contact / feedback: [GitHub Issues](https://github.com/anysskc-commits/sendrate-global/issues).
- All provider URLs and Telegram links live in `web/config.js`.

## SEO corridor pages (16)

Each corridor page is linked from the **Popular corridors** section on the homepage and on every corridor page, and all 16 are listed in `sitemap.xml`.

- **To Nepal (NPR):** [USD](https://anysskc-commits.github.io/sendrate-global/usd-to-npr.html), [AUD](https://anysskc-commits.github.io/sendrate-global/aud-to-npr.html), [GBP](https://anysskc-commits.github.io/sendrate-global/gbp-to-npr.html), [AED](https://anysskc-commits.github.io/sendrate-global/aed-to-npr.html), [CAD](https://anysskc-commits.github.io/sendrate-global/cad-to-npr.html), [EUR](https://anysskc-commits.github.io/sendrate-global/eur-to-npr.html), [QAR](https://anysskc-commits.github.io/sendrate-global/qar-to-npr.html), [SAR](https://anysskc-commits.github.io/sendrate-global/sar-to-npr.html), [MYR](https://anysskc-commits.github.io/sendrate-global/myr-to-npr.html)
- **To India (INR):** [USD](https://anysskc-commits.github.io/sendrate-global/usd-to-inr.html), [GBP](https://anysskc-commits.github.io/sendrate-global/gbp-to-inr.html), [AED](https://anysskc-commits.github.io/sendrate-global/aed-to-inr.html), [EUR](https://anysskc-commits.github.io/sendrate-global/eur-to-inr.html), [AUD](https://anysskc-commits.github.io/sendrate-global/aud-to-inr.html), [CAD](https://anysskc-commits.github.io/sendrate-global/cad-to-inr.html), [SGD](https://anysskc-commits.github.io/sendrate-global/sgd-to-inr.html)
- QAR → NPR and SAR → NPR note that Wise's comparison feed does not currently cover QAR/SAR, so those pages show the live Frankfurter reference rate, historical chart and provider directory.

## Browser security meta tags

GitHub Pages does not apply the headers in `web/vercel.json`, so every HTML page carries `<meta name="referrer" content="strict-origin-when-cross-origin">` and a `<meta http-equiv="Content-Security-Policy">` tag. All scripts are external (`config.js`, `app.js`); inline `style=` attributes are allowed via `style-src 'unsafe-inline'`; no external fonts are used.

The CSP `img-src` directive allows only `'self'`, `data:` and the two hosts that the Wise Comparison API actually serves provider logos from: `https://dq8dwmysp7hk1.cloudfront.net` and `https://wise.com` (checked across all 42 corridors, Dec 2026). `app.js` enforces the same exact-hostname allowlist (`ALLOWED_LOGO_HOSTS` / `safeLogoUrl`): a logo URL must be `https:`, carry no credentials or custom port, and match one of those hosts exactly; otherwise the provider's 2-letter monogram pill is shown instead. If Wise ever moves logos to a new host, update both the CSP `<meta>` tags and `ALLOWED_LOGO_HOSTS` (then run `python verify_security.py`).

## Hosting and HTTP security headers

GitHub Pages cannot serve custom HTTP response headers. The `<meta>` CSP covers scripts, styles, images, connections, objects, base URI and forms, but browsers ignore `frame-ancestors` inside a `<meta>` tag (and log a console error), so clickjacking protection (`frame-ancestors 'none'` / `X-Frame-Options: DENY`) and other header-only policies cannot be enforced on the current GitHub Pages deployment. GitHub Pages does send its own `Strict-Transport-Security` header for `*.github.io`.

To get real HTTP security headers at $0, deploy `web/` to the free tier of Vercel or Cloudflare Pages:

- **Vercel:** `web/vercel.json` sets `Content-Security-Policy` (the tightened policy plus `frame-ancestors 'none'`), `X-Frame-Options: DENY`, `Strict-Transport-Security: max-age=31536000; includeSubDomains`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin` and `Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=()`.
- **Cloudflare Pages:** `web/_headers` is already included and sets the same header names and values (`vercel.json` is not read there).

Until then, `web/vercel.json` and `web/_headers` are kept in the repository for a future move only; both are excluded from `docs/` and have no effect on the live GitHub Pages site.

## Layout

```
sendrate/
  web/                  Static site (no build step) — edit here
    index.html          Home: hero, destination + origin selection, calculator, comparison, history, corridors
    methodology.html    Data sources, ranking logic, 1-unit mode, caching, update frequency
    about.html privacy.html disclosure.html
    usd-to-npr.html aud-to-npr.html gbp-to-npr.html aed-to-npr.html cad-to-npr.html
    eur-to-npr.html qar-to-npr.html sar-to-npr.html myr-to-npr.html
    usd-to-inr.html gbp-to-inr.html aed-to-inr.html eur-to-inr.html aud-to-inr.html
    cad-to-inr.html sgd-to-inr.html
                        16 SEO corridor pages (9 to NPR, 7 to INR; shared app.js, pre-set via data-default-from / data-default-to)
    sitemap.xml robots.txt
    styles.css app.js config.js vercel.json _headers
  docs/                 Copy of web/ served by GitHub Pages (+ .nojekyll, without vercel.json or _headers)
  bot/                  Telegram alert bot (see bot/README.md) — not live yet
```

## Deploy

`web/` is the source of truth; `docs/` must always be an exact copy of it (GitHub Pages serves `docs/`).

```bash
rsync -a --delete --exclude vercel.json --exclude _headers web/ docs/
touch docs/.nojekyll
diff -rq web docs        # should only report: Only in docs: .nojekyll / Only in web: vercel.json / Only in web: _headers
git add web docs README.md && git commit -m "..." && git push origin main
```

## Local preview

```bash
cd web && python3 -m http.server 8765
# open http://127.0.0.1:8765/  and  http://127.0.0.1:8765/?to=INR
```

## Security

See [SECURITY.md](SECURITY.md). Offline checks: `python verify_security.py`, `SENDRATE_OFFLINE=1 python -m unittest discover -s bot` and `python tests/web_security_test.py`.
