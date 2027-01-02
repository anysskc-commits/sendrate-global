"""Browser tests for the directory, coverage, corridor, provider, converter, alert and side-by-side features.

Runs on copies of the real data files with rate times moved to now. Outside services are stubbed.
"""
import functools
import http.server
import json
import re
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

WEB = Path(__file__).resolve().parent.parent / "web"
NOW = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
PUB = json.loads((WEB / "data/published-rates.json").read_text(encoding="utf-8"))
for row in PUB["providers"]:
    row.update(fetchedAt=NOW, publishedAt=None, rankable=True, status="ok")
    if row.get("fee"):
        row["fee"]["fetchedAt"] = NOW
PUB["generatedAt"] = NOW
results = []


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" {detail}"))


def main():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(WEB)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base, sent = f"http://127.0.0.1:{srv.server_port}/", []

    def outside(route):
        url = route.request.url
        cors = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*"}
        if url.startswith(base):
            return route.continue_()
        if url.startswith("https://backend.example/"):
            if route.request.method == "POST":
                sent.append(route.request.post_data_json)
                return route.fulfill(json={"message": "Check your email for a link to switch on the alert."}, status=202, headers=cors)
            if "manual-rates" in url:
                return route.fulfill(headers=cors, json={"rates": [{"sourceId": "manual-1", "id": "manual-1", "provider": "Hand Checked Exchange", "country": "AE", "currency": "AED", "toCurrency": "PKR", "toCountry": "PK",
                                                                  "rate": 76, "rateType": "Checked by hand", "sourceUrl": "https://rates.example/", "fetchedAt": NOW, "publishedAt": None, "referenceRate": None, "status": "ok", "rankable": True, "fee": None}]})
            return route.fulfill(json={"emailAlerts": True}, headers=cors)
        if "/v2/currencies" in url:
            return route.fulfill(headers=cors, json=[{"iso_code": c, "iso_numeric": "1", "name": c + " name"} for c in ("USD", "EUR", "GBP", "INR", "PHP", "JPY")])
        if "/v2/rates" in url:
            b, q = re.search(r"base=(\w+)", url)[1], re.search(r"quotes=([\w,%]+)", url)
            return route.fulfill(headers=cors, json=[{"base": b, "quote": x, "rate": 2.0, "date": NOW[:10]} for x in (q[1].replace("%2C", ",").split(",") if q else [])])
        return route.abort()

    with sync_playwright() as p:
        browser = p.chromium.launch()

        def visit(path, width=1200, config=None, bypass_csp=False):
            ctx = browser.new_context(viewport={"width": width, "height": 800}, bypass_csp=bypass_csp, service_workers="block")
            page, errors = ctx.new_page(), []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route("**/*", outside)
            page.route("**/data/published-rates.json*", lambda r: r.fulfill(json=PUB))
            if config:
                src = (WEB / "config.js").read_text(encoding="utf-8").replace('quoteApi: ""', f'quoteApi: "{config}"')
                page.route("**/config.js*", lambda r: r.fulfill(body=src, content_type="text/javascript"))
            page.goto(base + path)
            page.wait_for_timeout(700)
            return ctx, page, errors

        def fits(page):
            return page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0

        # Directory
        ctx, page, errors = visit("providers.html", 360)
        total = len(json.loads((WEB / "data/providers.json").read_text(encoding="utf-8"))["providers"])
        check("directory counts every provider", page.inner_text("#dir-count").startswith(f"{total} providers"), page.inner_text("#dir-count"))
        page.fill("#dir-search", "enjaz")
        check("directory search finds a provider and its status", page.locator("#provider-list article").count() == 1 and "No rate data" in page.inner_text("#provider-list"))
        page.fill("#dir-search", "")
        page.select_option("#dir-from", "SA")
        page.select_option("#dir-status", "published_rates")
        check("no Saudi provider is claimed to have published rates", page.inner_text("#dir-count").startswith("0 providers"), page.inner_text("#dir-count"))
        check("directory fits a phone with no errors", fits(page) and not errors, errors)
        ctx.close()
        ctx, page, errors = visit("providers.html?from=KW")
        check("directory opens filtered by country", page.input_value("#dir-from") == "KW")
        ctx.close()

        # Coverage
        ctx, page, errors = visit("coverage.html", 360)
        page.select_option("#cov-from", "AE")
        page.select_option("#cov-min", "3")
        check("coverage filters routes", 0 < page.locator("#cov-rows tr").count() < 20)
        check("coverage names missing providers", "without usable rate data" in page.inner_text("#cov-missing"))
        check("coverage lists source status", page.locator("#health-rows tr").count() >= 25)
        check("coverage fits a phone with no errors", fits(page) and not errors, errors)
        ctx.close()

        # Corridor page
        ctx, page, errors = visit("aed-to-pkr.html", 360)
        first = page.locator("#rates-view tbody tr").first.inner_text()
        check("corridor page ranks a known fee above unknown fees", "before fees" not in first and "before fees" in page.inner_text("#rates-view"), first)
        before = page.inner_text("#rates-view")
        page.fill("#rv-amount", "2,000")
        check("corridor page follows the amount", page.inner_text("#rates-view") != before)
        page.fill("#rv-amount", "0")
        check("corridor page rejects zero", "above zero" in page.inner_text("#rates-view"))
        check("history chart has lines, legend and table", page.locator("#rv-chart polyline").count() > 1 and page.locator(".lc-legend li").count() > 2 and page.locator("#rv-chart table").count() == 1)
        check("corridor page fits a phone with no errors", fits(page) and not errors, errors)
        ctx.close()

        # Every generated page
        bad = []
        ctx, page, errors = visit("coverage.html", 360)
        for f in sorted(WEB.glob("*.html")):
            if "generated by scripts/build_pages.py" in f.read_text(encoding="utf-8"):
                page.goto(base + f.name)
                page.locator("#rates-view tbody tr").first.wait_for(timeout=5000)
                if not fits(page) or page.locator("h1").count() != 1:
                    bad.append(f.name)
        check("every generated page shows current rates and fits a phone", not bad and not errors, str(bad) + str(errors))
        ctx.close()

        # Nothing is shown when the approval list cannot be read
        ctx, page, errors = visit("about.html")
        page.route("**/data/approved-sources.json*", lambda r: r.abort())
        page.goto(base + "aed-to-pkr.html")
        page.wait_for_timeout(500)
        check("no rate without the approval list", page.locator("#rates-view tbody tr").count() == 0 and "could not be loaded" in page.inner_text("#rates-view"))
        ctx.close()

        # Home: side by side, search, target, save
        ctx, page, errors = visit("index.html?send=AE&receive=PK&from=AED&to=PKR", 360)
        page.locator("#gulf-board .btn-tray").first.wait_for(timeout=15000)
        for i in range(3):
            page.locator("#gulf-board .btn-tray").nth(i).click()
        check("side by side compares three providers", page.locator(".tray-table thead th").count() == 4 and "before fees" in page.inner_text("#compare-tray"))
        page.locator(".tray-remove").first.click()
        check("side by side removes one", page.locator(".tray-table thead th").count() == 3)
        page.click(".target-box summary")
        page.fill("#target-amount", "100000")
        page.click("#target-go")
        page.wait_for_timeout(400)
        check("works back from the amount received", 1000 < float(page.input_value("#amount").replace(",", "")) < 2000, page.input_value("#amount"))
        page.click("#save-comparison")
        page.goto(base + "dashboard.html")
        page.wait_for_timeout(500)
        check("a saved comparison shows on the dashboard", "PKR" in page.inner_text("main"))
        check("home and dashboard fit a phone with no errors", fits(page) and not errors, errors)
        ctx.close()
        ctx, page, errors = visit("index.html?send=AE&receive=PK&from=AED&to=PKR", config="https://backend.example", bypass_csp=True)
        page.locator("#gulf-board .btn-tray").first.wait_for(timeout=15000)
        check("an approved manual rate is shown and labelled", "Hand Checked Exchange" in page.inner_text("#gulf-board") and "Checked by hand" in page.inner_text("#gulf-board"))
        ctx.close()

        # Converter
        ctx, page, errors = visit("convert.html?from=USD&to=EUR", 360)
        rows = page.locator("#multi-rows tr").count()
        page.fill("#multi-add", "JPY")
        page.press("#multi-add", "Tab")
        page.wait_for_timeout(300)
        check("converter compares several currencies", rows == 4 and page.locator("#multi-rows tr").count() == 5 and "200" in page.inner_text("#multi-rows"), page.inner_text("#multi-rows"))
        check("converter fits a phone with no errors", fits(page) and not errors, errors)
        ctx.close()

        # Countries
        ctx, page, errors = visit("countries.html", 360)
        page.fill("#country-search", "nep")
        check("country search", page.inner_text("#country-count") == "1 country" and fits(page) and not errors)
        ctx.close()

        # Past prices, label guide, directory reasons, visitor submissions
        for width in (360, 1200):
            ctx, page, errors = visit("index.html?send=AE&receive=IN&from=AED&to=INR", width)
            page.locator("#past-prices summary").first.wait_for(timeout=10000)
            page.locator("#past-prices summary").first.click()
            text = page.inner_text("#past-prices")
            check(f"{width}px: past prices are dated and credit the World Bank", "World Bank" in text and "2025" in text and page.locator("#past-prices tbody tr").count() > 0, text[:200])
            page.locator(".rate-types summary").click()
            check(f"{width}px: the rate labels are explained", "Never ranked" in page.inner_text(".rate-types"), page.inner_text(".rate-types"))
            check(f"{width}px: no overflow with both panels open", fits(page) and not errors, errors)
            ctx.close()
            ctx, page, errors = visit("providers.html", width)
            page.fill("#dir-search", "taptap")
            check(f"{width}px: Taptap Send is listed with the reason it has no rate", "terms" in page.inner_text("#provider-list").lower() and "No rate data" in page.inner_text("#provider-list"), page.inner_text("#provider-list"))
            check(f"{width}px: no submission form without a backend", not page.is_visible("#suggest-rate") and fits(page) and not errors, errors)
            ctx.close()
        ctx, page, errors = visit("providers.html", 360, config="https://backend.example", bypass_csp=True)
        for k, v in (("provider", "Mock Pay"), ("from", "US"), ("cur", "USD"), ("to", "NP"), ("tocur", "NPR"), ("amount", "1000"), ("rate", "150"), ("url", "https://mock.example/")):
            page.fill(f"#sg-{k}", v)
        page.click("#suggest-rate button")
        page.wait_for_timeout(300)
        check("a visitor can send a rate for checking", sent and sent[-1].get("provider") == "Mock Pay" and "fee" not in sent[-1] and page.inner_text("#suggest-msg") and fits(page) and not errors, sent)
        sent.clear()
        ctx.close()

        # Alerts
        ctx, page, errors = visit("alerts.html", 360)
        check("email alerts are marked unavailable without a backend", page.is_visible("#email-off") and not page.is_visible("#email-form"))
        for k, v in (("#a", "USD"), ("#b", "EUR"), ("#target", "1.5")):
            page.fill(k, v)
        page.select_option("#dir", "below")
        page.click("#add")
        page.wait_for_timeout(300)
        check("browser alert below a target", "1.5 or lower" in page.inner_text("#alerts") and "Not reached" in page.inner_text("#alerts"), page.inner_text("#alerts"))
        check("alerts fit a phone with no errors", fits(page) and not errors, errors)
        ctx.close()
        ctx, page, errors = visit("alerts.html", config="https://backend.example", bypass_csp=True)
        page.fill("#em-address", "reader@example.org")
        page.select_option("#em-kind", "provider")
        page.select_option("#em-country", "AE")
        for k, v in (("#em-base", "AED"), ("#em-quote", "INR"), ("#em-target", "25.5")):
            page.fill(k, v)
        page.click("#email-form button")
        page.wait_for_timeout(300)
        check("email sign-up is sent to the backend", "Check your email" in page.inner_text("#email-msg") and sent and sent[0]["target"] == 25.5 and sent[0]["sendCountry"] == "AE", sent)
        ctx.close()
        for name in ("aed-to-pkr.html", "provider-sharaf-exchange.html", "coverage.html", "providers.html"):
            ctx = browser.new_context(viewport={"width": 390, "height": 800})
            ctx.add_init_script("window.__shift=0;new PerformanceObserver(l=>{for(const e of l.getEntries())__shift+=e.value}).observe({type:'layout-shift',buffered:true})")
            page = ctx.new_page()
            # Hold the data back so the page is painted empty first, as on a slow phone.
            page.route("**/data/*.json*", lambda r: (page.wait_for_timeout(400), r.continue_()))
            page.goto(base + name)
            page.wait_for_timeout(1500)
            shift = page.evaluate("__shift")
            check(f"{name} does not jump while loading", shift <= 0.1, shift)
            ctx.close()
        browser.close()
    print(f"{sum(results)}/{len(results)} checks passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
