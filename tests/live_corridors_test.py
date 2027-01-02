"""Real quotes on the deployed site, checked against the exact feed answer each page received.

For every route this works out the ranking separately from the site's own code, then compares
provider order, payout, fee and rate with what a visitor sees. Nothing is simulated.

  python tests/live_corridors_test.py [--base-url URL] [--output FILE]

A route with no quotes passes only if the page says so. A feed that does not answer is reported
as "not verified", never as a pass. The run fails if fewer than 80% of checks could be verified.
"""
import argparse, json, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse
from playwright.sync_api import sync_playwright

# send country, currency, receive country, currency, amount
ROUTES = [
    ("US", "USD", "NP", "NPR", 1000), ("US", "USD", "IN", "INR", 1000), ("US", "USD", "PH", "PHP", 500),
    ("US", "USD", "MX", "MXN", 300), ("GB", "GBP", "NP", "NPR", 1000), ("GB", "GBP", "IN", "INR", 1000),
    ("GB", "GBP", "PK", "PKR", 500), ("GB", "GBP", "NG", "NGN", 200), ("AU", "AUD", "NP", "NPR", 1000),
    ("AU", "AUD", "IN", "INR", 1000), ("CA", "CAD", "NP", "NPR", 1000), ("CA", "CAD", "PH", "PHP", 1000),
    ("DE", "EUR", "NP", "NPR", 1000), ("DE", "EUR", "IN", "INR", 1000), ("FR", "EUR", "MA", "MAD", 500),
    ("ES", "EUR", "GB", "GBP", 1000), ("SG", "SGD", "IN", "INR", 1000), ("JP", "JPY", "NP", "NPR", 100000),
    ("AE", "AED", "NP", "NPR", 3000), ("QA", "QAR", "NP", "NPR", 3000), ("SA", "SAR", "NP", "NPR", 3000),
    ("KW", "KWD", "IN", "INR", 300), ("NZ", "NZD", "PH", "PHP", 1000), ("US", "USD", "GB", "GBP", 1000),
]
MAX_AGE_HOURS = 48  # older than this must show its age, come last and never be the best deal


def number(text):
    m = re.search(r"\d[\d,]*(?:\.\d+)?", text or "")
    return float(m.group(0).replace(",", "")) if m else None


def near(shown, actual):
    """Equal after the rounding a display applies (at most 2 decimals for money, 4 figures for rates)."""
    return shown is not None and abs(shown - actual) <= max(0.0051, abs(actual) * 0.0005)


def raw_quotes(data, route):
    """Every provider's best quote that belongs to this exact route, straight from the feed."""
    sc, _, tc, _, amount = route
    usable, other = {}, []
    for p in data.get("providers") or []:
        for q in p.get("quotes") or []:
            alias = str(p.get("alias")).lower()
            try:
                fee, rate, got = float(q["fee"]), float(q["rate"]), float(q["receivedAmount"])
            except (KeyError, TypeError, ValueError):
                other.append(f"{alias}: fee, rate or payout missing"); continue
            source, target = q.get("sourceCountry"), q.get("targetCountry")
            if (source and source != sc) or (target and target != tc):
                other.append(f"{alias}: quote is for {source or 'any'} to {target or 'any'}"); continue
            if abs((amount - fee) * rate - got) > max(1, rate, got * 0.01):
                other.append(f"{alias}: payout does not match its own fee and rate"); continue
            row = {"alias": alias, "fee": fee, "rate": rate, "got": got, "collected": q.get("dateCollected"),
                   "exact": source == sc and target == tc}
            if alias not in usable or got > usable[alias]["got"]:
                usable[alias] = row
    return usable, other


