#!/usr/bin/env python3
"""Offline browser tests for the global published-rate board and its fee handling."""
import copy, datetime as dt, functools, http.server, json, sys, threading
from urllib.parse import parse_qs, urlparse
import web_security_test as W
from playwright.sync_api import sync_playwright

CORS = {"Access-Control-Allow-Origin": "*"}
LABEL = "Published exchange rates · fees shown where the provider publishes them · not a live executable quote"
NO_FEE = "Fee not published, confirm with provider"
BASE_DATA = json.loads((W.SITE / "data" / "published-rates.json").read_text(encoding="utf-8"))
state = {"data": None, "fail": False}


def stamp(hours_ago=0):
    t = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours_ago)
    return t.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def fresh_data():
    d = copy.deepcopy(BASE_DATA)
    d["providers"] = [e for e in d["providers"] if e.get("rate")]
    for e in d["providers"]:
        e.update(status="ok", fetchedAt=stamp(1), publishedAt=None, rankable=True)
        if e.get("fee"):
            e["fee"]["fetchedAt"] = stamp(1)
    return d


def fee_bands(fixed, src="https://www.sharafexchange.ae/service-charges", lo=0, hi=None):
    return {"kind": "bands", "bands": [{"min": lo, "max": hi, "fixed": fixed}], "sourceUrl": src, "fetchedAt": stamp(1)}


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


