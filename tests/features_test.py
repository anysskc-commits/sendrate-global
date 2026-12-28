#!/usr/bin/env python3
"""Currency directory, conversion precision and history, with a mocked rate service."""
import functools, http.server, sys, threading
import web_security_test as W
from playwright.sync_api import sync_playwright

LIST = [{"iso_code": c, "name": n, "iso_numeric": "1"} for c, n in (("USD", "US Dollar"), ("EUR", "Euro"), ("NPR", "Nepalese Rupee"))]

def route(r):
    if "127.0.0.1" in r.request.url:
        return r.continue_()
    data = LIST if "currencies" in r.request.url else [{"date": str(W.TODAY), "base": "USD", "quote": "NPR", "rate": 150.0}]
    r.fulfill(json=data, headers={"Access-Control-Allow-Origin": "*"})

server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(W.Quiet, directory=str(W.SITE)))
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{server.server_port}/"
with sync_playwright() as p:
    br = p.chromium.launch()
    page = br.new_page(viewport={"width": 360, "height": 740})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/*", route)
    page.goto(base + "currencies.html", wait_until="networkidle")
    page.fill("#search", "nepal")
    W.check("directory search", page.locator("#dir li").count() == 1)
    page.click("#dir a")
    page.wait_for_load_state("networkidle")
    page.goto(base + "convert.html?from=USD&to=NPR", wait_until="networkidle")
    page.select_option("#precision", "4")
    page.wait_for_timeout(2500)
    W.check("precision applied", "15,000.0000" in page.inner_text("#result"), page.inner_text("#result"))
    W.check("history recorded", page.locator("#recent li").count() >= 1)
    W.check("menu is one row and page fits", page.evaluate("document.querySelector('header .nav').offsetHeight < 70 && document.documentElement.scrollWidth <= innerWidth"))
    page.goto(base + "usd-to-eur.html", wait_until="networkidle")
    W.check("pair page shows no rate for the wrong pair", "unavailable" in page.inner_text("#pair-rate"))
    page.unroute("**/*")
    page.route("**/*", lambda r: r.continue_() if "127.0.0.1" in r.request.url else r.fulfill(json=[{"date": str(W.TODAY), "base": "USD", "quote": "EUR", "rate": 0.9}], headers={"Access-Control-Allow-Origin": "*"}))
    page.goto(base + "usd-to-eur.html", wait_until="networkidle")
    W.check("pair page amounts", "900" in page.inner_text("#pair-rows"))
    pts = [{"date": str(W.TODAY - __import__("datetime").timedelta(days=d)), "base": "USD", "quote": c, "rate": r}
           for c, old, new in (("EUR", 1.0, 0.8), ("GBP", 1.0, 1.25)) for d, r in ((1, old), (0, new))]
    page.unroute("**/*")
    page.route("**/*", lambda r: r.continue_() if "127.0.0.1" in r.request.url else r.fulfill(json=pts if "quotes=EUR,GBP" in r.request.url else {"providers": []}, headers={"Access-Control-Allow-Origin": "*"}))
    page.goto(base + "index.html", wait_until="networkidle")
    cols = page.locator("#snapshot > div")
    W.check("snapshot ranks gainers and decliners", "EUR" in cols.nth(0).inner_text() and "+25.00%" in cols.nth(0).inner_text() and "-20.00%" in cols.nth(1).inner_text())
    W.check("homepage fits a phone", page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
    page.screenshot(path="/tmp/home.png")
    hist = [{"date": str(W.TODAY - __import__("datetime").timedelta(days=d)), "base": "USD", "quote": c, "rate": r}
            for c, old, new in (("EUR", 1.0, 1.1), ("GBP", 2.0, 1.0)) for d, r in ((5, old), (0, new))]
    page.unroute("**/*")
    page.route("**/*", lambda r: r.continue_() if "127.0.0.1" in r.request.url else r.fulfill(json=hist, headers={"Access-Control-Allow-Origin": "*"}))
    page.goto(base + "analytics.html", wait_until="networkidle")
    W.check("analytics compares two currencies", page.locator("#an-chart polyline").count() == 2 and "+10.00%" in page.inner_text("#an-rows") and "-50.00%" in page.inner_text("#an-rows"))
    W.check("analytics fits a phone", page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
    page.unroute("**/*")
    th_wise = {"providers": [{"name": "Wise", "alias": "wise", "quotes": [{"receivedAmount": 2612.42, "rate": 2.74143, "fee": 47.06, "sourceCountry": "TH", "targetCountry": "IN", "deliveryEstimation": {"duration": {"min": "PT1S", "max": "PT1S"}}, "dateCollected": str(W.TODAY) + "T06:00:00Z"}]}]}
    page.route("**/*", lambda r: r.continue_() if "127.0.0.1" in r.request.url else r.fulfill(json=th_wise if "api.wise.com" in r.request.url else [{"date": str(W.TODAY), "base": "THB", "quote": "INR", "rate": 2.7297}], headers={"Access-Control-Allow-Origin": "*"}))
    page.goto(base + "index.html?send=TH&receive=IN&amount=1000&sc=THB&tc=INR", wait_until="networkidle")
    W.check("TH->IN URL restores corridor and renders best offer", page.input_value("#fromCountry") == "TH" and page.input_value("#toCountry") == "IN" and page.input_value("#amount") == "1000" and "2,612.42" in page.inner_text("#best-offer") and "Under 1 min" in page.inner_text("#best-offer"))
    W.check("no script errors", not errors, "; ".join(errors))
    br.close()
print(f"{sum(W.results)}/{len(W.results)} checks passed")
sys.exit(0 if all(W.results) else 1)
