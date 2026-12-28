#!/usr/bin/env python3
"""Currency directory, conversion precision, analytics, and unified 5-corridor provider+bank comparison."""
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
    W.check("default homepage corridor is Thailand -> India 1000 THB", page.input_value("#fromCountry") == "TH" and page.input_value("#toCountry") == "IN" and page.input_value("#fromCur") == "THB" and page.input_value("#toCur") == "INR" and page.input_value("#amount") == "1000")
    W.check("homepage fits a phone", page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
    page.screenshot(path="/tmp/home.png")
    hist = [{"date": str(W.TODAY - __import__("datetime").timedelta(days=d)), "base": "USD", "quote": c, "rate": r}
            for c, old, new in (("EUR", 1.0, 1.1), ("GBP", 2.0, 1.0)) for d, r in ((5, old), (0, new))]
    page.unroute("**/*")
    page.route("**/*", lambda r: r.continue_() if "127.0.0.1" in r.request.url else r.fulfill(json=hist, headers={"Access-Control-Allow-Origin": "*"}))
    page.goto(base + "analytics.html", wait_until="networkidle")
    W.check("analytics compares two currencies", page.locator("#an-chart polyline").count() == 2 and "+10.00%" in page.inner_text("#an-rows") and "-50.00%" in page.inner_text("#an-rows"))
    W.check("analytics fits a phone", page.evaluate("document.documentElement.scrollWidth <= innerWidth"))

    # 1. Thailand -> India, 1,000 THB (clear SR cache from earlier snapshot test)
    page.evaluate("localStorage.clear()")
    page.unroute("**/*")
    th_wise = {"providers": [{"name": "Wise", "alias": "wise", "type": "moneyTransferProvider", "quotes": [{"receivedAmount": 2610.55, "rate": 2.7395, "fee": 47.07, "sourceCountry": "TH", "targetCountry": "IN", "deliveryEstimation": {"duration": {"min": "PT1S", "max": "PT1S"}}, "dateCollected": str(W.TODAY) + "T06:00:00Z"}]}]}
    page.route("**/*", lambda r: r.continue_() if "127.0.0.1" in r.request.url else r.fulfill(json=th_wise if "api.wise.com" in r.request.url else [{"date": str(W.TODAY), "base": "THB", "quote": "INR", "rate": 2.7297}], headers={"Access-Control-Allow-Origin": "*"}))
    page.goto(base + "index.html?send=TH&receive=IN&amount=1000&sc=THB&tc=INR", wait_until="networkidle")
    W.check("TH->IN restores corridor, renders best offer and excludes TapTap Send", page.input_value("#fromCountry") == "TH" and page.input_value("#toCountry") == "IN" and "2,610.55" in page.inner_text("#best-offer") and "Under 1 min" in page.inner_text("#best-offer") and "Taptap" not in page.inner_text("#directory-providers"))

    # 2. USA -> India, 1,000 USD (unified transfer services + banks, filters, sorting, expandable row)
    page.unroute("**/*")
    us_in_wise = {"providers": [
        {"name": "Remitly", "alias": "remitly", "type": "moneyTransferProvider", "quotes": [{"receivedAmount": 93072.02, "rate": 93.072, "fee": 0, "sourceCountry": "US", "targetCountry": "IN", "dateCollected": str(W.TODAY) + "T05:45:00Z"}]},
        {"name": "Wise", "alias": "wise", "type": "moneyTransferProvider", "quotes": [{"receivedAmount": 92756.54, "rate": 93.3963, "fee": 6.85, "sourceCountry": "US", "targetCountry": "IN", "deliveryEstimation": {"duration": {"min": "PT1S", "max": "PT1S"}}, "dateCollected": str(W.TODAY) + "T06:30:00Z"}]},
        {"name": "Chase (US)", "alias": "chase", "type": "bank", "quotes": [{"receivedAmount": 89914.83, "rate": 90.3667, "fee": 5, "sourceCountry": "US", "targetCountry": "IN", "dateCollected": str(W.TODAY) + "T01:00:00Z"}]}
    ]}
    page.route("**/*", lambda r: r.continue_() if "127.0.0.1" in r.request.url else r.fulfill(json=us_in_wise if "api.wise.com" in r.request.url else [{"date": str(W.TODAY), "base": "USD", "quote": "INR", "rate": 92.83}], headers={"Access-Control-Allow-Origin": "*"}))
    page.goto(base + "index.html?send=US&receive=IN&amount=1000&sc=USD&tc=INR", wait_until="networkidle")
    W.check("US->IN shows unified providers and banks with real payout difference", page.locator("#results .cmp-row").count() == 3 and "3,157.19" in page.inner_text("#best-offer") and "Bank" in page.inner_text("#results"))
    page.click('#filter-bar [data-filter="bank"]')
    W.check("US->IN Banks filter isolates bank rows", page.locator("#results .cmp-row").count() == 1 and "Chase" in page.inner_text("#results"))
    page.click("#results .btn-details")
    W.check("US->IN expandable details row opens", page.locator("#results .cmp-detail-row:not([hidden])").count() == 1 and "Bank disclosure" in page.inner_text("#results"))
    page.click('#filter-bar [data-filter="all"]')
    page.select_option("#sort-select", "rate")
    W.check("US->IN sort by best exchange rate puts Wise first", "Wise" in page.locator("#results .cmp-row").first.inner_text())
    W.check("US->IN fits 360px mobile", page.evaluate("document.documentElement.scrollWidth <= innerWidth"))

    # 3. Nepal -> India, 100,000 NPR (no live quotes, indicative reference rate + corridor banks, no TapTap Send)
    page.unroute("**/*")
    page.route("**/*", lambda r: r.continue_() if "127.0.0.1" in r.request.url else r.fulfill(json={"providers": []} if "api.wise.com" in r.request.url else [{"date": str(W.TODAY), "base": "NPR", "quote": "INR", "rate": 0.62442}], headers={"Access-Control-Allow-Origin": "*"}))
    page.goto(base + "index.html?send=NP&receive=IN&amount=100000&sc=NPR&tc=INR", wait_until="networkidle")
    W.check("NP->IN shows honest unavailable state, indicative rate, and corridor banks without TapTap", "No verified quotes" in page.inner_text("#status") and "62,442" in page.inner_text("#ref") and "Nabil Bank" in page.inner_text("#directory-providers") and "Taptap" not in page.inner_text("#directory-providers"))

    # 4. UK -> Nepal, 1,000 GBP (live quotes + TapTap Send eligible in info-only section)
    page.unroute("**/*")
    gb_np_wise = {"providers": [
        {"name": "Remitly", "alias": "remitly", "type": "moneyTransferProvider", "quotes": [{"receivedAmount": 188680.65, "rate": 188.8676, "fee": 0.99, "sourceCountry": "GB", "targetCountry": "NP", "dateCollected": str(W.TODAY) + "T05:40:00Z"}]},
        {"name": "Wise", "alias": "wise", "type": "moneyTransferProvider", "quotes": [{"receivedAmount": 188590.0, "rate": 190.908, "fee": 12.14, "sourceCountry": "GB", "targetCountry": "NP", "deliveryEstimation": {"duration": {"min": "PT30M", "max": "PT30M"}}, "dateCollected": str(W.TODAY) + "T06:30:00Z"}]}
    ]}
    page.route("**/*", lambda r: r.continue_() if "127.0.0.1" in r.request.url else r.fulfill(json=gb_np_wise if "api.wise.com" in r.request.url else [{"date": str(W.TODAY), "base": "GBP", "quote": "NPR", "rate": 190.07}], headers={"Access-Control-Allow-Origin": "*"}))
    page.goto(base + "index.html?send=GB&receive=NP&amount=1000&sc=GBP&tc=NPR", wait_until="networkidle")
    W.check("GB->NP renders live quotes and includes TapTap Send in info-only directory", page.locator("#results .cmp-row").count() == 2 and "188,680.65" in page.inner_text("#best-offer") and "Taptap Send" in page.inner_text("#directory-providers"))

    # 5. India -> Nepal, 100,000 INR (no live quotes, indicative reference rate + SBI/Nabil banks, no TapTap Send)
    page.unroute("**/*")
    page.route("**/*", lambda r: r.continue_() if "127.0.0.1" in r.request.url else r.fulfill(json={"providers": []} if "api.wise.com" in r.request.url else [{"date": str(W.TODAY), "base": "INR", "quote": "NPR", "rate": 1.6015}], headers={"Access-Control-Allow-Origin": "*"}))
    page.goto(base + "index.html?send=IN&receive=NP&amount=100000&sc=INR&tc=NPR", wait_until="networkidle")
    W.check("IN->NP shows honest unavailable state, indicative rate, and Indo-Nepal banks without TapTap", "No verified quotes" in page.inner_text("#status") and "160,150" in page.inner_text("#ref") and "State Bank of India" in page.inner_text("#directory-providers") and "Taptap" not in page.inner_text("#directory-providers"))

    W.check("no script errors", not errors, "; ".join(errors))
    br.close()
print(f"{sum(W.results)}/{len(W.results)} checks passed")
sys.exit(0 if all(W.results) else 1)
