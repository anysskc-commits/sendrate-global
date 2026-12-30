#!/usr/bin/env python3
"""Offline browser tests for the Gulf -> Nepal rate board and no-quote states."""
import copy, datetime as dt, functools, http.server, json, sys, threading
from urllib.parse import parse_qs, urlparse
import web_security_test as W
from playwright.sync_api import sync_playwright

CORS = {"Access-Control-Allow-Origin": "*"}
LABEL = "Published exchange rates · fees shown where the provider publishes them · not a live executable quote"
NOTE = "Payout options appear when verified quotes are available for this route."
BASE_DATA = json.loads((W.SITE / "data" / "published-rates.json").read_text(encoding="utf-8"))
# This file covers the Gulf -> Nepal behaviour; fees and other corridors are in published_browser_test.py.
BASE_DATA["providers"] = [e for e in BASE_DATA["providers"] if e["toCurrency"] == "NPR" and e["currency"] in BASE_DATA["reference"]["rates"]]
state = {"data": None, "fail": False}


def stamp(hours_ago=0):
    t = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours_ago)
    return t.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def fresh_data():
    d = copy.deepcopy(BASE_DATA)
    ref = d["reference"]["rates"]
    for i, e in enumerate(d["providers"]):
        if not e.get("rate"):
            e["rate"] = ref[e["currency"]]["rate"]
        e.update(status="ok", fetchedAt=stamp(1), publishedAt=None, rankable=True, fee=None)
    return d


def handler(r):
    url = r.request.url
    u = urlparse(url)
    if u.hostname == "127.0.0.1":
        if u.path.endswith("/data/published-rates.json"):
            if state["fail"]:
                return r.fulfill(status=503, body="down")
            return r.fulfill(json=state["data"])
        return r.continue_()
    q = {k: v[0] for k, v in parse_qs(u.query).items()}
    if "api.wise.com" in url:
        amount = float(q.get("sendAmount", 1000))
        sc, tc = q.get("sourceCountry"), q.get("targetCountry")
        providers = []
        if sc in ("US", "AE"):
            providers = [{"alias": "wise", "name": "Wise", "type": "moneyTransferProvider", "quotes": [dict(
                rate=40, fee=10, receivedAmount=round((amount - 10) * 40, 2), sourceCountry=sc, targetCountry=tc,
                dateCollected=stamp(0), payOutMethod="BANK_DEPOSIT")]}]
        return r.fulfill(json=dict(sourceCurrency=q["sourceCurrency"], targetCurrency=q["targetCurrency"],
                                   sourceCountry=sc, targetCountry=tc, amount=amount, amountType="SEND",
                                   providers=providers), headers=CORS)
    if "bankofcanada.ca" in url:
        return r.fulfill(json={"observations": []}, headers=CORS)
    if "currencies" in url:
        return r.fulfill(json=[], headers=CORS)
    if "open.er-api.com" in url:
        b = u.path.rsplit("/", 1)[-1]
        return r.fulfill(json={"result": "success", "base_code": b, "time_last_update_unix": 1798416151,
                               "rates": {b: 1, "USD": 1, "NPR": 40, "INR": 25}}, headers=CORS)
    quotes = [x for x in q.get("quotes", "").split(",") if x]
    return r.fulfill(json=[{"date": str(W.TODAY), "base": q.get("base", "USD"), "quote": x, "rate": 40} for x in quotes], headers=CORS)


CONTRAST = """() => {
  const rgb = s => (s.match(/[\\d.]+/g) || []).map(Number);
  const lum = c => c.slice(0,3).map(v => (v/=255) <= .03928 ? v/12.92 : ((v+.055)/1.055)**2.4).reduce((a,v,i) => a+v*[.2126,.7152,.0722][i], 0);
  const bad = [];
  for (const e of document.querySelectorAll('#gulf-board *, #payout-filter-note, .gulf-pointer')) {
    if (![...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()) || !e.checkVisibility()) continue;
    let n = e, bg = null;
    while (n && !bg) { const s = getComputedStyle(n), c = rgb(s.backgroundColor);
      if (c.length === 3 || c[3] > .9) bg = c; n = n.parentElement; }
    if (!bg) continue;
    const a = lum(rgb(getComputedStyle(e).color)), b = lum(bg), r = (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
    if (r < 3) bad.push(e.className + ' ' + r.toFixed(1));
  }
  return [...new Set(bad)];
}"""

