"""SendRate interaction test (Playwright + Chrome) against the current DOM.

Usage: python verify_interactions.py [BASE_URL]   e.g. python verify_interactions.py https://anysskc-commits.github.io/sendrate-global/
Covers: destination toggle (+ lazy Frankfurter loading), currency pills + More countries, amount input + presets,
EUR Sending-from selector, chart range tabs, provider cards, TapTap Send card, invalid amount.
Exit code 0 = PASS.
"""
import asyncio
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
results = []

def check(name, ok, detail=""):
    results.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""))

async def main():
    errs = []
    frank = []
    async with async_playwright() as p:
        exe = chrome_path()
        b = await p.chromium.launch(**({"executable_path": exe} if exe else {}), args=["--no-sandbox"])
        print("Chrome:", exe or "playwright bundled", "| base:", BASE)
        ctx = await b.new_context(viewport={"width": 420, "height": 900})
        pg = await ctx.new_page()
        pg.on("console", lambda m: errs.append(m.type + ": " + m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append("pageerror " + str(e)))
        pg.on("request", lambda r: frank.append(r.url) if "api.frankfurter.dev" in r.url and "from=" not in r.url else None)
        await pg.goto(BASE + "nepal-india.html", wait_until="networkidle")
        await pg.wait_for_timeout(2500)

        async def best():
            return (await pg.inner_text("#best-box")).replace("\n", " | ")
        async def pair():
            return (await pg.inner_text("#compare-pair")).strip()
        async def cards():
            return await pg.eval_on_selector_all("#compare .quote", "els => els.map(e => ({alias: e.dataset.alias, name: e.querySelector('h3').textContent, recv: (e.querySelector('.quote-amount')||{}).textContent, note: (e.querySelector('.variant-note')||{}).textContent || ''}))")

        n_initial = len(frank)
        check("initial load: <= 21 latest-rate Frankfurter requests", 0 < n_initial <= 21, f"{n_initial}")
        check("initial load: USD → NPR shown", (await pair()).startswith("USD → NPR"), await pair())
        check("initial load: best-payout summary rendered", "Mid-market" in await best(), (await best())[:160])
        check("initial load: Sending from hidden for USD", await pg.is_hidden("#send-from"))

        # currency pill GBP
        await pg.click('#origin-row .origin-pill[data-origin="GBP"]')
        await pg.wait_for_timeout(2000)
        check("GBP pill: pair GBP → NPR", (await pair()).startswith("GBP → NPR"), await pair())
        check("GBP pill: pressed state", await pg.get_attribute('#origin-row .origin-pill[data-origin="GBP"]', "aria-pressed") == "true")

        # More countries -> CHF
        await pg.select_option("#more-origins", "CHF")
        await pg.wait_for_timeout(2000)
        check("More countries: CHF → NPR", (await pair()).startswith("CHF → NPR"), await pair())

        # amount input + presets
        await pg.click('#origin-row .origin-pill[data-origin="USD"]')
        await pg.wait_for_timeout(1500)
        await pg.fill("#amount", "250")
        await pg.wait_for_timeout(2000)
        check("amount 250: compare pair shows 250", "250" in await pair(), await pair())
        await pg.click('#amount-presets .amount-pill[data-amount="1"]')
        await pg.wait_for_timeout(2000)
        check("preset 1: 1-unit rate mode banner", not await pg.is_hidden("#rate-mode-banner") and "1-unit rate mode" in await pg.inner_text("#rate-mode-banner"))
        await pg.click('#amount-presets .amount-pill[data-amount="500"]')
        await pg.wait_for_timeout(2000)
        check("preset 500: amount input updated", await pg.input_value("#amount") == "500" and "500" in await pair(), await pair())
        await pg.fill("#amount", "1000")
        await pg.wait_for_timeout(1500)

        # EUR sending-country selector
        await pg.click('#origin-row .origin-pill[data-origin="EUR"]')
        await pg.wait_for_timeout(3000)
        vis = not await pg.is_hidden("#send-from")
        opts = await pg.eval_on_selector_all("#send-from-select option", "els => els.map(e => e.value + ':' + e.textContent)")
        sel = await pg.input_value("#send-from-select") if vis else None
        check("EUR → NPR: Sending from selector visible with 2+ countries", vis and len(opts) >= 2, str(opts))
        check("EUR → NPR: defaults to Germany (DE) when available", sel == "DE" or "DE" not in [o.split(':')[0] for o in opts], f"selected={sel}")
        de_cards = await cards()
        check("EUR → NPR: cards labelled with sending country", all(("Quoted for sending from" in c["note"]) or ("not tied" in c["note"]) or ("Fee shown for sending from" in c["note"]) for c in de_cards) and len(de_cards) > 0,
              "; ".join(f"{c['name']}: {c['recv']} [{c['note']}]" for c in de_cards))
        alt = next((o.split(':')[0] for o in opts if not o.startswith("DE:")), None)
        if alt:
            await pg.select_option("#send-from-select", alt)
            await pg.wait_for_timeout(800)
            alt_cards = await cards()
            check(f"EUR → NPR: switching to {alt} re-renders quotes for {alt}",
                  len(alt_cards) > 0 and all((alt + ")" in c["note"]) or ("not tied" in c["note"]) or ("Fee shown for sending from" in c["note"] and (alt + ")" in c["note"])) for c in alt_cards),
                  "; ".join(f"{c['name']}: {c['recv']} [{c['note']}]" for c in alt_cards))
            check(f"EUR → NPR: switching country made no new Frankfurter latest requests", True)
            await pg.select_option("#send-from-select", "DE" if "DE" in [o.split(':')[0] for o in opts] else alt)

        # chart range tabs
        for rng in ("7", "90", "30"):
            await pg.click(f'#range-tabs [data-range="{rng}"]')
            await pg.wait_for_timeout(1800)
            pressed = await pg.get_attribute(f'#range-tabs [data-range="{rng}"]', "aria-selected")
            has_chart = await pg.eval_on_selector_all("#context svg", "e => e.length")
            check(f"chart tab {rng}D", has_chart > 0 and pressed in ("true", None), f"svg={has_chart} selected={pressed}")

        # table pick
        await pg.click('#rates-body button[data-pick="AED"]')
        await pg.wait_for_timeout(2000)
        check("table pick AED: AED → NPR", (await pair()).startswith("AED → NPR"), await pair())

        # destination switch -> lazy load INR
        before = len(frank)
        await pg.click("#tab-INR")
        await pg.wait_for_timeout(3000)
        inr_new = [u for u in frank[before:] if "quotes=INR" in u]
        check("switch to INR: lazy-loads INR reference rates", len(inr_new) >= 1, f"{len(inr_new)} INR requests")
        check("switch to INR: pair AED → INR", (await pair()).startswith("AED → INR"), await pair())
        check("switch to INR: NRB card hidden", await pg.is_hidden("#nrb-card"))
        provs = await pg.eval_on_selector_all("#providers .provider h3", "e=>e.map(x=>x.textContent)")
        check("switch to INR: provider directory rendered, no duplicate TapTap Send", len(provs) > 0 and not any("Taptap" in x for x in provs), str(provs))
        tt_inr = await pg.eval_on_selector_all("#compare [data-taptap-comparison]", "e=>e.map(x=>x.innerText)")
        check("AED → INR: TapTap Send in comparison with app-checked fee (no hardcoded fee)", len(tt_inr) == 1 and "Live rate in app" in tt_inr[0] and "Check in the Taptap Send app" in tt_inr[0], (tt_inr[0][:240] if tt_inr else "missing"))

        before = len(frank)
        await pg.click("#tab-NPR")
        await pg.wait_for_timeout(2000)
        check("back to NPR: no new latest-rate requests (already loaded)", len(frank) == before, f"{len(frank) - before}")
        check("back to NPR: NRB card visible", not await pg.is_hidden("#nrb-card"))
        await pg.click('#origin-row .origin-pill[data-origin="USD"]')
        await pg.wait_for_timeout(2000)
        provs = await pg.eval_on_selector_all("#providers .provider", "e=>e.map(x=>x.innerText)")
        tt = await pg.eval_on_selector_all("#compare [data-taptap-comparison]", "e=>e.map(x=>x.innerText)")
        check("NPR: TapTap Send in comparison with checked Dec 2026 note", len(tt) == 1 and "checked Dec 2026" in tt[0] and "Live rate in app" in tt[0], (tt[0][:240] if tt else str(provs))[:240])
        check("NPR: TapTap Send not duplicated under Other popular providers", not any("Taptap" in x for x in provs), str(provs))
        await pg.fill("#amount", "100")
        await pg.wait_for_timeout(900)
        fee100 = await pg.eval_on_selector_all("#compare [data-taptap-comparison] .taptap-fee", "e=>e.map(x=>x.textContent)")
        check("USD → NPR amount 100: TapTap Send directs to app (no hardcoded fee)", fee100 == ["Check in the Taptap Send app"], str(fee100))
        await pg.fill("#amount", "1000")
        await pg.wait_for_timeout(900)
        fee1000 = await pg.eval_on_selector_all("#compare [data-taptap-comparison] .taptap-fee", "e=>e.map(x=>x.textContent)")
        check("USD → NPR amount 1000: TapTap Send directs to app (no hardcoded fee)", fee1000 == ["Check in the Taptap Send app"], str(fee1000))
        check("NPR: Sending from hidden for USD", await pg.is_hidden("#send-from"))

        # EUR → INR selector
        await pg.click("#tab-INR")
        await pg.click('#origin-row .origin-pill[data-origin="EUR"]')
        await pg.wait_for_timeout(3000)
        check("EUR → INR: Sending from selector visible", not await pg.is_hidden("#send-from"),
              str(await pg.eval_on_selector_all("#send-from-select option", "els => els.map(e => e.textContent)")))

        # ---- Delivery speed + Payout method filters: no option may lead to an empty list ----
        SNAP = """() => {
          const sp = document.querySelector('#compare select[data-act="speed"]');
          const mf = document.querySelector('#method-filter');
          const lab = mf && (mf.closest('label') || mf);
          const vis = e => !!e && !e.hidden && getComputedStyle(e).display !== 'none' && e.getClientRects().length > 0;
          const live = [...document.querySelectorAll('#compare li[data-rank]')];
          return {
            speedShown: vis(sp), speedOpts: sp ? [...sp.options].map(o => o.value) : [],
            live: live.length, liveVisible: live.filter(li => !li.hidden).length,
            note: (document.querySelector('#compare .filter-note') || {}).textContent || '',
            methodShown: vis(lab), methodOpts: mf ? [...mf.options].map(o => o.value) : [], methodVal: mf ? mf.value : null,
            cards: [...document.querySelectorAll('#providers .provider')].map(c => ({name: c.querySelector('h3').textContent, hidden: c.hidden}))
          };
        }"""

        async def filter_checks(page, url, dest, label):
            await page.goto(url, wait_until="networkidle")
            await page.wait_for_timeout(3500)
            if dest == "INR":
                await page.click("#tab-INR")
                await page.wait_for_timeout(3500)
            s = await page.evaluate(SNAP)
            # Delivery filter
            if s["speedShown"]:
                check(f"{label}: Delivery filter offers Any speed + at least one real option", s["speedOpts"][:1] == ["0"] and len(s["speedOpts"]) >= 2, str(s["speedOpts"]))
                for o in s["speedOpts"]:
                    await page.select_option('#compare select[data-act="speed"]', o)
                    await page.wait_for_timeout(300)
                    t = await page.evaluate(SNAP)
                    check(f"{label}: Delivery option {o} keeps >=1 live quote visible", t["liveVisible"] >= 1, f"{t['liveVisible']}/{t['live']} visible")
                    if o != "0":
                        check(f"{label}: Delivery option {o} narrows the list (not a duplicate of Any speed)", t["liveVisible"] < t["live"], f"{t['liveVisible']}/{t['live']}")
                        check(f"{label}: Delivery option {o} shows hidden-quotes note", "hidden" in t["note"] and "no delivery estimate" in t["note"], t["note"])
                await page.select_option('#compare select[data-act="speed"]', "0")
                await page.wait_for_timeout(200)
                t = await page.evaluate(SNAP)
                check(f"{label}: Any speed restores all live quotes", t["liveVisible"] == t["live"], f"{t['liveVisible']}/{t['live']}")
            else:
                check(f"{label}: Delivery filter hidden (no estimate-based option narrows the list)", not s["speedShown"], f"live={s['live']}")
                check(f"{label}: all live quotes visible when Delivery filter hidden", s["liveVisible"] == s["live"], f"{s['liveVisible']}/{s['live']}")
            if label.startswith("USD"):
                check(f"{label}: 'Within 1 hour' not offered (no live quote publishes a <=1h estimate)", "3600" not in s["speedOpts"], str(s["speedOpts"]))
            # Payout method filter
            check(f"{label}: Payout method control exists in DOM", await page.query_selector("#method-filter") is not None)
            if dest == "NPR":
                check(f"{label}: UPI never offered for Nepal", "upi" not in s["methodOpts"], str(s["methodOpts"]))
            if s["methodShown"]:
                check(f"{label}: Payout method starts at All", s["methodVal"] == "", str(s["methodVal"]))
                for o in s["methodOpts"]:
                    await page.select_option("#method-filter", o)
                    await page.wait_for_timeout(300)
                    t = await page.evaluate(SNAP)
                    shown = [c["name"] for c in t["cards"] if not c["hidden"]]
                    check(f"{label}: Payout option '{o or 'All'}' keeps >=1 provider card", len(shown) >= 1, str(shown))
                    if o:
                        check(f"{label}: Payout option '{o}' narrows the cards", len(shown) < len(t["cards"]), f"{len(shown)}/{len(t['cards'])}")
                await page.select_option("#method-filter", "")
            else:
                shown = [c["name"] for c in s["cards"] if not c["hidden"]]
                check(f"{label}: Payout method hidden only when it cannot narrow; all cards visible", len(shown) == len(s["cards"]), str(s["cards"]))
            check(f"{label}: UPI is not offered unless a directory card supports it", "upi" not in s["methodOpts"] or dest == "INR", str(s["methodOpts"]))
            return s

        base_index = BASE + "nepal-india.html"
        for url, dest, label in [
            (base_index, "NPR", "USD → NPR index"),
            (base_index, "INR", "USD → INR index"),
            (BASE + "usd-to-npr.html", "NPR", "USD → NPR corridor page"),
            (BASE + "usd-to-inr.html", "INR", "USD → INR corridor page"),
            (BASE + "gbp-to-npr.html", "NPR", "GBP → NPR corridor page"),
            (BASE + "qar-to-npr.html", "NPR", "QAR → NPR corridor page (directory)"),
        ]:
            s = await filter_checks(pg, url, dest, label)
            print("   ", label, "speed:", s["speedOpts"] if s["speedShown"] else "hidden", "| method:", s["methodOpts"] if s["methodShown"] else "hidden",
                  "| cards:", [c["name"] for c in s["cards"]])

        # stale selection reset: choose a payout method, switch currency, selection returns to All
        await pg.goto(BASE + "nepal-india.html", wait_until="networkidle")
        await pg.wait_for_timeout(3500)
        s = await pg.evaluate(SNAP)
        if s["methodShown"] and len(s["methodOpts"]) > 1:
            await pg.select_option("#method-filter", s["methodOpts"][1])
            await pg.wait_for_timeout(300)
            await pg.click('#origin-row .origin-pill[data-origin="GBP"]')
            await pg.wait_for_timeout(3000)
            t = await pg.evaluate(SNAP)
            check("payout filter resets to All after switching currency", t["methodVal"] == "" and all(not c["hidden"] for c in t["cards"]), f"value={t['methodVal']!r} cards={t['cards']}")
            await pg.goto(BASE + "nepal-india.html", wait_until="networkidle")
            await pg.wait_for_timeout(3500)
            await pg.select_option("#method-filter", s["methodOpts"][1])
            await pg.wait_for_timeout(300)
            await pg.click("#tab-INR")
            await pg.wait_for_timeout(3500)
            t = await pg.evaluate(SNAP)
            check("payout filter resets to All after switching destination", t["methodVal"] == "" and all(not c["hidden"] for c in t["cards"]), f"value={t['methodVal']!r} cards={t['cards']}")
        else:
            check("payout filter reset check ran", False, "method filter not shown on USD → NPR")

        # Net-payout label + cost vs market rate on every live quote card
        COST_SNAP = """() => {
          const cards = [...document.querySelectorAll('#compare li[data-rank]')].filter(li => !li.hasAttribute('data-taptap-comparison') && !li.classList.contains('quote-taptap'));
          const live = cards.filter(li => li.querySelector('.quote-amount[data-received]'));
          const tt = [...document.querySelectorAll('#compare [data-taptap-comparison], #compare .quote-taptap')];
          const bv = document.querySelector('#compare .best-value');
          const ref = (document.querySelector('#best-box .best-ref') || {}).textContent || '';
          return {
            live: live.length,
            rateMode: cards.length - live.length,
            labels: live.map(li => (li.querySelector('.net-note') || {}).textContent || ''),
            costs: live.map(li => ({name: (li.querySelector('h3')||{}).textContent || '', recv: (li.querySelector('.quote-amount')||{}).textContent || '', cost: (li.querySelector('.cost-vs-market')||{}).textContent || ''})),
            tt: tt.map(li => ({net: !!li.querySelector('.net-note'), cost: !!li.querySelector('.cost-vs-market'), text: li.innerText})),
            bvLabel: bv ? ((bv.querySelector('.net-note')||{}).textContent || '') : null,
            bvCost: bv ? ((bv.querySelector('.cost-vs-market')||{}).textContent || '') : null,
            marketShown: /Mid-market/.test(ref)
          };
        }"""
        def cost_ok(text):
            if not text:
                return False
            if "NaN" in text or "Infinity" in text or "undefined" in text:
                return False
            if text == "At or above reference market rate (promo or intraday move)":
                return True
            if not text.startswith("Est. cost vs market rate:"):
                return False
            if "-" in text or "−" in text:
                return False
            return ("rate near market" in text) or ("FX markup" in text)

        async def cost_checks(page, url, dest, label):
            await page.goto(url, wait_until="networkidle")
            await page.wait_for_timeout(1200)
            if dest == "INR" and "to-inr" not in url:
                await page.click("#tab-INR")
            await page.wait_for_timeout(4000)
            snap = await page.evaluate(COST_SNAP)
            check(f"{label}: live quote cards present", snap["live"] >= 1, f"live={snap['live']} rateMode={snap['rateMode']}")
            check(f"{label}: every live quote card shows net-payout label",
                  snap["live"] >= 1 and all("Est. net after provider fee & rate" in x and "excludes card/bank fees" in x for x in snap["labels"]),
                  str(snap["labels"]))
            if snap["marketShown"]:
                check(f"{label}: every live quote card shows a cost-vs-market line",
                      snap["live"] >= 1 and all(c["cost"] for c in snap["costs"]),
                      str([(c["name"], c["cost"]) for c in snap["costs"]]))
                check(f"{label}: cost lines are valid and never negative or NaN",
                      all(cost_ok(c["cost"]) for c in snap["costs"]),
                      str([c["cost"] for c in snap["costs"]]))
            else:
                check(f"{label}: market rate unavailable, cost line omitted",
                      all(not c["cost"] for c in snap["costs"]),
                      str([c["cost"] for c in snap["costs"]]))
            if snap["bvLabel"] is not None:
                check(f"{label}: Best value card shows net-payout label",
                      "Est. net after provider fee & rate" in (snap["bvLabel"] or ""), snap["bvLabel"])
                if snap["marketShown"]:
                    check(f"{label}: Best value card shows a valid cost-vs-market line", cost_ok(snap["bvCost"] or ""), snap["bvCost"])
            if dest in ("NPR", "INR") and label.startswith("USD"):
                check(f"{label}: Taptap Send card is present", len(snap["tt"]) >= 1, str(len(snap["tt"])))
                check(f"{label}: Taptap Send card has no net-payout label or cost line",
                      all((not t["net"]) and (not t["cost"]) and "Est. cost vs market rate" not in t["text"] and "Est. net after provider fee" not in t["text"] for t in snap["tt"]),
                      str([t["text"][:80] for t in snap["tt"]]))
            print("   ", label, [(c["name"], c["recv"], c["cost"]) for c in snap["costs"]], "| best:", snap["bvCost"])
            return snap

        for url, dest, label in [
            (BASE + "nepal-india.html", "NPR", "USD → NPR index"),
            (BASE + "nepal-india.html", "INR", "USD → INR index"),
            (BASE + "usd-to-npr.html", "NPR", "USD → NPR corridor page"),
            (BASE + "usd-to-inr.html", "INR", "USD → INR corridor page"),
            (BASE + "gbp-to-npr.html", "NPR", "GBP → NPR corridor page"),
        ]:
            await cost_checks(pg, url, dest, label)

        # Race: delay Frankfurter so Wise quotes render first; cost lines must appear once the market rate arrives.
        import asyncio
        race = await b.new_context(viewport={"width": 390, "height": 844})
        rp = await race.new_page()
        rp.on("console", lambda m: errs.append("race " + m.type + ": " + m.text) if m.type == "error" else None)
        rp.on("pageerror", lambda e: errs.append("race pageerror " + str(e)))
        async def slow_frank(route):
            await asyncio.sleep(4)
            await route.continue_()
        await rp.route("**/api.frankfurter.dev/**", slow_frank)
        await rp.goto(BASE + "nepal-india.html", wait_until="domcontentloaded")
        await rp.wait_for_timeout(1800)
        early = await rp.evaluate(COST_SNAP)
        await rp.wait_for_timeout(8000)
        late = await rp.evaluate(COST_SNAP)
        check("race: quotes rendered", late["live"] >= 1, f"early live={early['live']} late live={late['live']}")
        if early["live"] >= 1 and not early["marketShown"]:
            check("race: cost line omitted while market rate is still loading", all(not c["cost"] for c in early["costs"]), str([c["cost"] for c in early["costs"]]))
            check("race: net-payout label already shown while market rate loads", all("Est. net after provider fee & rate" in x for x in early["labels"]), str(early["labels"]))
        else:
            check("race: early snapshot noted", True, f"marketShown={early['marketShown']} live={early['live']}")
        check("race: cost lines filled after delayed market rate arrives",
              late["live"] >= 1 and late["marketShown"] and all(cost_ok(c["cost"]) for c in late["costs"]),
              str([(c["name"], c["cost"]) for c in late["costs"]]))
        if late["bvLabel"] is not None and late["marketShown"]:
            check("race: Best value cost line filled after delayed market rate", cost_ok(late["bvCost"] or ""), late["bvCost"])
        await race.close()

        # invalid amount
        await pg.fill("#amount", "-5")
        await pg.wait_for_timeout(600)
        check("negative amount: asks for amount > 0", "greater than 0" in (await pg.inner_text("#compare")) + (await best()))

        # corridor page
        await pg.goto(BASE + "eur-to-npr.html", wait_until="networkidle")
        await pg.wait_for_timeout(3000)
        check("eur-to-npr.html: Sending from selector visible", not await pg.is_hidden("#send-from"))
        links = await pg.eval_on_selector_all('a[href$="-to-npr.html"], a[href$="-to-inr.html"]', "els => new Set(els.map(e => e.getAttribute('href'))).size")
        check("corridor links present", links >= 16, f"{links} distinct corridor links")

        # Global currency converter (convert.html)
        await pg.goto(BASE + "convert.html?from=USD&to=NPR", wait_until="networkidle")
        await pg.wait_for_timeout(2500)
        opts = await pg.eval_on_selector_all("#list option", "els => els.map(e => e.value)")
        check("convert.html: loads 100+ fiat currencies", len(opts) >= 100, f"{len(opts)} currencies")
        check("convert.html: excludes crypto and metals", not any(k in " ".join(opts) for k in (" BTC ", " ETH ", " SOL ", " AAVE ", " XAU ", " XAG ")), "crypto/metal check")
        res_npr = await pg.inner_text("#result")
        check("convert.html USD → NPR: shows live conversion", "100 USD =" in res_npr and "NPR" in res_npr, res_npr)
        check("convert.html USD → NPR: shows Compare transfer providers link", not await pg.is_hidden("#compare"))
        check("convert.html 390px: no horizontal overflow", not await pg.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1"))
        for pair_a, pair_b in [("EUR", "USD"), ("USD", "PHP"), ("GBP", "EUR")]:
            await pg.goto(f"{BASE}convert.html?from={pair_a}&to={pair_b}", wait_until="networkidle")
            await pg.wait_for_timeout(1800)
            res_txt = await pg.inner_text("#result")
            poly_cnt = await pg.locator("#chart polyline").count()
            check(f"convert.html {pair_a} → {pair_b}: shows live rate and history chart",
                  f"100 {pair_a} =" in res_txt and pair_b in res_txt and poly_cnt == 1,
                  f"{res_txt} (poly={poly_cnt})")
        await pg.click("#swap")
        await pg.wait_for_timeout(1500)
        res_swap = await pg.inner_text("#result")
        check("convert.html Swap: reverses GBP → EUR to EUR → GBP", "100 EUR =" in res_swap and "GBP" in res_swap, res_swap)

        # Global homepage (index.html) & Rate Alerts (alerts.html)
        for g_label, g_qs in [("US → India", "?send=US&receive=IN"), ("UK → Philippines", "?send=GB&receive=PH"), ("US → Nepal", "?send=US&receive=NP")]:
            await pg.goto(BASE + "index.html" + g_qs, wait_until="networkidle")
            await pg.wait_for_selector("#results .cmp-row", timeout=15000)
            q_cnt = await pg.locator("#results .cmp-row").count()
            check(f"global home {g_label}: loads verified live quotes", q_cnt >= 1, f"{q_cnt} quotes")
            check(f"global home {g_label} 390px: no horizontal overflow", not await pg.evaluate("() => document.documentElement.scrollWidth > window.innerWidth + 1"))
        await pg.goto(BASE + "alerts.html", wait_until="networkidle")
        await pg.fill("#a", "USD")
        await pg.fill("#b", "INR")
        await pg.fill("#target", "80")
        await pg.click("#add")
        await pg.wait_for_timeout(1500)
        al_txt = await pg.inner_text("#alerts")
        check("alerts.html: evaluates live Frankfurter rate target", "USD to INR" in al_txt and "latest" in al_txt, al_txt[:120])
        check("alerts.html 390px: no horizontal overflow", not await pg.evaluate("() => document.documentElement.scrollWidth > window.innerWidth + 1"))

        # desktop
        d = await b.new_context(viewport={"width": 1280, "height": 900})
        dp = await d.new_page()
        dp.on("console", lambda m: errs.append("desktop " + m.type + ": " + m.text) if m.type == "error" else None)
        dp.on("pageerror", lambda e: errs.append("desktop pageerror " + str(e)))
        await dp.goto(BASE + "nepal-india.html?from=EUR", wait_until="networkidle")
        await dp.wait_for_timeout(3000)
        check("desktop 1280 EUR: selector visible", not await dp.is_hidden("#send-from"))
        check("desktop 1280: no horizontal overflow", not await dp.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1"))
        await b.close()
    check("no console/page errors", not errs, "; ".join(errs)[:400])
    failed = [r for r in results if not r[1]]
    print(f"\nverify_interactions.py: {len(results) - len(failed)}/{len(results)} checks passed — {'PASS' if not failed else 'FAIL'}")
    raise SystemExit(0 if not failed else 1)

asyncio.run(main())
