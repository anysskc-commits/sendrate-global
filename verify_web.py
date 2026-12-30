"""SendRate page smoke test (Playwright + Chrome).

Usage: python verify_web.py [BASE_URL]      e.g. python verify_web.py https://anysskc-commits.github.io/sendrate-global/
Chrome is auto-detected (CHROME_PATH, google-chrome, chromium, chromium-browser).
Checks NPR + INR home, Frankfurter request count on load, failure mode, and the info pages.
Exit code 0 = PASS.
"""
import asyncio, json
from playwright.async_api import async_playwright
import os, shutil, sys

def chrome_path():
    """CHROME_PATH env var, else the first Chrome/Chromium found on PATH or in common locations."""
    env = os.environ.get("CHROME_PATH")
    if env and os.path.exists(env):
        return env
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome"):
        p = shutil.which(name)
        if p:
            return p
    for p in ("/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser", "/snap/bin/chromium"):
        if os.path.exists(p):
            return p
    return None  # fall back to Playwright's bundled browser

def base_url():
    """Usage: python verify_*.py [BASE_URL]; defaults to the local preview server."""
    return (sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SENDRATE_BASE", "http://127.0.0.1:8765/")).rstrip("/") + "/"

BASE = base_url()
SHOT_DIR = os.environ.get("SENDRATE_SHOTS", "")
results = []

def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""))

def watch(page):
    errs = {"console": [], "page": [], "csp": [], "bad": []}
    def on_console(m):
        if m.type == "error":
            errs["console"].append(m.text)
            if "Content Security Policy" in m.text:
                errs["csp"].append(m.text)
    page.on("console", on_console)
    page.on("pageerror", lambda e: errs["page"].append(str(e)))
    page.on("response", lambda r: errs["bad"].append(f"{r.status} {r.url}") if r.status >= 400 and "frankfurter" not in r.url else None)
    return errs

async def run(browser, mode, block=False):
    ctx = await browser.new_context(viewport={"width": 420, "height": 900}, device_scale_factor=2)
    page = await ctx.new_page()
    errs = watch(page)
    frank = []
    page.on("request", lambda r: frank.append(r.url) if "api.frankfurter.dev" in r.url else None)
    if block:
        await page.route("https://api.frankfurter.dev/**", lambda route: route.abort())
    await page.goto(BASE + "nepal-india.html" + ("?to=INR" if mode == "INR" else ""), wait_until="networkidle")
    await page.wait_for_timeout(2500)
    latest = [u for u in frank if "from=" not in u]
    info = await page.evaluate("""() => ({
      text: document.body.innerText,
      quotes: document.querySelectorAll('#compare .quote').length,
      delivery: [...document.querySelectorAll('#compare .quote-details dt')].filter(d => d.textContent === 'Delivery method').length,
      deliveryValues: [...document.querySelectorAll('#compare .quote-details dt')].filter(d => d.textContent === 'Delivery method').map(d => (d.nextElementSibling?.textContent || '').trim()),
      corridors: document.querySelectorAll('.corridor-links a, #popular-corridors a').length,
      providers: [...document.querySelectorAll('#providers .provider h3')].map(e => e.textContent),
      taptapCompare: [...document.querySelectorAll('#compare [data-taptap-comparison]')].map(e => e.innerText),
      taptapDir: [...document.querySelectorAll('#providers .provider')].map(e => e.innerText).filter(x => /Taptap/i.test(x)),
      broken: [...document.images].filter(i => i.complete && i.naturalWidth === 0 && !i.classList.contains('provider-logo')).length,
      overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
      sendFromHidden: !document.getElementById('send-from') || document.getElementById('send-from').hidden,
      nrbHidden: document.getElementById('nrb-card').hidden,
      tableRows: document.querySelectorAll('#rates-body tr').length,
      tableUnavailable: document.querySelectorAll('#rates-body .unavailable-cell').length
    })""")
    if SHOT_DIR and not block:
        await page.screenshot(path=os.path.join(SHOT_DIR, f"verify_web_{mode}.png"), full_page=True)
    await ctx.close()
    return dict(mode=mode, errs=errs, frank=frank, latest=latest, **info)

