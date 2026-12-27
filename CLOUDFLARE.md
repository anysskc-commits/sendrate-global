# Moving to Cloudflare Pages (keep GitHub Pages running until verified)

1. Cloudflare dashboard → Workers & Pages → create a Pages project from this repository.
2. Framework preset: none. Build command: empty. Build output directory: `web` (it holds `_headers`).
3. Open the preview address. Check Nepal and India, the calculator and the chart.
4. In the browser's developer tools (Network → the page), confirm the response headers match `web/_headers`.
5. Then update canonical links, `sitemap.xml`, `robots.txt` and `SITE` in `monitor.py` to the new address.

Keep the script-based frame guard in `app.js` while any copy is still served by GitHub Pages.