def ids(p, sel=".gulf-row"):
    return p.locator(f"#gulf-board {sel}").evaluate_all("es => es.map(e => e.dataset.gulfProvider)")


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
        p.wait_for_selector("#gulf-board .gulf-ref", timeout=10000)
        return p.inner_text("#gulf-board")

    # Permanent AE -> IN 1,000 AED regression test.
    for width in (1440, 390):
        for theme in ("light", "dark"):
            tag = f"AE->IN {width}px {theme}"
            ctx, p = open_page("index.html?send=AE&receive=IN&amount=1000&sc=AED&tc=INR", width, theme)
            text = board(p)
            rows = [e for e in state["data"]["providers"] if e["country"] == "AE" and e["toCurrency"] == "INR"]
            check(f"{tag}: board shown with label", "Published provider rates" in text and LABEL in text and "AED → INR" in text.upper())
            check(f"{tag}: every AE->IN provider listed", sorted(ids(p)) == sorted(e["id"] for e in rows) and len(rows) > 0, str(ids(p)))
            check(f"{tag}: live Wise quote stays separate", p.locator("#best-offer").is_visible() and "Wise" in p.inner_text("#best-offer")
                  and p.locator("#results .gulf-row, #best-offer .gulf-row").count() == 0 and "Best" not in text)
            check(f"{tag}: market reference row", "reference rate" in p.inner_text("#gulf-ref") and "INR" in p.inner_text("#gulf-ref"))
            p.wait_for_timeout(200)
            bad = p.evaluate(CONTRAST)
            check(f"{tag}: readable contrast", not bad, "; ".join(bad))
            check(f"{tag}: no horizontal overflow", p.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0)
            ctx.close()

    # Fee ranking: a lower rate with a smaller fee outranks a higher rate with a big fee.
    d = fresh_data()
    rows = [e for e in d["providers"] if e["country"] == "AE" and e["toCurrency"] == "INR"]
    for e in rows:
        e["fee"] = None
    a, b, c = rows[0], rows[1], rows[2]
    ref = d["marketReference"]["rates"]["INR"] / d["marketReference"]["rates"]["AED"]
    a["rate"], b["rate"], c["rate"] = round(ref * 1.01, 4), round(ref * 0.99, 4), round(ref * 1.04, 4)
    a["fee"], b["fee"] = fee_bands(100), fee_bands(10)
    ctx, p = open_page(route("AE", "AED", "IN", "INR"), data=d)
    board(p)
    check("fee-verified rows ranked by payout after fees", ids(p, ".gulf-list-fee .gulf-row") == [b["id"], a["id"]], str(ids(p)))
    check("rows without fee come after fee-verified rows", ids(p)[:2] == [b["id"], a["id"]] and c["id"] in ids(p, ".gulf-list-nofee .gulf-row"))
    nofee = [e["rate"] for i in ids(p, ".gulf-list-nofee .gulf-row") for e in rows if e["id"] == i]
    check("rows without fee sorted by rate", nofee == sorted(nofee, reverse=True))
    check("separate group is labelled", "Without a verified fee" in p.inner_text(".gulf-group-nofee"))
    row = p.locator(f'[data-gulf-provider="{b["id"]}"]')
    rt = row.inner_text()
    check("fee and payout after fees shown", "Fee: 10.00 AED" in rt and "Recipient amount after fees" in rt
          and f"{990 * b['rate']:,.2f} INR" in rt, rt)
    check("fee source and fetch time shown", row.locator("a.gulf-fee-link").get_attribute("href") == b["fee"]["sourceUrl"]
          and "fetched" in row.locator(".gulf-fee-src").inner_text())
    ct = p.locator(f'[data-gulf-provider="{c["id"]}"]').inner_text()
    check("missing fee is stated", NO_FEE in ct and "Recipient amount before fees" in ct, ct)
    ctx.close()

    # Fees that do not cover the amount, are stale, informational or from an unknown host are not verified.
    d = fresh_data()
    rows = [e for e in d["providers"] if e["country"] == "AE" and e["toCurrency"] == "INR"]
    for e in rows:
        e["fee"] = None
    rows[0]["fee"] = fee_bands(5, lo=2000)
    rows[1]["fee"] = {**fee_bands(5), "fetchedAt": stamp(60)}
    rows[2]["fee"] = fee_bands(5, src="https://evil.example/fees")
    rows[3]["fee"] = {"kind": "info", "text": W.EVIL, "sourceUrl": "https://imeremit.com.np/service-charge/", "fetchedAt": stamp(1)}
    rows[4]["fee"] = {"kind": "samples", "samples": [{"amount": 500, "fee": 2}], "sourceUrl": "https://unitylink.com/", "fetchedAt": stamp(1)}
    ctx, p = open_page(route("AE", "AED", "IN", "INR"), data=d)
    board(p)
    check("unverifiable fees are never ranked as verified", p.locator(".gulf-list-fee").count() == 0)
    check("fee text is rendered as text", p.locator("#gulf-board img").count() == 0 and not p.evaluate("window.__pwned"))
    check("unknown fee host is not linked", p.locator(f'[data-gulf-provider="{rows[2]["id"]}"] a.gulf-fee-link').count() == 0)
    ctx.close()

    # A non-Gulf corridor.
    d = fresh_data()
    jp = [e for e in d["providers"] if e["country"] == "JP" and e["toCurrency"] == "NPR"]
    ctx, p = open_page(route("JP", "JPY", "NP", "NPR", 100000), 390, data=d)
    text = board(p)
    check("JP->NP board lists providers", sorted(ids(p)) == sorted(e["id"] for e in jp) and bool(jp), str(ids(p)))
    check("JP->NP uses the NRB reference", p.locator("#gulf-nrb").count() == 1)
    check("no-quote route points to the board", p.locator("#results .gulf-pointer").count() == 1
          and p.evaluate("() => document.querySelector('#results').nextElementSibling.id === 'gulf-board'"))
    ctx.close()

    # Country-specific destinations only appear for that country.
    d = fresh_data()
    base_e = next(e for e in d["providers"] if e["country"] == "GB")
    m = d["marketReference"]["rates"]
    m.setdefault("USD", 1)
    e = {**base_e, "id": "pinned", "toCurrency": "USD", "toCountry": "ZW", "rate": m["USD"] / m["GBP"], "fee": None}
    d["providers"] = [x for x in d["providers"] if not (x["country"] == "GB" and x["toCurrency"] == "USD")] + [e]
    ctx, p = open_page(route("GB", "GBP", "US", "USD"), data=d)
    check("country-pinned rate is not shown for another country", p.locator("#gulf-board").is_hidden())
    ctx.close()

    ctx, p = open_page(route("CA", "CAD", "IN", "INR"))
    check("uncovered source country hides board", p.locator("#gulf-board").is_hidden())
    ctx.close()

    ctx, p = open_page(route("AE", "AED", "IN", "INR"), fail=True)
    check("load failure on other corridors stays hidden", p.locator("#gulf-board").is_hidden())
    ctx.close()

    check("no browser script errors", not errors, "; ".join(errors))
    br.close()
server.shutdown()
print(f"{sum(W.results)}/{len(W.results)} checks passed")
sys.exit(0 if all(W.results) else 1)
