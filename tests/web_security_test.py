#!/usr/bin/env python3
"""Offline browser security test: serves docs/ locally and mocks both rate APIs.

Usage: python tests/web_security_test.py [SITE_DIR]   (needs: pip install playwright && playwright install chromium)
"""
import functools
import http.server
import json
import os
import re
import sys
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
SITE = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs"
TODAY = datetime.now(timezone.utc).date()
EVIL = '"><img src=x onerror="window.__pwned=1">'
results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))


def rates(url, hostile):
    parsed = urlparse(url)
    if parsed.path.endswith("/currencies"):
        items = [
            {"iso_code": "USD", "iso_numeric": "840", "name": "US Dollar", "symbol": "$", "type": "currency"},
            {"iso_code": "EUR", "iso_numeric": "978", "name": "Euro", "symbol": "€", "type": "currency"},
            {"iso_code": "GBP", "iso_numeric": "826", "name": "British Pound", "symbol": "£", "type": "currency"},
            {"iso_code": "NPR", "iso_numeric": "524", "name": "Nepalese Rupee", "symbol": "₨", "type": "currency"},
            {"iso_code": "INR", "iso_numeric": "356", "name": "Indian Rupee", "symbol": "₹", "type": "currency"},
            {"iso_code": "PHP", "iso_numeric": "608", "name": "Philippine Peso", "symbol": "₱", "type": "currency"},
            {"iso_code": "AUD", "iso_numeric": "036", "name": "Australian Dollar", "symbol": "$", "type": "currency"},
            {"iso_code": "MXN", "iso_numeric": "484", "name": "Mexican Peso", "symbol": "$", "type": "currency"},
            {"iso_code": "BTC", "iso_numeric": None, "name": "Bitcoin", "symbol": "₿", "type": "crypto"},
            {"iso_code": "ETH", "iso_numeric": None, "name": "Ethereum", "symbol": "Ξ", "type": "crypto"},
            {"iso_code": "AAVE", "iso_numeric": None, "name": "Aave", "symbol": None, "type": "crypto"},
            {"iso_code": "XAU", "iso_numeric": "959", "name": "Gold (Troy Ounce)", "symbol": None, "type": "metal"},
        ]
        if hostile:
            items.append({"iso_code": "CAD", "iso_numeric": "124", "name": EVIL, "symbol": "$", "type": "currency"})
        return items
    q = parse_qs(parsed.query)
    base, quote = q["base"][0], q["quotes"][0]
    if "from" in q:
        end = date.fromisoformat(q.get("to", [TODAY.isoformat()])[0])
        rows = [{"date": (end - timedelta(days=i)).isoformat(), "base": base, "quote": quote, "rate": 150 - i / 10}
                for i in range(10)]
    else:
        rows = [{"date": TODAY.isoformat(), "base": base, "quote": quote, "rate": 150.0}]
    if hostile:
        rows = [{**r, "date": EVIL} for r in rows] + [{**rows[0], "rate": 1e300}]
    return rows


def quotes(hostile):
    logo = "https://evil.example/x.svg" if hostile else "https://wise.com/x.svg"
    q = {"receivedAmount": 149000.0, "rate": 149.5, "fee": 2.5, "dateCollected": f"{TODAY}T01:00:00Z",
         "sourceCountry": "US"}
    providers = [{"alias": "remitly", "name": "Remitly", "type": "moneyTransferProvider",
                  "logos": {"normal": {"svgUrl": logo}}, "quotes": [q]}]
    if hostile:
        providers += [
            {"alias": "constructor", "name": EVIL, "type": "moneyTransferProvider",
             "logos": {"normal": {"svgUrl": "javascript:alert(1)"}}, "quotes": [{**q, "sourceCountry": EVIL,
                                                                                "dateCollected": EVIL}]},
            {"alias": {"toString": 1}, "name": {"toString": 1}, "type": "moneyTransferProvider", "quotes": [q]},
            {"alias": "x", "name": "X", "type": "moneyTransferProvider", "quotes": "not-a-list"},
        ]
    return {"providers": providers}