def check_published(base):
    """The refresh job's file is recent, and the site shows every rate it should for Gulf routes."""
    out = {"route": "Published rates", "amount": 1000, "status": "pass", "problems": [], "notes": []}
    bad = out["problems"].append
    def age(t):
        return (datetime.now(timezone.utc) - datetime.fromisoformat(t.replace("Z", "+00:00"))).total_seconds() / 3600
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        data = page.request.get(base + "data/published-rates.json?t=" + str(int(time.time()))).json()
        hours = age(data["generatedAt"])
        out["oldestHours"] = round(hours, 1)
        # GitHub starts scheduled jobs late, so allow more than the 30 minutes before calling it broken.
        if hours > 6:
            bad(f"published rates were last refreshed {hours:.1f} hours ago")
        elif hours > 1.5:
            out["notes"].append(f"refresh is running late: {hours:.1f} hours since the last one")
        for sc, s, tc, t in (("AE", "AED", "IN", "INR"), ("AE", "AED", "NP", "NPR"), ("QA", "QAR", "NP", "NPR")):
            want = {p["provider"] for p in data["providers"] if p["country"] == sc and p["currency"] == s and p["toCurrency"] == t
                    and p.get("rate") and p.get("rankable") and p["status"] == "ok" and age(p["fetchedAt"]) < 24}
            page.goto(f"{base}index.html?send={sc}&receive={tc}&from={s}&to={t}&amount=1000")
            page.wait_for_timeout(3500)
            board = page.inner_text("#gulf-board") if page.locator("#gulf-board").count() else ""
            missing = [n for n in want if n not in board]
            if missing:
                bad(f"{sc} to {tc}: not shown: {', '.join(missing)}")
            if want and "fee" not in board.lower():
                bad(f"{sc} to {tc}: the page does not mention that fees are missing")
            out["notes"].append(f"{sc} to {tc}: {len(want)} published rates, all shown" if not missing else f"{sc} to {tc}: {len(want) - len(missing)} of {len(want)} shown")
        browser.close()
    if out["problems"]:
        out["status"] = "fail"
    return out