async def main():
    async with async_playwright() as p:
        exe = chrome_path()
        browser = await p.chromium.launch(**({"executable_path": exe} if exe else {}), args=["--no-sandbox"])
        print("Chrome:", exe or "playwright bundled", "| base:", BASE)
        for mode in ("NPR", "INR"):
            r = await run(browser, mode)
            check(f"{mode}: no console errors", not r["errs"]["console"], "; ".join(r["errs"]["console"])[:300])
            check(f"{mode}: no page errors", not r["errs"]["page"], "; ".join(r["errs"]["page"])[:300])
            check(f"{mode}: no CSP violations", not r["errs"]["csp"])
            check(f"{mode}: no HTTP >= 400", not r["errs"]["bad"], "; ".join(r["errs"]["bad"])[:300])
            check(f"{mode}: latest-rate Frankfurter requests on load <= 21 (was 42)", len(r["latest"]) <= 21 and len(r["latest"]) >= 1,
                  f"latest={len(r['latest'])}, total frankfurter={len(r['frank'])}")
            other = "INR" if mode == "NPR" else "NPR"
            check(f"{mode}: other destination ({other}) not requested on load",
                  not any(f"quotes={other}" in u for u in r["latest"]), "")
            check(f"{mode}: 21 corridor rows in table", r["tableRows"] == 21 and r["tableUnavailable"] == 0,
                  f"rows={r['tableRows']} unavailable={r['tableUnavailable']}")
            check(f"{mode}: live quote cards rendered", r["quotes"] > 0, f"quotes={r['quotes']}")
            check(f"{mode}: Delivery method shown honestly (disclosed or Not disclosed)",
                  r["delivery"] > 0 and all(bool(v) for v in r["deliveryValues"]),
                  f"delivery={r['delivery']} values={r['deliveryValues'][:6]}")
            check(f"{mode}: Sending-from selector hidden for USD", r["sendFromHidden"])
            check(f"{mode}: no broken images", r["broken"] == 0, f"broken={r['broken']}")
            check(f"{mode}: no horizontal overflow", not r["overflow"])
            check(f"{mode}: Instarem not shown", "Instarem" not in r["text"])
            if mode == "NPR":
                check("NPR: NRB card visible", not r["nrbHidden"])
                tt = r["taptapCompare"]
                check("NPR: TapTap Send in main comparison with Live rate in app badge and checked Dec 2026 note",
                      len(tt) == 1 and "Live rate in app" in tt[0] and "checked Dec 2026" in tt[0] and "#1" not in tt[0],
                      (tt[0][:240] if tt else "missing"))
                check("NPR: TapTap Send not duplicated under Other popular providers",
                      not r["taptapDir"], str(r["taptapDir"]))
            else:
                check("INR: NRB card hidden", r["nrbHidden"])
                tt = r["taptapCompare"]
                check("INR: TapTap Send in main comparison with app-checked fee (no hardcoded fee) and no rank",
                      len(tt) == 1 and "Live rate in app" in tt[0] and "Check in the Taptap Send app" in tt[0] and "#1" not in tt[0],
                      (tt[0][:240] if tt else "missing"))
                check("INR: TapTap Send not duplicated in provider directory",
                      not any("Taptap" in x for x in r["providers"]), str(r["providers"]))
        fail = await run(browser, "NPR", block=True)
        check("failure mode: unavailable message + Retry shown", "Live rate temporarily unavailable" in fail["text"] and "Retry" in fail["text"])
        check("failure mode: no page errors", not fail["errs"]["page"])

        pages = {}
        for pg in ["index.html", "alerts.html", "convert.html", "about.html", "privacy.html", "disclosure.html", "methodology.html",
                   "usd-to-npr.html", "eur-to-npr.html", "eur-to-inr.html", "sgd-to-inr.html"]:
            ctx = await browser.new_context()
            page = await ctx.new_page()
            errs = watch(page)
            resp = await page.goto(BASE + pg, wait_until="networkidle")
            await page.wait_for_timeout(1200)
            meta = await page.evaluate("""() => ({
              csp: !!document.querySelector('meta[http-equiv="Content-Security-Policy"]'),
              ref: !!document.querySelector('meta[name="referrer"]'),
              h1: (document.querySelector('h1') || {}).textContent || ''
            })""")
            pages[pg] = (resp.status, errs, meta)
            await ctx.close()
        for pg, (status, errs, meta) in pages.items():
            check(f"{pg}: 200, CSP + referrer meta, no errors",
                  status == 200 and meta["csp"] and meta["ref"] and not errs["console"] and not errs["page"],
                  f"status={status} h1={meta['h1']!r} errors={errs['console'] + errs['page']}")
        ctx = await browser.new_context()
        page = await ctx.new_page()
        await page.goto(BASE + "privacy.html")
        ptxt = await page.evaluate("document.body.innerText")
        for needle in ["Telegram user ID", "Chat ID", "username", "target rate", "/deletedata"]:
            check(f"privacy.html mentions {needle}", needle in ptxt)
        await page.goto(BASE + "methodology.html")
        mtxt = await page.evaluate("document.body.innerText")
        check("methodology.html: no 'public Comparison API' claim", "public Comparison API" not in mtxt)
        check("methodology.html: describes Sending from selector", "Sending from" in mtxt)
        sm = await page.request.get(BASE + "sitemap.xml")
        sm_count = (await sm.text()).count("<loc>") if sm.ok else 0
        check("sitemap.xml lists all 44 site URLs", sm.ok and sm_count == 44, f"found={sm_count}")
        await ctx.close()
        await browser.close()
    failed = [r for r in results if not r[1]]
    print(f"\nverify_web.py: {len(results) - len(failed)}/{len(results)} checks passed — {'PASS' if not failed else 'FAIL'}")
    sys.exit(0 if not failed else 1)

asyncio.run(main())
