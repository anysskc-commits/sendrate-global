#!/usr/bin/env python3
"""Currency directory, conversion precision, analytics, and multi-source quote engine tests."""
import functools, http.server, sys, threading
import web_security_test as W
from playwright.sync_api import sync_playwright


import json as _json
from urllib.parse import urlparse as _urlparse, parse_qs as _parse_qs
# Quote times relative to the run, so quotes count as recent under the 6-hour "Live" rule.
import datetime as _dt
RECENT = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(minutes=10)).isoformat().replace("+00:00", "Z")

_USD = {"USD": 1, "EUR": 0.92, "GBP": 0.78, "JPY": 150.0, "NPR": 148.88, "INR": 92.83, "QAR": 3.64, "AED": 3.6725,
        "MYR": 4.45, "SAR": 3.75, "PHP": 58.5, "BDT": 122.0, "KWD": 0.307, "CHF": 0.88, "ZAR": 18.2, "SGD": 1.34,
        "THB": 34.5, "NZD": 1.7, "CAD": 1.4, "AUD": 1.52, "KWD": 0.307}


def fx_rows(url, fallback):
    """Echo the requested base/quotes so universal conversion mocks stay pair-accurate."""
    q = _parse_qs(_urlparse(url).query)
    base = (q.get("base") or [""])[0].upper()
    quotes = [x.strip().upper() for x in (q.get("quotes") or [""])[0].split(",") if x.strip()]
    fb = fallback[0] if isinstance(fallback, list) and fallback and isinstance(fallback[0], dict) else {}
    if str(fb.get("base", "")).upper() == base and str(fb.get("quote", "")).upper() in quotes:
        return fallback  # fixture already answers this exact pair
    if base in _USD and quotes and all(x in _USD for x in quotes) and "from" not in q:
        return [{"date": str(W.TODAY), "base": base, "quote": x, "rate": round(_USD[x] / _USD[base], 7)} for x in quotes]
    return fallback


def er_payload(url):
    base = _urlparse(url).path.rsplit("/", 1)[-1].upper()
    if base not in _USD:
        return {"result": "error", "error-type": "unsupported-code"}
    return {"result": "success", "base_code": base, "time_last_update_unix": 1798416151,
            "rates": {k: v / _USD[base] for k, v in _USD.items()}}


def currency_list():
    return [{"iso_code": c, "name": c, "type": "currency"} for c in sorted(_USD)]


LIST = [{"iso_code": c, "name": n, "iso_numeric": "1"} for c, n in (("USD", "US Dollar"), ("EUR", "Euro"), ("NPR", "Nepalese Rupee"))]
BOC_US_IN = {"observations": [{"d": str(W.TODAY), "FXUSDCAD": {"v": "1.4339"}, "FXINRCAD": {"v": "0.01544"}}]}


def route(r):
    if "127.0.0.1" in r.request.url:
        return r.continue_()
    if "bankofcanada.ca" in r.request.url:
        return r.fulfill(json=BOC_US_IN, headers={"Access-Control-Allow-Origin": "*"})
    if "open.er-api.com" in r.request.url:
        return r.fulfill(json=er_payload(r.request.url), headers={"Access-Control-Allow-Origin": "*"})
    data = LIST if "currencies" in r.request.url else [{"date": str(W.TODAY), "base": "USD", "quote": "NPR", "rate": 150.0}]
    r.fulfill(json=data, headers={"Access-Control-Allow-Origin": "*"})