def visit(browser, url, hostile=False):
    ctx = browser.new_context()
    page = ctx.new_page()
    errors, external = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

    def route(r):
        u = r.request.url
        host = urlparse(u).hostname
        headers = {"Access-Control-Allow-Origin": "*"}
        if host == "127.0.0.1":
            return r.continue_()
        external.append(host)
        if host == "api.frankfurter.dev":
            return r.fulfill(json=rates(u, hostile), headers=headers)
        if host == "open.er-api.com":
            return r.fulfill(json={"result": "success", "base_code": "USD", "time_last_update_unix": 1798416151,
                                  "rates": {"USD": 1, "EUR": 0.92, "GBP": 0.78, "NPR": 148.88, "INR": 93.0, "JPY": 150.0}}, headers=headers)
        if host == "api.wise.com":
            return r.fulfill(json=quotes(hostile), headers=headers)
        if host == "www.bankofcanada.ca":
            return r.fulfill(json={"observations": [{"d": TODAY.isoformat(), "FXUSDCAD": {"v": "1.4339"}, "FXINRCAD": {"v": "0.01544"}, "FXGBPCAD": {"v": "1.8346"}}]}, headers=headers)
        if host == "wise.com":
            return r.fulfill(body='<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>',
                             content_type="image/svg+xml")
        return r.abort()

    page.route("**/*", route)
    page.goto(url, wait_until="networkidle")
    return ctx, page, errors, external


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(SITE)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}/"
    pages = sorted(p.name for p in SITE.glob("*.html"))
    check("every page in web/ is visited", len(pages) >= 45 and set(pages) >= {"index.html", "coverage.html", "aed-to-pkr.html"}, str(len(pages)))
    with sync_playwright() as p:
        exe = os.environ.get("CHROME_PATH")
        browser = p.chromium.launch(**({"executable_path": exe} if exe else {}))
        for name in pages:
            ctx, page, errors, external = visit(browser, base + name)
            check(f"{name}: no script/CSP errors", not errors, "; ".join(errors)[:300])
            bad = set(external) - {"api.frankfurter.dev", "api.wise.com", "wise.com", "www.bankofcanada.ca", "open.er-api.com"}
            check(f"{name}: no unexpected network hosts", not bad, str(bad))
            ctx.close()

        ctx, page, errors, external = visit(browser, base + "nepal-india.html", hostile=True)
        state = page.evaluate("""() => ({pwned: !!window.__pwned,
            injected: document.querySelectorAll('img[src="x"], [onerror]').length,
            badHref: [...document.querySelectorAll('a[href]')].filter(a => /^(javascript:|data:)|function/i.test(a.getAttribute('href'))).length,
            text: document.body.innerText})""")
        check("hostile data: no script execution", not state["pwned"])
        check("hostile data: no injected elements or unsafe links", not state["injected"] and not state["badHref"])
        check("hostile data: no requests to the hostile logo host", "evil.example" not in external)
        check("hostile data: bad dates and rates rejected", "temporarily unavailable" in state["text"]
              and not re.search(r"e\+300|1,000,000,000,000", state["text"]))
        check("hostile data: page keeps working", "Remitly" in state["text"] and not errors, "; ".join(errors)[:300])
        ctx.close()

        for mode in ("malformed", "server-error", "stale"):
            ctx = browser.new_context()
            page = ctx.new_page()
            errors, calls = [], []
            page.on("pageerror", lambda e: errors.append(str(e)))

            def broken(r, mode=mode):
                if urlparse(r.request.url).hostname == "127.0.0.1":
                    return r.continue_()
                calls.append(r.request.url)
                headers = {"Access-Control-Allow-Origin": "*"}
                if mode == "server-error":
                    return r.fulfill(status=503, body="", headers=headers)
                if mode == "stale" and "frankfurter" in r.request.url:
                    old = [{**x, "date": "2000-01-03"} for x in rates(r.request.url, False)]
                    return r.fulfill(json=old, headers=headers)
                return r.fulfill(body="{not json", headers=headers)

            page.route("**/*", broken)
            page.goto(base + "nepal-india.html", wait_until="networkidle")
            page.wait_for_timeout(2500)
            text = page.inner_text("body")
            check(f"{mode}: shows unavailable, no crash", "unavailable" in text.lower() and not errors, "; ".join(errors))
            check(f"{mode}: no best-value claim", page.locator(".best-value").count() == 0)
            if mode == "server-error":
                check("server-error: requests are retried", any(calls.count(u) >= 2 for u in calls))
            ctx.close()

        ctx, page, errors, _ = visit(browser, base + "nepal-india.html")
        page.set_viewport_size({"width": 360, "height": 740})
        page.fill("#need", "50000")
        page.click("#need-use")
        page.wait_for_timeout(1200)
        check("reverse calculator fills the amount", page.input_value("#amount") == "337", page.input_value("#amount"))
        page.evaluate("navigator.share = d => { window.__shared = d; return Promise.resolve(); }")
        page.click('[data-act="share"]')
        shared = page.evaluate("window.__shared || {}")
        check("share sends the result and link", "Remitly" in shared.get("text", "") and "to=NPR" in shared.get("url", ""))
        check("no sideways scroll at 360px", page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0)
        page.screenshot(path="/tmp/m.png")
        ctx.close()

        ctx, page, errors, _ = visit(browser, base + "dashboard.html")
        page.set_viewport_size({"width": 360, "height": 740})
        check("dashboard lists 12 pairs", page.locator("#dash-rows tr").count() == 12)
        page.click('[aria-label="Save AED/INR"]')
        check("saved pair moves to top", "AED/INR" in page.locator("#dash-rows tr").first.inner_text())
        page.fill("#old-rate", "140")
        check("converter and gain/loss maths", "150,000" in page.inner_text("#conv-out") and "10,000" in page.inner_text("#gain-out"))
        check("dashboard fits 360px", page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0)
        ctx.close()

        ctx, page, errors, _ = visit(browser, base + "markets.html")
        check("markets: 12 pairs, no invented yearly change", page.locator("#market-rows tr").count() == 12
              and page.locator("#market-rows tr").first.locator("td").nth(4).inner_text() == "\u2014")
        ctx.close()
        ctx, page, errors, _ = visit(browser, base + "providers.html")
        both = page.locator("#provider-list article").count()
        page.select_option("#dest-pick", "IN")
        india = page.inner_text("#provider-list")
        check("providers: destination filter", both > 0 and "Taptap" not in india and "Wise" in india and not errors)
        ctx.close()

        ctx, page, errors, _ = visit(browser, base + "convert.html?from=USD&to=EUR")
        page.set_viewport_size({"width": 360, "height": 740})
        opts = page.eval_on_selector_all("#list option", "o => o.map(x => x.value)")
        check("convert: fiat only (no crypto or metals)", len(opts) == 8 and not any(k in " ".join(opts) for k in ("BTC", "ETH", "AAVE", "XAU")), str(opts))
        check("convert: shows USD to EUR result and SVG chart", "100 USD =" in page.inner_text("#result") and "EUR" in page.inner_text("#result") and page.locator("#chart polyline").count() == 1)
        page.click("#swap")
        page.wait_for_timeout(300)
        check("convert: swap reverses pair to EUR to USD", "100 EUR =" in page.inner_text("#result") and "USD" in page.inner_text("#result"))
        page.fill("#amount", "१,०००")
        page.wait_for_timeout(300)
        check("convert: accepts Nepali digits and commas", "1,000 EUR =" in page.inner_text("#result"), page.inner_text("#result"))
        page.click("#save")
        check("convert: saves favourite pair", "EUR" in page.inner_text("#favs") and "USD" in page.inner_text("#favs"))
        check("convert: fits 360px", page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0 and not errors, "; ".join(errors))
        ctx.close()

        ctx, page, errors, _ = visit(browser, base + "index.html?send=US&receive=NP")
        page.set_viewport_size({"width": 360, "height": 740})
        page.wait_for_timeout(500)
        check("global home: fits 360px with no errors", page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0 and not errors, "; ".join(errors))
        check("global home: renders country-verified quote without wrong-country leak", "Remitly" in page.inner_text("#results") or "No verified remittance providers" in page.inner_text("#status"), page.inner_text("#status"))
        ctx.close()

        ctx, page, errors, _ = visit(browser, base + "alerts.html")
        page.set_viewport_size({"width": 360, "height": 740})
        page.fill("#a", "USD")
        page.fill("#b", "EUR")
        page.fill("#target", "0.8")
        page.click("#add")
        page.wait_for_timeout(500)
        check("alerts: saves and evaluates rate target at 360px", "USD to EUR" in page.inner_text("#alerts") and page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0 and not errors, page.inner_text("#alerts"))
        ctx.close()

        ctx, page, errors, _ = visit(browser, base + "index.html")
        unsafe = page.eval_on_selector_all('a[target="_blank"]', "a => a.filter(x => !/noopener/.test(x.rel) || x.protocol !== 'https:').length")
        check("external links use https and noopener", unsafe == 0, str(unsafe))
        page.set_content(f'<iframe src="{base}index.html" width="800" height="600"></iframe>', wait_until="networkidle")
        text = page.frames[1].inner_text("body").strip()
        check("framed page is replaced by an open-in-new-tab link", text == "Open SendRate in its own tab", text[:80])
        ctx.close()
        ctx, page, errors, _ = visit(browser, base + "nepal-india.html?from=GBP&to=INR&amount=500")
        check("detailed page keeps the linked amount", page.input_value("#amount") == "500" and "amount=500" in page.url)
        check("no hand-typed Taptap fee", "£1.00" not in page.inner_text("body"))
        ctx.close()
        ctx, page, errors, _ = visit(browser, base + "index.html?send=GB&receive=IN&amount=500")
        check("homepage keeps the linked amount", page.input_value("#amount") == "500" and "amount=500" in page.url and not errors)
        page.fill("#amount", "2000000000")
        page.click("#go")
        check("homepage rejects huge amounts", "no more than" in page.inner_text("#status"))
        ctx.close()
        browser.close()
    server.shutdown()
    print(f"\n{sum(results)}/{len(results)} checks passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