def check_route(base, route):
    sc, s, tc, t, amount = route
    out = {"route": f"{sc} {s} to {tc} {t}", "amount": amount, "status": "pass", "problems": [], "notes": []}
    bad = out["problems"].append
    answers, errors = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.on("pageerror", lambda e: errors.append(str(e)))

        def seen(r):
            if "api.wise.com/v4/comparisons" not in r.url:
                return
            q = parse_qs(urlparse(r.url).query)
            # The page also makes other calls, so keep only the one for this route and amount.
            if q.get("sourceCountry") == [sc] and q.get("targetCountry") == [tc] and float(q.get("sendAmount", [0])[0]) == amount:
                answers.append(r)
        page.on("response", seen)
        try:
            page.goto(f"{base}index.html?send={sc}&receive={tc}&from={s}&to={t}&amount={amount}", timeout=30000)
            end = time.time() + 20
            while time.time() < end and not (answers and (page.locator("tr.cmp-row").count() or "No verified" in page.inner_text("#status"))):
                page.wait_for_timeout(250)
            page.wait_for_timeout(600)
            good = [r for r in answers if r.status == 200]
            if not good:
                out["status"] = "not_verified"
                out["notes"].append("feed answered " + (", ".join(str(r.status) for r in answers) or "nothing"))
                return out
            usable, other = raw_quotes(good[-1].json(), route)
            rows = page.evaluate("""() => [...document.querySelectorAll('tr.cmp-row')].map(r => ({
                alias: r.dataset.provider, fresh: r.dataset.freshness, best: r.classList.contains('cmp-row-best'),
                got: r.querySelector('.payout-amount')?.textContent, fee: r.querySelector('.fee-main')?.textContent,
                rate: r.querySelector('.rate-main')?.textContent, time: r.querySelector('.cmp-speed')?.textContent,
                method: r.querySelector('.cmp-method')?.textContent, age: r.querySelector('.cmp-quote-time')?.textContent,
                status: r.querySelector('.cmp-status')?.textContent, link: r.querySelector('.btn-row-send')?.href || '' }))""")
            status = page.inner_text("#status")
        finally:
            browser.close()
    if errors:
        bad("script error: " + errors[0][:120])
    shown = {r["alias"] for r in rows}
    out["shown"], out["feed"] = len(rows), len(usable)
    # Honest empty state.
    if not rows:
        if "No verified" not in status:
            bad("no rows, and the page does not say so: " + status[:80])
        if any(q["exact"] for q in usable.values()):
            bad("the feed has quotes for this route but none are shown")
    for a in shown - set(usable):
        bad(f"{a} is shown but is not a usable quote in the feed answer")
    for a in set(usable) - shown:
        # A quote that names both countries has no reason to be missing. One that does not is a judgement call.
        (bad if usable[a]["exact"] else out["notes"].append)(f"{a} is in the feed but not shown" + ("" if usable[a]["exact"] else " (it does not name the route's countries)"))
    for r in rows:
        q = usable.get(r["alias"])
        if not q:
            continue
        for label, text, actual in (("payout", r["got"], q["got"]), ("fee", r["fee"], q["fee"])):
            if not near(number(text), actual):
                bad(f"{r['alias']} {label} shows {text}, feed says {actual}")
        if not near(number((r["rate"] or "").split("=")[-1]), q["rate"]):
            bad(f"{r['alias']} rate shows {r['rate']}, feed says {q['rate']}")
        if not (r["method"] or "").strip() or not (r["time"] or "").strip():
            bad(f"{r['alias']} has no payout or delivery text")
        if q["collected"]:
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(q["collected"].replace("Z", "+00:00"))).total_seconds() / 3600
            q["old"] = age > MAX_AGE_HOURS
            label = r["status"] or ""
            if (q["old"] and "days old" not in label) or (age > 6.1 and "Live" in label):
                bad(f"{r['alias']} was collected {age:.0f} hours ago but is labelled: {label[:60]}")
            out["oldestHours"] = round(max(out.get("oldestHours", 0), age), 1)
    # Ranking by what the recipient gets. Old quotes must come after every current one.
    known = [r for r in rows if r["alias"] in usable]
    fresh = [r for r in known if not usable[r["alias"]].get("old")]
    if known[:len(fresh)] != fresh:
        bad("a quote over 48 hours old is listed above a current one")
    got = [usable[r["alias"]]["got"] for r in fresh]
    if got != sorted(got, reverse=True):
        bad("rows are not in order of recipient payout")
    if fresh:
        top = max(got)
        best = [r["alias"] for r in rows if r["best"]]
        if len(best) != 1 or best[0] not in usable or usable[best[0]]["got"] != top:
            bad(f"best deal shown is {best}, highest payout in the feed is {top}")
        out["best"] = best[0] if best else None
        out["bestPayout"] = top
        by_rate = max(fresh, key=lambda r: usable[r["alias"]]["rate"])["alias"]
        out["bestRateIsNotBestDeal"] = usable[by_rate]["got"] < top
    out["withDelivery"] = sum(1 for r in rows if re.search(r"\d|instant|minute|hour|day", (r["time"] or "").split("Payout")[0], re.I))
    out["withPayoutMethod"] = sum(1 for r in rows if "Not disclosed" not in (r["method"] or ""))
    out["notes"] += other[:6]
    if out["problems"]:
        out["status"] = "fail"
    return out


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--base-url", default="https://anysskc-commits.github.io/sendrate-global/")
    a.add_argument("--output")
    a = a.parse_args()
    base = a.base_url.rstrip("/") + "/"

    def safe(route):
        try:
            return check_published(base) if route is None else check_route(base, route)
        except Exception as e:
            return {"route": "{} {} to {} {}".format(*route) if route else "Published rates", "amount": route[4] if route else 1000, "status": "not_verified",
                    "problems": [], "notes": [f"{type(e).__name__}: {str(e)[:120]}"]}
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(safe, ROUTES + [None]))
    for r in results:
        print(f"{r['status'].upper():12} {r['route']:20} {r['amount']:>6}  shown {r.get('shown', '-')}/{r.get('feed', '-')}"
              f"  best {r.get('best')} {r.get('bestPayout', '')}  delivery {r.get('withDelivery', '-')} payout {r.get('withPayoutMethod', '-')}"
              f"  oldest {r.get('oldestHours', '-')}h")
        for x in r["problems"]: print("    PROBLEM", x)
        for x in r["notes"]: print("    note", x)
    n = {k: sum(r["status"] == k for r in results) for k in ("pass", "fail", "not_verified")}
    verified = n["pass"] + n["fail"]
    ok = not n["fail"] and verified >= 0.8 * len(results)
    print(f"{n['pass']} passed, {n['fail']} failed, {n['not_verified']} could not be verified, of {len(results)} checks")
    if a.output:
        json.dump({"baseUrl": base, "startedUtc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "ok": ok,
                   "summary": n, "routes": results}, open(a.output, "w"), indent=1)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