def multi_route(wise_json, frankfurter_json, boc_json=None, wise_status=200):
    def _handler(r):
        if "127.0.0.1" in r.request.url:
            return r.continue_()
        url = r.request.url
        if "api.wise.com" in url:
            if wise_status != 200:
                return r.fulfill(status=wise_status, body="", headers={"Access-Control-Allow-Origin": "*"})
            return r.fulfill(json=wise_json, headers={"Access-Control-Allow-Origin": "*"})
        if "bankofcanada.ca" in url:
            return r.fulfill(json=boc_json if boc_json is not None else {"observations": []}, headers={"Access-Control-Allow-Origin": "*"})
        if "open.er-api.com" in url:
            return r.fulfill(json=er_payload(url), headers={"Access-Control-Allow-Origin": "*"})
        if "currencies" in url:
            return r.fulfill(json=currency_list(), headers={"Access-Control-Allow-Origin": "*"})
        return r.fulfill(json=fx_rows(url, frankfurter_json), headers={"Access-Control-Allow-Origin": "*"})
    return _handler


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

    # Default homepage opens USA -> India, $1,000 USD -> INR with populated multi-source quotes
    us_in_wise = {"providers": [
        {"name": "Remitly", "alias": "remitly", "type": "moneyTransferProvider", "quotes": [{"receivedAmount": 93072.02, "rate": 93.072, "fee": 0, "sourceCountry": "US", "targetCountry": "IN", "dateCollected": RECENT}]},
        {"name": "Wise", "alias": "wise", "type": "moneyTransferProvider", "quotes": [{"receivedAmount": 92756.54, "rate": 93.3963, "fee": 6.85, "sourceCountry": "US", "targetCountry": "IN", "deliveryEstimation": {"duration": {"min": "PT1S", "max": "PT1S"}}, "dateCollected": RECENT}]},
        {"name": "Chase (US)", "alias": "chase", "type": "bank", "quotes": [{"receivedAmount": 89914.83, "rate": 90.3667, "fee": 5, "sourceCountry": "US", "targetCountry": "IN", "dateCollected": RECENT}]}
    ]}
    pts = [{"date": str(W.TODAY - __import__("datetime").timedelta(days=d)), "base": "USD", "quote": c, "rate": r}
           for c, old, new in (("EUR", 1.0, 0.8), ("GBP", 1.0, 1.25)) for d, r in ((1, old), (0, new))]
    page.evaluate("localStorage.clear()")
    page.unroute("**/*")
    def default_home_route(r):
        if "127.0.0.1" in r.request.url:
            return r.continue_()
        if "api.wise.com" in r.request.url:
            return r.fulfill(json=us_in_wise, headers={"Access-Control-Allow-Origin": "*"})
        if "bankofcanada.ca" in r.request.url:
            return r.fulfill(json=BOC_US_IN, headers={"Access-Control-Allow-Origin": "*"})
        if "open.er-api.com" in r.request.url:
            return r.fulfill(json=er_payload(r.request.url), headers={"Access-Control-Allow-Origin": "*"})
        if "currencies" in r.request.url:
            return r.fulfill(json=currency_list(), headers={"Access-Control-Allow-Origin": "*"})
        if "quotes=EUR,GBP" in r.request.url:
            return r.fulfill(json=pts, headers={"Access-Control-Allow-Origin": "*"})
        return r.fulfill(json=fx_rows(r.request.url, [{"date": str(W.TODAY), "base": "USD", "quote": "INR", "rate": 92.83}]), headers={"Access-Control-Allow-Origin": "*"})
    page.route("**/*", default_home_route)
    page.goto(base + "index.html", wait_until="networkidle")
    W.check("homepage keeps globe and Send Smarter headline, omits duplicate secondary cards",
            page.locator("#hero-world-map svg.sr-globe").count() == 1
            and "Save More." in page.inner_text(".hero-display")
            and page.locator(".premium-trust, .premium-how, .rd-tools, .rd-calc-tabs, .rd-bottom-bar").count() == 0
            and page.locator("#transfer-calculator").is_visible())
    W.check("default homepage corridor is USA -> Nepal 1000 USD -> NPR", page.input_value("#fromCountry") == "US" and page.input_value("#toCountry") == "NP" and page.input_value("#fromCur") == "USD" and page.input_value("#toCur") == "NPR" and page.input_value("#amount") == "1000")
    page.locator("#fx-rate").filter(has_text="1 ").first.wait_for(timeout=15000)
    page.wait_for_timeout(400)
    W.check("default homepage universal strip shows USD -> NPR conversion with source and date", "USD → NPR" in page.inner_text("#fx-pair") and "1 USD = " in page.inner_text("#fx-rate") and "NPR" in page.inner_text("#fx-converted") and page.inner_text("#fx-source").strip() != "" and page.inner_text("#fx-date").strip() != "—")
    # Provider-table checks below use the USA -> India corridor explicitly (the default is now USA -> Nepal).
    page.goto(base + "index.html?send=US&receive=IN&amount=1000&sc=USD&tc=INR", wait_until="networkidle")
    page.wait_for_timeout(800)
    W.check("default homepage populates unified transfer + bank quotes with distinct status labels", page.locator("#results .cmp-row").count() == 3 and "Live provider quote" in page.inner_text("#results") and "Bank quote, collected by Wise" in page.inner_text("#results") and "315.48 INR vs next-best offer (Wise)" in page.inner_text("#best-offer"))
    page.click("#filters-panel summary.filters-summary")
    W.check("official central-bank rate and indicative reference shown separately", "Official bank-published rate" in page.inner_text("#ref") and "Indicative market reference" in page.inner_text("#ref") and "Bank of Canada" in page.inner_text("#source-pills"))
    W.check("only verified live providers appear (no unverified directory cards)", page.locator("#directory-providers .dir-card").count() == 0 and page.locator("#route-empty-disclosure").is_hidden())
    W.check("US->IN calculator breakdown displays You send, Transfer fee, Total cost, and Exchange rate", "Total cost" in page.inner_text("#best-offer") and "Transfer fee" in page.inner_text("#best-offer") and "1,000 USD" in page.inner_text("#best-offer"))
    W.check("US->IN never renders unverified provider cards alongside live quotes", "Taptap Send" not in page.inner_text("#results") and page.locator("#directory-providers").is_hidden())
    page.click('#amount-presets [data-amount="500"]')
    page.wait_for_timeout(150)
    W.check("preset amount chip updates send amount and recalculates", page.input_value("#amount") == "500")
    page.click('#amount-presets [data-amount="1000"]')
    page.wait_for_timeout(150)
    page.click('#filter-bar [data-filter="bank"]')
    W.check("US->IN Banks filter isolates bank rows", page.locator("#results .cmp-row").count() == 1 and "Chase" in page.inner_text("#results"))
    page.click("#results .btn-expand")
    W.check("US->IN expandable details row opens with source and recalculated payout", page.locator("#results .cmp-detail-row:not([hidden])").count() == 1 and "Recalculated net payout" in page.inner_text("#results") and "Intermediary fees" in page.inner_text("#results"))
    page.click('#filter-bar [data-filter="all"]')
    page.select_option("#sort-select", "rate")
    W.check("US->IN sort by best exchange rate puts Wise first", "Wise" in page.locator("#results .cmp-row").first.inner_text())
    W.check("homepage fits a phone", page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
    page.screenshot(path="/tmp/home.png")

    # Failed provider recovery state (Wise 503 -> clear explanation, no fabricated quotes)
    page.evaluate("localStorage.clear()")
    page.unroute("**/*")
    page.route("**/*", multi_route({}, [{"date": str(W.TODAY), "base": "USD", "quote": "INR", "rate": 92.83}], BOC_US_IN, wise_status=503))
    page.goto(base + "index.html?send=US&receive=IN&amount=1000&sc=USD&tc=INR", wait_until="networkidle")
    page.click("#filters-panel summary.filters-summary")
    W.check("failed quote source explains error without fabricating rows", page.locator("#results .cmp-row").count() == 0 and "could not be reached" in page.inner_text("#status") and "Unavailable" in page.inner_text("#source-pills"))
    W.check("failed quote service is not reported as an unsupported route", "load transfer quotes" in page.inner_text("#results") and "No verified remittance providers" not in page.inner_text("main"), page.inner_text("#results")[:200])

    hist = [{"date": str(W.TODAY - __import__("datetime").timedelta(days=d)), "base": "USD", "quote": c, "rate": r}
            for c, old, new in (("EUR", 1.0, 1.1), ("GBP", 2.0, 1.0)) for d, r in ((5, old), (0, new))]
    page.unroute("**/*")
    page.route("**/*", lambda r: r.continue_() if "127.0.0.1" in r.request.url else r.fulfill(json=hist, headers={"Access-Control-Allow-Origin": "*"}))
    page.goto(base + "analytics.html", wait_until="networkidle")
    W.check("analytics compares two currencies", page.locator("#an-chart polyline").count() == 2 and "+10.00%" in page.inner_text("#an-rows") and "-50.00%" in page.inner_text("#an-rows"))
    W.check("analytics fits a phone", page.evaluate("document.documentElement.scrollWidth <= innerWidth"))

    # Additional corridors: Thailand -> India, 1,000 THB
    page.evaluate("localStorage.clear()")
    page.unroute("**/*")
    th_wise = {"providers": [{"name": "Wise", "alias": "wise", "type": "moneyTransferProvider", "quotes": [{"receivedAmount": 2610.55, "rate": 2.7395, "fee": 47.07, "sourceCountry": "TH", "targetCountry": "IN", "deliveryEstimation": {"duration": {"min": "PT1S", "max": "PT1S"}}, "dateCollected": RECENT}]}]}
    page.route("**/*", multi_route(th_wise, [{"date": str(W.TODAY), "base": "THB", "quote": "INR", "rate": 2.7297}]))
    page.goto(base + "index.html?send=TH&receive=IN&amount=1000&sc=THB&tc=INR", wait_until="networkidle")
    W.check("TH->IN restores corridor, renders best offer and excludes TapTap Send", page.input_value("#fromCountry") == "TH" and page.input_value("#toCountry") == "IN" and "2,610.55" in page.inner_text("#best-offer") and "Under 1 min" in page.inner_text("#results") and "Taptap" not in page.inner_text("#directory-providers"))
    W.check("best offer comes straight after the calculator and the theme button sits in the header", page.evaluate("() => document.querySelector('.premium-stage').nextElementSibling.id === 'best-offer' && !!document.querySelector('.site-header .theme-toggle')"))
    W.check("visitors see plain source names", page.evaluate("() => !/Wise Comparison API v4|Frankfurter API v2/.test(document.querySelector('main').innerText)"))

    # Nepal -> India, 100,000 NPR
    page.unroute("**/*")
    page.route("**/*", multi_route({"providers": []}, [{"date": str(W.TODAY), "base": "NPR", "quote": "INR", "rate": 0.62442}]))
    page.goto(base + "index.html?send=NP&receive=IN&amount=100000&sc=NPR&tc=INR", wait_until="networkidle")
    W.check("NP->IN shows exact empty-state message, indicative rate, collapsed disclosure, and zero provider cards", "No verified remittance providers are currently available for this route." in page.inner_text("#results") and "62,442" in page.inner_text("#ref") and page.locator("#directory-providers .dir-card").count() == 0 and page.locator("#route-empty-disclosure details[open]").count() == 0)

    # UK -> Nepal, 1,000 GBP
    page.unroute("**/*")
    gb_np_wise = {"providers": [
        {"name": "Remitly", "alias": "remitly", "type": "moneyTransferProvider", "quotes": [{"receivedAmount": 188680.65, "rate": 188.8676, "fee": 0.99, "sourceCountry": "GB", "targetCountry": "NP", "dateCollected": RECENT}]},
        {"name": "Wise", "alias": "wise", "type": "moneyTransferProvider", "quotes": [{"receivedAmount": 188590.0, "rate": 190.908, "fee": 12.14, "sourceCountry": "GB", "targetCountry": "NP", "deliveryEstimation": {"duration": {"min": "PT30M", "max": "PT30M"}}, "dateCollected": RECENT}]}
    ]}
    page.route("**/*", multi_route(gb_np_wise, [{"date": str(W.TODAY), "base": "GBP", "quote": "NPR", "rate": 190.07}]))
    page.goto(base + "index.html?send=GB&receive=NP&amount=1000&sc=GBP&tc=NPR", wait_until="networkidle")
    W.check("GB->NP renders only verified live quotes with no unverified directory cards", page.locator("#results .cmp-row").count() == 2 and "188,680.65" in page.inner_text("#best-offer") and page.locator("#directory-providers .dir-card").count() == 0)

    # USA -> Nepal Natural Earth map highlight & route arc check
    page.goto(base + "index.html?send=US&receive=NP&amount=1000&sc=USD&tc=NPR", wait_until="networkidle")
    W.check("US->NP globe highlights US and NP with route arc", page.locator('#hero-world-map .ne-country-send[data-iso="US"]').count() == 1 and page.locator('#hero-world-map .ne-country-recv[data-iso="NP"]').count() == 1 and page.locator("#hero-world-map .ne-route-arc").count() >= 1 and page.locator("#transfer-calculator").is_visible())

    # India -> Nepal, 100,000 INR
    page.unroute("**/*")
    page.route("**/*", multi_route({"providers": []}, [{"date": str(W.TODAY), "base": "INR", "quote": "NPR", "rate": 1.6015}]))
    page.goto(base + "index.html?send=IN&receive=NP&amount=100000&sc=INR&tc=NPR", wait_until="networkidle")
    W.check("IN->NP shows exact empty-state message, indicative rate, and zero irrelevant provider cards", "No verified remittance providers are currently available for this route." in page.inner_text("#results") and "160,150" in page.inner_text("#ref") and page.locator("#directory-providers .dir-card").count() == 0)


    # Universal currency conversion: URL-initialised pairs beyond the remittance corridors
    page.evaluate("localStorage.clear()")
    page.goto(base + "index.html?send=QA&receive=NP&amount=1000&sc=QAR&tc=NPR", wait_until="networkidle")
    page.locator("#fx-rate").filter(has_text="1 ").first.wait_for(timeout=15000)
    page.wait_for_timeout(400)
    W.check("QA->NP URL keeps QAR -> NPR and converts", page.input_value("#fromCountry") == "QA" and page.input_value("#toCountry") == "NP" and page.input_value("#fromCur") == "QAR" and page.input_value("#toCur") == "NPR" and "QAR → NPR" in page.inner_text("#fx-pair") and "NPR" in page.inner_text("#fx-converted"), page.inner_text("#fx-strip"))
    W.check("QA->NP URL is preserved in the address bar", "sc=QAR" in page.url and "tc=NPR" in page.url and "send=QA" in page.url, page.url)
    page.goto(base + "index.html?send=US&receive=JP&amount=500&sc=USD&tc=JPY", wait_until="networkidle")
    page.locator("#fx-rate").filter(has_text="1 ").first.wait_for(timeout=15000)
    page.wait_for_timeout(400)
    W.check("US->JP URL keeps USD -> JPY with amount 500", page.input_value("#toCur") == "JPY" and page.input_value("#toCountry") == "JP" and page.input_value("#amount") == "500" and "USD → JPY" in page.inner_text("#fx-pair"), page.inner_text("#fx-strip"))
    page.goto(base + "index.html?sc=BDT&tc=KWD&amount=250.50", wait_until="networkidle")
    page.locator("#fx-rate").filter(has_text="1 ").first.wait_for(timeout=15000)
    page.wait_for_timeout(400)
    W.check("sc/tc without send/receive maps BDT -> KWD and keeps decimal amount", page.input_value("#fromCur") == "BDT" and page.input_value("#toCur") == "KWD" and page.input_value("#fromCountry") == "BD" and page.input_value("#toCountry") == "KW" and page.input_value("#amount") == "250.50", page.url + " | " + page.inner_text("#fx-strip"))
    page.click("#swap-route")
    page.locator("#fx-rate").filter(has_text="1 ").first.wait_for(timeout=15000)
    page.wait_for_timeout(400)
    W.check("swap reverses BDT -> KWD into KWD -> BDT", page.input_value("#fromCur") == "KWD" and page.input_value("#toCur") == "BDT" and "sc=KWD" in page.url and "tc=BDT" in page.url, page.url)
    page.click("#fx-pick-to")
    page.fill("#fx-picker-search", "rand")
    page.wait_for_timeout(150)
    W.check("searchable currency picker filters by currency name", page.locator("#fx-picker-list .fx-picker-item[data-code='ZAR']").count() == 1)
    page.keyboard.press("Enter")
    page.locator("#fx-rate").filter(has_text="1 ").first.wait_for(timeout=15000)
    page.wait_for_timeout(400)
    W.check("picker selection updates receiving currency and URL", page.input_value("#toCur") == "ZAR" and "tc=ZAR" in page.url, page.url)
    page.fill("#amount", "-5")
    page.wait_for_timeout(500)
    W.check("invalid amount shows inline validation", "Invalid amount" in page.inner_text("#fx-source") or "greater than zero" in page.inner_text("#fx-note"), page.inner_text("#fx-strip"))
    page.fill("#amount", "1234.56")
    page.wait_for_timeout(600)
    W.check("decimal amount recalculates instantly", "1,234.56" not in "" and page.inner_text("#fx-converted").strip() not in ("—", "…"), page.inner_text("#fx-strip"))
    W.check("universal pages fit a phone", page.evaluate("document.documentElement.scrollWidth <= innerWidth"))


    # Saved-state override prevention + auto local currency + manual override + popstate
    page.evaluate("localStorage.setItem('sr:lastRoute', JSON.stringify({send:'US',receive:'NP',sc:'USD',tc:'NPR'}))")
    page.goto(base + "index.html?send=QA&receive=NP&amount=1000&sc=QAR&tc=NPR", wait_until="networkidle")
    page.wait_for_timeout(300)
    W.check("URL params override stale saved localStorage state", page.input_value("#fromCountry") == "QA" and page.input_value("#fromCur") == "QAR" and "$" not in page.inner_text("#from-symbol"))

    # Picking a country automatically switches currency to that country's local currency (no USD fallback)
    page.select_option("#fromCountry", "JP")
    page.wait_for_timeout(300)
    W.check("selecting Japan automatically sets sending currency to JPY and symbol to ¥", page.input_value("#fromCur") == "JPY" and "¥" in page.inner_text("#from-symbol") and "sc=JPY" in page.url, page.url)

    page.select_option("#toCountry", "SA")
    page.wait_for_timeout(300)
    W.check("selecting Saudi Arabia as receiving country sets currency to SAR", page.input_value("#toCur") == "SAR" and "tc=SAR" in page.url, page.url)

    # Browser Back restores previous route via popstate (pushState worked)
    page.go_back(wait_until="domcontentloaded")
    page.wait_for_timeout(400)
    W.check("browser Back restores previous route via popstate", page.input_value("#fromCountry") == "JP" and page.input_value("#toCountry") == "NP" and page.input_value("#toCur") == "NPR", page.url)

    # Manual currency pick stays until country changes again
    page.click("#fx-pick-from")
    page.fill("#fx-picker-search", "EUR")
    page.wait_for_timeout(150)
    page.keyboard.press("Enter")
    page.wait_for_timeout(300)
    W.check("manual currency pick keeps EUR with Japan until country changes", page.input_value("#fromCur") == "EUR" and page.input_value("#fromCountry") == "JP", page.url)
    page.select_option("#fromCountry", "AE")
    page.wait_for_timeout(300)
    W.check("changing country to UAE resets currency to AED", page.input_value("#fromCur") == "AED" and "AED" in page.inner_text("#from-symbol"), page.url)

    W.check("no script errors", not errors, "; ".join(errors))
    br.close()
print(f"{sum(W.results)}/{len(W.results)} checks passed")
sys.exit(0 if all(W.results) else 1)