server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(W.Quiet, directory=str(W.SITE)))
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{server.server_port}/"
check = W.check


def route(sc, cur, tc="NP", tcur="NPR", amt=1000):
    return f"index.html?send={sc}&receive={tc}&amount={amt}&sc={cur}&tc={tcur}"


def wait(p):
    p.wait_for_function("""() => document.querySelector('#results').getAttribute('aria-busy') !== 'true' &&
        document.querySelector('#results .cmp-row, #results .empty-quotes-card')""", timeout=15000)
    p.wait_for_timeout(100)


with sync_playwright() as pw:
    br = pw.chromium.launch()
    errors = []

    def open_page(path, width=1440, theme="light", data=None, fail=False):
        state["data"] = data or fresh_data()
        state["fail"] = fail
        ctx = br.new_context(viewport={"width": width, "height": 860}, reduced_motion="reduce")
        p = ctx.new_page()
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.route("**/*", handler)
        p.goto(base + path, wait_until="domcontentloaded")
        p.evaluate("t => document.documentElement.setAttribute('data-theme', t)", theme)
        wait(p)
        return ctx, p

    def board(p):
        p.wait_for_selector("#gulf-nrb", timeout=10000)
        return p.inner_text("#gulf-board")

    for width in (1440, 390):
        for theme in ("light", "dark"):
            tag = f"{width}px {theme}"
            ctx, p = open_page(route("QA", "QAR"), width, theme)
            text = board(p)
            qa = sorted([e for e in state["data"]["providers"] if e["country"] == "QA"], key=lambda e: -e["rate"])
            ids = p.locator("#gulf-board .gulf-row").evaluate_all("es => es.map(e => e.dataset.gulfProvider)")
            check(f"{tag}: board title and label", "Gulf → Nepal provider rates" in text and LABEL in text)
            check(f"{tag}: real last-updated time shown", "Published rates last updated:" in text)
            check(f"{tag}: 30-minute wording only while data is recent, otherwise overdue", ("Rates refresh about every 30 minutes." in text) != ("refresh is overdue" in text))
            check(f"{tag}: all Qatar providers sorted by rate", ids == [e["id"] for e in qa], str(ids))
            first = p.locator("#gulf-board .gulf-row").first
            expect = f"{1000 * qa[0]['rate']:,.2f} NPR"
            check(f"{tag}: recipient amount at published rate", expect in first.inner_text(), first.inner_text())
            check(f"{tag}: time and visit link", first.locator("time").count() == 1 and first.locator("a.gulf-visit").inner_text() == "Visit provider")
            check(f"{tag}: NRB reference row", "Nepal Rastra Bank official rate" in p.inner_text("#gulf-nrb") and "Reference only" in p.inner_text("#gulf-nrb"))
            check(f"{tag}: board is separate from live quotes", p.locator("#best-offer").is_hidden() and p.locator("#results .cmp-row").count() == 0
                  and p.locator("#results .gulf-row, #best-offer .gulf-row").count() == 0 and "Best" not in text)
            check(f"{tag}: payout filter disabled with explanation", p.locator("#payout-filter").is_disabled()
                  and p.locator("#payout-filter-note").is_visible() and p.inner_text("#payout-filter-note") == NOTE
                  and p.eval_on_selector("#payout-filter", "e => getComputedStyle(e).borderTopStyle") == "dashed")
            p.click("#go")
            wait(p)
            top = p.evaluate("() => Math.min(...['#compare-results','#results'].map(s => document.querySelector(s).getBoundingClientRect().top).filter(v => v >= 0))")
            check(f"{tag}: Compare scrolls to results", 0 <= top < 300 and p.locator("#results .empty-quotes-card").is_visible(), str(top))
            check(f"{tag}: board sits directly below the empty state", p.evaluate("() => document.querySelector('#results').nextElementSibling.id === 'gulf-board'")
                  and p.locator("#results .gulf-pointer").is_visible() and p.locator("#gulf-board").is_visible())
            p.wait_for_timeout(300)
            bad = p.evaluate(CONTRAST)
            check(f"{tag}: readable contrast", not bad, "; ".join(bad))
            check(f"{tag}: no horizontal overflow", p.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0)
            ctx.close()

    ctx, p = open_page(route("SA", "SAR"), 390)
    text = board(p)
    check("no-source country shows message and NRB reference", "No public provider rates available for this route yet." in text
          and p.locator(".gulf-row").count() == 0 and "SAR" in p.inner_text("#gulf-nrb"))
    ctx.close()

    ctx, p = open_page(route("AE", "AED"))
    board(p)
    check("board coexists with live quotes without replacing them", p.locator("#best-offer").is_visible()
          and "Wise" in p.inner_text("#best-offer") and p.locator(".gulf-row").count() > 0 and not p.locator("#payout-filter").is_disabled()
          and p.evaluate("() => document.querySelector('#compare-results').nextElementSibling.id === 'gulf-board'"))
    p.fill("#amount", "2000")
    p.wait_for_timeout(500)
    wait(p)
    ae = max(e["rate"] for e in state["data"]["providers"] if e["country"] == "AE")
    check("amount change updates board", f"{2000 * ae:,.2f} NPR" in p.locator(".gulf-row").first.inner_text())
    p.select_option("#fromCountry", "US")
    wait(p)
    check("non-Gulf route hides board", p.locator("#gulf-board").is_hidden())
    ctx.close()

    ctx, p = open_page(route("QA", "QAR", "IN", "INR"))
    check("route without published data hides board", p.locator("#gulf-board").is_hidden())
    check("any no-quote route explains payout filter", p.inner_text("#payout-filter-note") == NOTE and p.locator(".gulf-pointer").count() == 0)
    p.click("#go")
    wait(p)
    top = p.evaluate("() => Math.min(...['#compare-results','#results'].map(s => document.querySelector(s).getBoundingClientRect().top).filter(v => v >= 0))")
    check("Compare scrolls on other no-quote routes", 0 <= top < 300 and p.locator("#results .empty-quotes-card").is_visible(), str(top))
    ctx.close()

    d = fresh_data()
    qa = [e for e in d["providers"] if e["country"] == "QA"]
    qa[0]["fetchedAt"] = stamp(13)
    qa[1]["fetchedAt"] = stamp(49)
    qa[2]["sourceUrl"] = "javascript:alert(1)"
    qa[3]["provider"] = W.EVIL
    ctx, p = open_page(route("QA", "QAR"), data=d)
    board(p)
    check("older than 12h is marked stale", p.locator(f'[data-gulf-provider="{qa[0]["id"]}"] .gulf-stale').count() == 1)
    check("older than 48h is hidden", p.locator(f'[data-gulf-provider="{qa[1]["id"]}"]').count() == 0)
    check("unsafe link is dropped", p.locator(f'[data-gulf-provider="{qa[2]["id"]}"] a').count() == 0)
    check("provider names are rendered as text", p.locator("#gulf-board img").count() == 0 and not p.evaluate("window.__pwned"))
    ctx.close()

    d = fresh_data()
    for e in d["providers"]:
        e["fetchedAt"] = stamp(60)
    ctx, p = open_page(route("QA", "QAR"), data=d)
    text = board(p)
    check("all-expired board explains itself", "No recent provider rates" in text and p.locator(".gulf-row").count() == 0)
    ctx.close()

    ctx, p = open_page(route("QA", "QAR"), fail=True)
    p.wait_for_function("() => document.querySelector('#gulf-board').innerText.includes('could not be loaded')", timeout=10000)
    check("data load failure is handled", p.locator("#gulf-board").is_visible())
    ctx.close()

    check("no browser script errors", not errors, "; ".join(errors))
    br.close()
server.shutdown()
print(f"{sum(W.results)}/{len(W.results)} checks passed")
sys.exit(0 if all(W.results) else 1)
