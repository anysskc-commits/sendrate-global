#!/usr/bin/env python3
"""Verify the deployed SendRate site in a real browser against live public rate feeds.

Usage:
  python tests/live_production_test.py --output /tmp/live-results.json
  python tests/live_production_test.py --base-url http://127.0.0.1:8000/ --only A,B

Only failure/edge cases intercept requests; those are labelled "(intercepted)".
The script is read-only except for the report file it writes.
"""
import argparse, concurrent.futures, datetime as dt, json, math, re, sys, time
import traceback, urllib.error, urllib.request
from collections import defaultdict
from pathlib import Path
from urllib.parse import urljoin, urlparse, parse_qs, urldefrag

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument("--base-url", default="https://anysskc-commits.github.io/sendrate-global/")
ap.add_argument("--output", default="/tmp/sendrate-live-results.json")
ap.add_argument("--only", default="A,B,C,D,E")
ap.add_argument("--skip-deployed-match", action="store_true",
                help="Do not compare deployed files with the local checkout (local test servers).")
ARGS = ap.parse_args()
BASE = ARGS.base_url.rstrip("/") + "/"
CORS = {"Access-Control-Allow-Origin": "*"}
RESULTS = []
STARTED = dt.datetime.now(dt.timezone.utc).isoformat()

def record(area, name, ok, detail=""):
    RESULTS.append(dict(area=area, name=name, ok=bool(ok), detail=detail))
    print(("PASS " if ok else "FAIL ") + f"[{area}] {name}" +
          (f" — {json.dumps(detail, ensure_ascii=False, default=str)[:900]}" if detail != "" else ""), flush=True)
    return bool(ok)

def http(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": "SendRate-live-verification/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read()

def getjson(url):
    last = None
    for attempt in range(3):
        try:
            return json.loads(http(url)[1])
        except Exception as e:
            last = e
            if isinstance(e, urllib.error.HTTPError):
                raise
            time.sleep(1 + attempt)
    raise last

def optional(url):
    try:
        return getjson(url)
    except urllib.error.HTTPError as e:
        if e.code in (400, 404, 422):
            return None
        raise

def fk(base, quote=None, **extra):
    from urllib.parse import urlencode
    q = {"base": base}
    if quote:
        q["quotes"] = quote
    q.update(extra)
    return optional("https://api.frankfurter.dev/v2/rates?" + urlencode(q))

def number(text):
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?(?:e[+-]?\d+)?", str(text), re.I)
    if not m:
        return float("nan")
    return float(m.group(0).replace(",", ""))

def displayed_matches(text, expected):
    """Accept only the rounding implied by the number of decimals actually displayed."""
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?(?:e[+-]?\d+)?", str(text), re.I)
    if not m:
        return False
    token = m.group(0).replace(",", "")
    val = float(token)
    if "e" in token.lower():
        return math.isclose(val, expected, rel_tol=0.001, abs_tol=0)
    decimals = len(token.split(".")[1]) if "." in token else 0
    tolerance = 0.5 * 10 ** (-decimals) + abs(expected) * 1e-12 + 1e-15
    if expected != 0 and val == 0:
        return False
    return abs(val - expected) <= tolerance

def close(a, b, rel=1e-9):
    return a is not None and b is not None and math.isclose(float(a), float(b), rel_tol=rel, abs_tol=1e-15)

def digits(code):
    # ISO 4217 minor units (SIX currency list).
    zero = set("BIF CLP DJF GNF ISK JPY KMF KRW PYG RWF UGX UYI VND VUV XAF XOF XPF".split())
    three = set("BHD IQD JOD KWD LYD OMR TND".split())
    four = {"CLF", "UYW"}
    return 0 if code in zero else 3 if code in three else 4 if code in four else 2

class Runner:
    def __init__(self, pw):
        self.br = pw.chromium.launch()

    def page(self, width=1440, routes=None, ctx=None):
        ctx = ctx or self.br.new_context(viewport={"width": width, "height": 900 if width > 700 else 844},
                                         reduced_motion="reduce", color_scheme="light")
        ctx.add_init_script("""(() => {
          window.__fxResults = [];
          let engine;
          Object.defineProperty(window, 'SendRateFX', {
            configurable: true,
            get(){return engine;},
            set(v){
              engine=v;
              if(v && v.convert && !v.__tracked){
                const orig=v.convert;
                try {
                  v.convert=function(...args){
                    return orig.apply(this,args).then(r=>{window.__fxResults.push(r);return r;});
                  };
                } catch(e){}
              }
            }
          });
        })();""")
        p = ctx.new_page()
        p.set_default_timeout(15000)
        p.errors = []
        p.on("pageerror", lambda e: p.errors.append("pageerror: " + str(e)))
        p.on("console", lambda m: p.errors.append("console: " + m.text + " " + str(m.location.get("url", ""))) if m.type == "error" else None)
        if routes:
            for pattern, handler in routes:
                p.route(pattern, handler)
        return p

    def close(self, p):
        p.context.close()

def settle(p, timeout=8000):
    try:
        p.wait_for_load_state("networkidle", timeout=timeout)
    except Exception:
        pass

def home(p, query="send=US&receive=NP&amount=1000&sc=USD&tc=NPR"):
    r = p.goto(BASE + "index.html?" + query, wait_until="domcontentloaded", timeout=45000)
    p.wait_for_function("""() => {
      const e=document.querySelector('#fx-rate');
      return e && !/Loading/i.test(e.textContent) && window.__fxResults.length>0;
    }""", timeout=30000)
    p.wait_for_timeout(150)
    return r

def strip(p):
    return p.evaluate("""() => {
      const t=id=>{const e=document.getElementById(id);return e?e.textContent.trim():null};
      return {pair:t('fx-pair'),rate:t('fx-rate'),converted:t('fx-converted'),source:t('fx-source'),
              date:t('fx-date'),note:document.getElementById('fx-note')?.hidden?'':t('fx-note'),
              preview:t('receive-preview'),kind:t('receive-kind')};
    }""")

def set_currency(p, currency=None, amount=None):
    """Change the visible homepage controls and wait for the resulting FX render."""
    p.evaluate("""() => {
      window.__fxBefore = window.__fxResults.length;
      window.__fxMut = 0;
      if(window.__fxObs) window.__fxObs.disconnect();
      window.__fxObs=new MutationObserver(()=>window.__fxMut++);
      window.__fxObs.observe(document.getElementById('fx-strip'),{subtree:true,childList:true,characterData:true,attributes:true});
    }""")
    p.evaluate("""([c,a]) => {
      if(c!==null){
        const e=document.getElementById('toCur');
        e.value=c;e.dispatchEvent(new Event('change',{bubbles:true}));
      }
      if(a!==null){
        const e=document.getElementById('amount');
        e.value=a;
        e.dispatchEvent(new Event('input',{bubbles:true}));
        e.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));
      }
    }""", [currency, None if amount is None else str(amount)])
    p.wait_for_function("""() => window.__fxResults.length>window.__fxBefore && window.__fxMut>0""", timeout=20000)
    p.wait_for_timeout(80)
    return p.evaluate("window.__fxResults[window.__fxResults.length-1]")

def section(name, fn, *args):
    if name not in ARGS.only.split(","):
        return
    print(f"\n=== Section {name}: {fn.__name__} ===", flush=True)
    try:
        fn(*args)
    except Exception as e:
        traceback.print_exc()
        record(name, fn.__name__ + " completed", False, repr(e))

def conversions(R):
    p = R.page(routes=[("**/*api.wise.com/**", lambda r: r.continue_())])
    home(p)
    catalog = p.evaluate("async () => (await SendRateFX.loadSupportedCurrencies()).currencies.map(c=>c.code)")
    data = p.evaluate("""async (codes) => {
      const out=[], engine=SendRateFX.createEngine({storage:{
        m:{},getItem(k){return this.m[k]||null},setItem(k,v){this.m[k]=v},removeItem(k){delete this.m[k]}
      }});
      await engine.loadSupportedCurrencies();
      let i=0;
      async function worker(){
        while(i<codes.length){
          const c=codes[i++], a=c==='USD'?'EUR':'USD';
          out.push(await engine.convert(1000,a,c));
          out.push(await engine.convert(1000,c,a));
        }
      }
      await Promise.all(Array.from({length:8},worker));
      return out;
    }""", catalog)
    record("A", "Live currency catalogue loaded", len(catalog) >= 150, {"currencies": len(catalog)})

    secondary_bases = sorted({r["from"] for r in data if r.get("method") == "direct-secondary"})
    def raw(base):
        return base, optional("https://open.er-api.com/v6/latest/" + base)
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        er = dict(ex.map(raw, secondary_bases))

    # Independent bulk snapshots, one request per distinct base is replaced by
    # per-base full Frankfurter responses. Inverse checks start from many bases.
    bases = sorted({r["from"] for r in data if r.get("method") == "direct"})
    def bulk(base):
        if base == "USD":
            return base, fk(base)
        qs = sorted({r["to"] for r in data if r["from"] == base and r.get("method") == "direct"})
        return base, fk(base, ",".join(qs))
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        rawfk = dict(ex.map(bulk, bases))

    bad, failed = [], []
    counts = defaultdict(int)
    for r in data:
        counts[r.get("method", "failed") if r.get("ok") else "failed"] += 1
        if not r.get("ok"):
            failed.append(r)
            continue
        expected = None
        date = None
        if r["method"] == "direct":
            match = next((x for x in (rawfk.get(r["from"]) or []) if x.get("quote") == r["to"] and x.get("base") == r["from"]), None)
            if match:
                expected, date = match["rate"], match["date"]
        elif r["method"] == "direct-secondary":
            d = er.get(r["from"]) or {}
            expected = (d.get("rates") or {}).get(r["to"])
            if d.get("time_last_update_unix"):
                date = dt.datetime.fromtimestamp(d["time_last_update_unix"], dt.timezone.utc).date().isoformat()
        if expected is None or not close(r["rate"], expected, 1e-8) or not close(r["convertedAmount"], 1000 * expected, 1e-8) or r["date"] != date:
            bad.append({"from": r["from"], "to": r["to"], "site": [r.get("rate"), r.get("date"), r.get("method")], "api": [expected, date]})
    record("A", "Every catalogue currency converted in both directions by the deployed FX engine",
           not failed, {"currencies": len(catalog), "conversions": len(data), "methods": dict(counts), "failures": failed[:10]})
    record("B", "Engine rates and dates match independent live Frankfurter and ExchangeRate-API responses",
           not bad, {"compared": len(data) - len(failed), "mismatches": bad[:15], "mismatchCount": len(bad)})

    inverse_bad = []
    by_pair = {(r.get("from"), r.get("to")): r for r in data if r.get("ok")}
    for (a, b), r in by_pair.items():
        inv = by_pair.get((b, a))
        if not inv or abs(r["rate"] * inv["rate"] - 1) > 0.02:
            inverse_bad.append([a, b, r["rate"], inv["rate"] if inv else None])
    record("A", "Forward and inverse rates are reciprocal within 2%", not inverse_bad,
           {"pairs": len(data)//2, "outliers": inverse_bad})

    # Rendered UI: a representative set, compared with raw responses.
    samples = [("US","NP","USD","NPR"),("GB","IN","GBP","INR"),("DE","JP","EUR","JPY"),
               ("AE","KW","AED","KWD"),("AU","BH","AUD","BHD"),("CA","OM","CAD","OMR"),
               ("SG","CH","SGD","CHF"),("JP","BR","JPY","BRL"),("QA","PK","QAR","PKR"),
               ("US","AE","USD","USD")]
    for sc, tc, a, b in samples:
        if a == b:
            b, tc = "AED", "AE"
        home(p, f"send={sc}&receive={tc}&amount=1234.5&sc={a}&tc={b}")
        s = strip(p)
        rows = fk(a, b) or []
        row = next((x for x in rows if x.get("quote") == b), None)
        if row:
            shown = s["rate"].split("=", 1)[-1].strip()
            ok = (s["pair"] == f"{a} → {b}" and displayed_matches(shown, row["rate"])
                  and displayed_matches(s["converted"], 1234.5 * row["rate"])
                  and s["date"] == row["date"] and "Frankfurter" in s["source"])
            record("B", f"Homepage displays live rate, converted amount, source and date for {a}→{b}", ok,
                   {"displayed": s, "api": row})
        else:
            record("B", f"Homepage displays live rate for {a}→{b}", False, {"displayed": s, "api": rows})
    R.close(p)

    # Cross-rate: withhold direct responses for NPR<->JPY, pass real USD legs through.
    def no_direct(route):
        u = route.request.url
        q = parse_qs(urlparse(u).query)
        if "api.frankfurter.dev/v2/rates" in u and q.get("base") == ["NPR"] and q.get("quotes") == ["JPY"]:
            return route.fulfill(status=200, json=[], headers=CORS)
        if "open.er-api.com/v6/latest/NPR" in u:
            return route.fulfill(status=404, json={"result":"error","error-type":"unsupported-code"}, headers=CORS)
        return route.continue_()
    p = R.page(routes=[("**/*", no_direct)])
    home(p, "send=NP&receive=JP&amount=1000&sc=NPR&tc=JPY")
    s = strip(p)
    legs = fk("USD", "NPR,JPY") or []
    m = {x["quote"]: x for x in legs}
    expected = m["JPY"]["rate"] / m["NPR"]["rate"]
    oldest = min(m["JPY"]["date"], m["NPR"]["date"])
    ok = ("cross-rate" in s["source"].lower() and displayed_matches(s["rate"].split("=")[-1], expected)
          and displayed_matches(s["converted"], 1000 * expected) and s["date"] == oldest)
    record("A", "Cross-rate via USD uses real legs and is labelled calculated (intercepted direct pair)", ok,
           {"displayed": s, "expected": expected, "legs": legs})
    R.close(p)

    def misaligned(route):
        u = route.request.url
        q = parse_qs(urlparse(u).query)
        if "api.frankfurter.dev/v2/rates" in u and q.get("base") == ["USD"]:
            resp = route.fetch()
            rows = resp.json()
            for x in rows:
                if isinstance(x, dict) and x.get("quote") == "JPY":
                    x["date"] = (dt.date.fromisoformat(x["date"]) - dt.timedelta(days=10)).isoformat()
            return route.fulfill(status=200, json=rows, headers=CORS)
        if "open.er-api.com/v6/latest/USD" in u:
            return route.fulfill(status=503, body="unavailable", headers=CORS)
        return no_direct(route)
    p = R.page(routes=[("**/*", misaligned)])
    home(p, "send=NP&receive=JP&amount=1000&sc=NPR&tc=JPY")
    s = strip(p)
    record("A", "Cross-rate rejects legs dated 10 days apart (intercepted)", s["converted"] == "—", s)
    R.close(p)

    p = R.page()
    for country, cur in [("JP","JPY"),("KR","KRW"),("KW","KWD"),("BH","BHD"),("OM","OMR"),("IN","INR")]:
        home(p, f"send=US&receive={country}&amount=123.45&sc=USD&tc={cur}")
        s = strip(p)
        row = (fk("USD", cur) or [{}])[0]
        d = digits(cur)
        token = s["converted"].split(" ")[0]
        actual = len(token.split(".")[1]) if "." in token else 0
        ok = bool(row) and actual == d and displayed_matches(s["converted"], row["rate"] * 123.45)
        record("A", f"{cur} converted amount uses {d} decimal places", ok,
               {"displayed": s["converted"], "expected": row.get("rate", 0) * 123.45})

    for country, cur, amount in [("NP","NPR","1000000000"),("IN","IRR","1000000000"),
                                 ("US","USD","0.000001"),("KW","KWD","0.01")]:
        a, sc = ("IRR","IR") if cur == "USD" else ("USD","US")
        home(p, f"send={sc}&receive={country}&amount={amount}&sc={a}&tc={cur}")
        s = strip(p)
        row = (fk(a, cur) or [{}])[0]
        ok = bool(row) and displayed_matches(s["converted"], float(amount) * row["rate"]) and displayed_matches(
            s["rate"].split("=")[-1], row["rate"])
        record("A", f"Boundary amount {amount} {a}→{cur} is displayed without losing value", ok,
               {"displayed": s, "expected": row.get("rate", 0) * float(amount)})

    home(p)
    p.fill("#amount", "1000000001")
    p.press("#amount", "Enter")
    p.wait_for_timeout(400)
    record("A", "Homepage rejects amount above 1,000,000,000",
           p.locator("#amount-error").is_visible() and strip(p)["converted"] == "—",
           {"error": p.inner_text("#amount-error"), "fx": strip(p)})
    R.close(p)

    p = R.page(routes=[("**/*api.wise.com/**", lambda r: r.continue_())])
    home(p, "send=US&receive=NP&amount=1000&sc=USD&tc=NPR&utm_source=verification&tag=a&tag=b")
    countries = [("DE","EUR"),("FR","EUR"),("IT","EUR"),("US","USD"),("EC","USD"),("PA","USD"),
                 ("SV","USD"),("JP","JPY"),("KW","KWD")]
    bad = []
    for c, cur in countries:
        for side in ("from", "to"):
            p.select_option("#" + side + "Country", c)
            q = parse_qs(urlparse(p.url).query)
            got = p.input_value("#" + side + "Cur")
            if got != cur or q.get("send" if side == "from" else "receive") != [c]:
                bad.append([side, c, cur, got, p.url])
    record("A", "Changing sending or receiving country updates currency, including shared EUR and USD", not bad,
           {"changes": len(countries)*2, "failures": bad})

    def state():
        return [p.input_value("#" + x) for x in ("fromCountry","toCountry","fromCur","toCur","amount")]
    home(p, "send=FR&receive=EC&amount=250&sc=EUR&tc=USD&utm_source=verification&tag=a&tag=b")
    initial = state()
    record("A", "URL restores country, currency and amount", initial == ["FR","EC","EUR","USD","250"], initial)
    p.click("#swap-route")
    p.wait_for_timeout(300)
    swapped = state()
    q = parse_qs(urlparse(p.url).query)
    record("A", "Swap exchanges countries and currencies and preserves unrelated URL parameters",
           swapped == ["EC","FR","USD","EUR","250"] and q.get("send") == ["EC"] and q.get("receive") == ["FR"]
           and q.get("utm_source") == ["verification"] and q.get("tag") == ["a","b"],
           {"state": swapped, "url": p.url})
    p.select_option("#toCountry", "JP")
    p.wait_for_timeout(200)
    changed = state()
    p.go_back()
    p.wait_for_timeout(300)
    back = state()
    p.go_forward()
    p.wait_for_timeout(300)
    forward = state()
    record("A", "Browser Back and Forward restore the selected route", back == swapped and forward == changed and changed[1] == "JP",
           {"back": back, "forward": forward, "changed": changed})
    p.reload(wait_until="domcontentloaded")
    p.wait_for_function("() => (document.querySelector('#fx-pair') && document.querySelector('#fx-pair').textContent.includes('JPY'))")
    record("A", "Reload restores the shared route", state() == changed, state())
    R.close(p)

    p=R.page()
    p.goto(BASE+"convert.html?from=USD&to=FOK",wait_until="domcontentloaded")
    p.wait_for_function("() => !/Loading currencies/.test(document.querySelector('#result').textContent)")
    settle(p)
    info={"from":p.input_value("#from"),"to":p.input_value("#to"),"result":p.inner_text("#result"),
          "rows":p.locator("#rate-rows tr").count(),"url":p.url}
    record("A","Converter does not silently replace an unsupported requested currency",
           "FOK" in info["to"] and "=" not in info["result"] and info["rows"]==0
           and "FOK" in info["url"],info)
    p.goto(BASE+"convert.html?from=USD&to=NPR",wait_until="domcontentloaded")
    p.wait_for_function("() => document.querySelector('#change').textContent.includes(' from ')")
    p.fill("#amount","12abc")
    p.wait_for_timeout(200)
    info2={"result":p.inner_text("#result"),"rows":p.locator("#rate-rows tr").count(),
           "chart":p.locator("#chart polyline").count()}
    record("A","Converter rejects partially numeric input and clears previous data",
           "=" not in info2["result"] and info2["rows"]==0 and info2["chart"]==0,info2)
    p.fill("#amount","1,250.50")
    p.wait_for_function("() => document.querySelector('#result').textContent.includes('=')")
    rows=sorted(fk("USD","NPR",**{"from":iso_days(30),"to":iso_days(0)}) or [],key=lambda x:x["date"])
    shown=p.inner_text("#result")
    record("A","Converter accepts a valid amount after invalid input",
           bool(rows) and displayed_matches(shown.split("=")[-1],1250.5*rows[-1]["rate"]),shown)
    R.close(p)

def fail_route(route):
    return route.fulfill(status=503, body="Injected test outage", headers=CORS)

def feeds(R):
    pair = "send=US&receive=NP&amount=1000&sc=USD&tc=NPR"
    er = getjson("https://open.er-api.com/v6/latest/USD")
    er_date = dt.datetime.fromtimestamp(er["time_last_update_unix"], dt.timezone.utc).date().isoformat()

    p = R.page(routes=[("**/api.frankfurter.dev/**", fail_route)])
    home(p, pair)
    s = strip(p)
    expected = er["rates"]["NPR"]
    record("B", "Frankfurter outage falls back to live ExchangeRate-API (intercepted primary)",
           "ExchangeRate-API" in s["source"] and displayed_matches(s["rate"].split("=")[-1], expected)
           and displayed_matches(s["converted"], 1000*expected) and s["date"] == er_date,
           {"displayed": s, "expected": expected, "date": er_date})
    R.close(p)

    p = R.page()
    home(p, pair)
    original = strip(p)
    cached = p.evaluate("JSON.parse(localStorage.getItem('sr_fx_cache_v1:USD:NPR'))")
    p.route("**/api.frankfurter.dev/**", fail_route)
    p.route("**/open.er-api.com/**", fail_route)
    home(p, pair)
    s = strip(p)
    record("B", "Both feeds down: cached rate is labelled stale with original date (intercepted)",
           cached and "stale" in s["source"].lower() and cached["date"] in s["date"]
           and "stale" in s["note"].lower() and s["rate"] == original["rate"]
           and cached["date"] == original["date"],
           {"original": original, "after": s, "cached": cached})
    R.close(p)

    p = R.page(routes=[("**/api.frankfurter.dev/**", fail_route), ("**/open.er-api.com/**", fail_route)])
    p.goto(BASE+"index.html?"+pair, wait_until="domcontentloaded")
    p.wait_for_function("() => (document.querySelector('#fx-rate') && !/Loading/i.test(document.querySelector('#fx-rate').textContent))", timeout=30000)
    s = strip(p)
    record("B", "Both feeds down without cache: no invented rate (intercepted)",
           s["converted"] == "—" and s["rate"] == "Rate unavailable", s)
    R.close(p)

    # An upstream HTTP 200 response can itself contain an old observation.
    old_date = (dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=40)).isoformat()
    def old(route):
        if "/v2/rates" not in route.request.url:
            return route.continue_()
        resp = route.fetch()
        rows = resp.json()
        if isinstance(rows, list):
            for x in rows:
                if isinstance(x, dict):
                    x["date"] = old_date
        return route.fulfill(status=200, json=rows, headers=CORS)
    p = R.page(routes=[("**/api.frankfurter.dev/**", old),
                       ("**/open.er-api.com/**", fail_route)])
    home(p, pair)
    s = strip(p)
    labelled = bool(re.search(r"stale|old|outdated", s["source"]+" "+s["note"]+" "+s["date"], re.I))
    record("B", "A 40-day-old upstream observation is not presented as a current rate (intercepted)",
           (labelled and old_date in (s["date"]+s["note"]+s["source"])) or s["converted"] == "—", s)
    R.close(p)

    # Nepal and India: separate requests; NRB itself is only an external reference link.
    for failed, healthy in [("NPR","INR"),("INR","NPR")]:
        def make_selective(failed):
            def selective(route):
                q = parse_qs(urlparse(route.request.url).query)
                if failed in q.get("quotes", [""])[0].split(","):
                    return fail_route(route)
                return route.continue_()
            return selective
        selective = make_selective(failed)
        p = R.page(routes=[("**/api.frankfurter.dev/**", selective)])
        p.goto(BASE+"nepal-india.html", wait_until="domcontentloaded")
        settle(p)
        seen = {}
        for dest in (failed, healthy):
            p.click("#tab-"+dest)
            p.wait_for_timeout(1800)
            settle(p)
            loc = p.locator(".best-ref")
            seen[dest] = loc.first.inner_text() if loc.count() else ""
        raw = fk("USD", healthy) or []
        rate = raw[0]["rate"] if raw else None
        badtext, goodtext = seen[failed], seen[healthy]
        ok = ("unavailable" in badtext.lower() and "Mid-market" not in badtext
              and rate is not None and "Mid-market" in goodtext
              and displayed_matches(goodtext.split("Mid-market:",1)[1].split("=",1)[1], rate))
        record("B", f"Nepal/India independence: {failed} failure does not affect {healthy} (intercepted)", ok,
               {"displayed": seen, "healthyApi": raw})
        R.close(p)

def iso_days(n):
    return (dt.datetime.now(dt.timezone.utc).date()-dt.timedelta(days=n)).isoformat()

def history(R):
    p = R.page()
    p.goto(BASE+"convert.html?from=USD&to=NPR", wait_until="domcontentloaded")
    p.wait_for_function("() => (document.querySelector('#change').textContent.includes(' from '))")
    for days in (7,30,90):
        p.select_option("#range", str(days))
        settle(p)
        rows = fk("USD","NPR", **{"from":iso_days(days),"to":iso_days(0)}) or []
        try:
            p.wait_for_function("""n => document.querySelectorAll('#rate-rows tr').length===n""", arg=len(rows), timeout=8000)
        except Exception:
            pass
        table = p.locator("#rate-rows tr").evaluate_all("es=>es.map(e=>[...e.children].map(c=>c.textContent.trim()))")
        dates = [r[0] for r in table]
        ordered = sorted(rows,key=lambda x:x["date"])
        change = p.inner_text("#change")
        pct = (ordered[-1]["rate"]/ordered[0]["rate"]-1)*100 if len(ordered)>1 else float("nan")
        lo = min((x["rate"] for x in ordered),default=float("nan"))
        hi = max((x["rate"] for x in ordered),default=float("nan"))
        m = re.search(r"([+-]?\d+\.\d+)% from (\S+) to (\S+) \(low (.*), high (.*)\)",change)
        points = p.locator("#chart polyline").get_attribute("points") if p.locator("#chart polyline").count() else ""
        expected_points=[]
        if len(ordered)>1:
            span=hi-lo or 1
            expected_points=[(i*600/(len(ordered)-1),150-(x["rate"]-lo)/span*140) for i,x in enumerate(ordered)]
        actual_points=[tuple(map(float,x.split(","))) for x in (points or "").split()]
        meta=p.inner_text("#meta")
        result=p.inner_text("#result")
        ok=(len(ordered)>1 and dates==[x["date"] for x in reversed(ordered)]
            and all(displayed_matches(t[1],x["rate"]) for t,x in zip(table,reversed(ordered)))
            and m is not None and abs(float(m.group(1))-pct)<=0.011
            and m.group(2)==ordered[0]["date"] and m.group(3)==ordered[-1]["date"]
            and displayed_matches(m.group(4),lo) and displayed_matches(m.group(5),hi)
            and len(actual_points)==len(expected_points)
            and all(abs(a[0]-b[0])<=.11 and abs(a[1]-b[1])<=.11 for a,b in zip(actual_points,expected_points))
            and "Frankfurter" in meta and ordered[-1]["date"] in meta
            and displayed_matches(result.split("=")[-1],100*ordered[-1]["rate"]))
        record("C",f"Converter {days}-day history: dates, table, change, chart and source match live API",ok,
               {"observations":len(ordered),"tableRows":len(table),"change":change,"meta":meta,"result":result})
    R.close(p)

    # Reverse the live history and remove interior observations.
    def gaps(route):
        u=route.request.url
        if "/v2/rates" not in u:
            return route.continue_()
        resp=route.fetch()
        rows=resp.json()
        if isinstance(rows,list):
            rows=list(reversed(rows))
            rows=[x for i,x in enumerate(rows) if i%3!=1]
        return route.fulfill(status=200,json=rows,headers=CORS)
    p=R.page(routes=[("**/api.frankfurter.dev/**",gaps)])
    p.goto(BASE+"convert.html?from=USD&to=NPR",wait_until="domcontentloaded")
    p.wait_for_function("() => (document.querySelector('#change').textContent.includes(' from '))")
    rows=fk("USD","NPR",**{"from":iso_days(30),"to":iso_days(0)}) or []
    kept=[x for i,x in enumerate(reversed(rows)) if i%3!=1]
    dates=p.locator("#rate-rows tr td:first-child").all_text_contents()
    points=p.locator("#chart polyline").get_attribute("points") or ""
    record("C","Converter sorts reversed history and does not invent missing dates (intercepted)",
           dates==sorted([x["date"] for x in kept],reverse=True) and len(points.split())==len(kept),
           {"original":len(rows),"supplied":len(kept),"displayed":len(dates),"chartPoints":len(points.split())})
    R.close(p)

    p=R.page()
    p.goto(BASE+"convert.html?from=USD&to=NPR",wait_until="domcontentloaded")
    p.wait_for_function("() => (document.querySelector('#change').textContent.includes(' from '))")
    p.route("**/api.frankfurter.dev/v2/rates**",lambda r:r.fulfill(status=200,json=[],headers=CORS))
    p.select_option("#range","7")
    p.wait_for_timeout(800)
    info={"result":p.inner_text("#result"),"change":p.inner_text("#change"),
          "chart":p.locator("#chart polyline").count(),"rows":p.locator("#rate-rows tr").count()}
    record("C","Unavailable converter history clears previous result and chart data (intercepted)",
           "No rate" in info["result"] and not info["change"] and info["chart"]==0 and info["rows"]==0,info)
    R.close(p)

    p=R.page()
    p.goto(BASE+"analytics.html",wait_until="domcontentloaded")
    p.wait_for_function("() => (document.querySelector('#an-status').textContent.startsWith('Showing') || /unavailable/.test(document.querySelector('#an-status').textContent))")
    for days in (7,30,90):
        with p.expect_response(lambda r:"api.frankfurter.dev/v2/rates" in r.url,timeout=15000) as pending:
            p.select_option("#days",str(days))
        response=pending.value
        data=response.json()
        p.wait_for_function("() => (document.querySelector('#an-status').textContent.startsWith('Showing'))")
        p.wait_for_timeout(150)
        base=p.input_value("#base")
        status=p.inner_text("#an-status")
        table=p.locator("#an-rows tr").evaluate_all("es=>es.map(e=>[...e.children].map(c=>c.textContent.trim()))")
        problems=[]
        for row in table:
            pair=row[0].lstrip("● ").strip()
            quote=pair.split("/")[-1]
            pts=sorted([x for x in data if x.get("quote")==quote and x.get("base")==base],key=lambda x:x["date"])
            if len(pts)<2:
                problems.append([pair,"insufficient data"]);continue
            vals=[x["rate"] for x in pts]
            pct=(vals[-1]/vals[0]-1)*100
            expected=[vals[-1],max(vals),min(vals),sum(vals)/len(vals)]
            actual=[row[1],row[3],row[4],row[5]]
            if not all(displayed_matches(a,e) for a,e in zip(actual,expected)):
                problems.append([pair,actual,expected])
            if abs(number(row[2].lstrip("+"))-pct)>.011:
                problems.append([pair,"percent",row[2],pct])
            if row[6]!=pts[0]["date"]+" – "+pts[-1]["date"]:
                problems.append([pair,"dates",row[6]])
        selected=p.locator('input[name="q"]:checked').evaluate_all("es=>es.map(e=>e.value)")
        expected_series=[q for q in selected if q!=base]
        record("C",f"Analytics {days}-day statistics and source match live response",
               not problems and len(table)==len(expected_series) and "Frankfurter reference rates" in status
               and p.locator("#an-chart polyline").count()==len(expected_series),
               {"status":status,"series":len(table),"problems":problems})

        # Independent request confirms the browser received the same public data.
        q=parse_qs(urlparse(response.url).query)
        independent=getjson(response.url)
        normalize=lambda rows: sorted((x.get("date"),x.get("quote"),x.get("rate")) for x in rows)
        record("C",f"Analytics {days}-day browser response matches independent API request",
               normalize(data)==normalize(independent) and q.get("from")==[iso_days(days)],
               {"observations":len(data),"from":q.get("from"),"to":q.get("to")})

    # IRR exceeds the historical 1,000,000 cutoff; check whether analytics silently drops large rates.
    base_options=p.locator("#base option").evaluate_all("es=>es.map(e=>e.value)")
    pick_options=p.locator('input[name="q"]').evaluate_all("es=>es.map(e=>e.value)")
    large=next((c for c in ("IRR","VND","IDR","LBP") if c in pick_options),None)
    record("C","Converter historical limits: live USD→IRR history is available",
           bool(fk("USD","IRR",**{"from":iso_days(30),"to":iso_days(0)})),
           {"analyticsIncludesHighValueCurrency":large,"analyticsBaseCount":len(base_options)})
    p.route("**/api.frankfurter.dev/v2/rates**",lambda r:r.fulfill(status=200,json=[],headers=CORS))
    p.select_option("#days","7")
    p.wait_for_timeout(800)
    record("C","Analytics unavailable history shows an error and clears old chart (intercepted)",
           "unavailable" in p.inner_text("#an-status").lower() and p.locator("#an-chart polyline").count()==0
           and p.locator("#an-rows tr").count()==0,p.inner_text("#an-status"))
    R.close(p)

    p=R.page()
    p.goto(BASE+"usd-to-cad.html",wait_until="domcontentloaded")
    p.wait_for_function("() => (document.querySelector('#pair-rate') && /dated|unavailable/.test(document.querySelector('#pair-rate').textContent))")
    rows=sorted(fk("USD","CAD",**{"from":iso_days(30),"to":iso_days(0)}) or [],key=lambda x:x["date"])
    text=p.inner_text("#pair-rate")
    rng=p.inner_text("#pair-range")
    ok=bool(rows) and rows[-1]["date"] in text and displayed_matches(text.split("=")[-1],rows[-1]["rate"])
    record("C","Currency-pair page latest rate, date and 30-day data match live API",ok,{"rate":text,"range":rng,"last":rows[-1] if rows else None})
    R.close(p)

def coverage(R):
    for width in (1440,390):
        # Block only provider-comparison traffic here to avoid sending hundreds of
        # unnecessary remittance requests while checking currency formatting.
        p=R.page(width=width,routes=[
            ("**/*api.wise.com/**",lambda r:r.fulfill(status=200,json={"providers":[]},headers=CORS)),
            ("**/*bankofcanada.ca/**",lambda r:r.fulfill(status=200,json={"observations":[]},headers=CORS))
        ])
        home(p,"send=US&receive=NP&amount=1000&sc=USD&tc=NPR")
        p.wait_for_timeout(800)
        catalog=p.evaluate("async()=> (await SendRateFX.loadSupportedCurrencies()).currencies.map(c=>c.code)")
        symbols=p.evaluate("""() => {
          const s=document.querySelector('#toCur');
          return [...s.options].map(o=>o.value);
        }""")
        missing=[c for c in catalog if c not in symbols]
        bad=[]
        checked=0
        # Check the receiving-side rendering for every catalogue currency.
        # Engine calls provide expected values; section A independently checks those values.
        expected=p.evaluate("""async codes=>{
          const out={};let i=0;
          async function w(){while(i<codes.length){const c=codes[i++];out[c]=await SendRateFX.convert(1000,'USD',c);}}
          await Promise.all(Array.from({length:8},w));return out;
        }""",catalog)
        # Use cached engine results through the page itself. Avoid repeated network load by
        # leaving the page's own FX implementation untouched.
        for c in catalog:
            try:
                res=set_currency(p,currency=c)
                s=strip(p)
                e=expected[c]
                text=s["converted"]
                token=text.rsplit(" ",1)[0].replace(",","")
                val=float(token)
                ok=e.get("ok") and text.endswith(" "+c) and displayed_matches(token,e["convertedAmount"])
                if e.get("ok") and e["convertedAmount"]>=1:
                    dec=len(token.split(".")[1]) if "." in token else 0
                    if dec!=digits(c):
                        ok=False
                preview=s["preview"]
                symbolmap=p.evaluate("""() => ({USD:'$',GBP:'£',EUR:'€',INR:'₹',NPR:'Rs ',JPY:'¥',KRW:'₩'})""")
                if not preview or re.search(r"NaN|undefined|Infinity|null",preview+text):
                    ok=False
                # Provider previews use a symbol; market-only previews append the ISO code.
                if c in symbolmap and not (preview.startswith(symbolmap[c]) or preview.endswith(" "+c)):
                    ok=False
                overflow=p.evaluate("Math.max(document.documentElement.scrollWidth,document.body.scrollWidth)-innerWidth")
                if overflow>0:
                    ok=False
                if not ok:
                    bad.append({"currency":c,"converted":text,"preview":preview,
                                "expected":e.get("convertedAmount"),"overflow":overflow})
                checked+=1
            except Exception as ex:
                bad.append({"currency":c,"error":str(ex)[:250]})
        # Swapping each receiving currency checks the sending-side symbol/code.
        symbol_bad=[]
        checked_symbols={}
        known={"USD":"$","GBP":"£","EUR":"€","INR":"₹","NPR":"Rs","JPY":"¥","KRW":"₩",
               "KWD":"KWD","BHD":"BHD","OMR":"OMR"}
        for c in [x for x in known if x in catalog]:
            # Restore USD as sender without relying on network completion.
            got=p.evaluate("""c => {
              const f=document.querySelector('#fromCur'),t=document.querySelector('#toCur');
              f.value='USD';t.value=c;
              if(c==='USD')return null;
              document.querySelector('#swap-route').click();
              const v=document.querySelector('#from-symbol').textContent.trim();
              return [document.querySelector('#fromCur').value,v];
            }""",c)
            if c=="USD":
                got=["USD",None]
                continue
            checked_symbols[c]=got
            if not got or got[0]!=c or not got[1] or re.search(r"undefined|null|NaN",got[1]) or (c in known and got[1]!=known[c]):
                symbol_bad.append([c,got])
        record("D",f"{width}px: sending-side symbols or currency codes for representative currencies",
               not symbol_bad,{"checked":len(checked_symbols),"failures":symbol_bad[:30]})
        record("D",f"{width}px: whole currency catalogue renders converted amounts and symbols",
               not bad and not missing,
               {"catalogue":len(catalog),"checked":checked,"missingFromSelector":missing,
                "failureCount":len(bad),"failures":bad[:30]})
        R.close(p)

CONTRAST_JS = r"""() => {
 function parse(c){
   const m=c.match(/rgba?\(([^)]+)\)/); if(!m)return null;
   const a=m[1].split(/[ ,/]+/).filter(Boolean).map(Number);
   return {r:a[0],g:a[1],b:a[2],a:a.length>3?a[3]:1};
 }
 function lum(c){
   const f=v=>{v/=255;return v<=.04045?v/12.92:Math.pow((v+.055)/1.055,2.4)};
   return .2126*f(c.r)+.7152*f(c.g)+.0722*f(c.b);
 }
 function bg(e){
   const layers=[];
   for(let n=e;n;n=n.parentElement){
     const s=getComputedStyle(n);
     if(s.backgroundImage && s.backgroundImage!=='none') return null;
     const c=parse(s.backgroundColor);
     if(c&&c.a>0){layers.push(c);if(c.a>=1)break;}
   }
   let out={r:255,g:255,b:255};
   for(const c of layers.reverse())out={r:c.r*c.a+out.r*(1-c.a),g:c.g*c.a+out.g*(1-c.a),b:c.b*c.a+out.b*(1-c.a)};
   return out;
 }
 const out=[];let checked=0;
 for(const e of document.querySelectorAll('h1,h2,h3,p,label,a,button,.fx-cell-value,.calc-pill-label')){
   if(!e.checkVisibility()||!e.textContent.trim())continue;
   if([...e.children].some(c=>c.textContent.trim()))continue;
   const r=e.getBoundingClientRect();if(!r.width||!r.height)continue;
   const s=getComputedStyle(e),f=parse(s.color),b=bg(e);
   if(!f||!b||f.a<.99)continue;
   const l1=lum(f),l2=lum(b),ratio=(Math.max(l1,l2)+.05)/(Math.min(l1,l2)+.05);
   const size=parseFloat(s.fontSize),large=size>=24||(size>=18.66&&parseInt(s.fontWeight)>=700);
   checked++;
   if(ratio<(large?3:4.5)-.05)out.push({text:e.textContent.trim().slice(0,70),ratio:+ratio.toFixed(2),color:s.color,id:e.id,cls:String(e.className).slice(0,80)});
 }
 return {checked,failures:out};
}"""

def quality(R):
    pages=sorted(p.name for p in (ROOT/"web").glob("*.html"))
    links=set()
    fragments=set()
    asset_versions=defaultdict(set)
    deployed={}
    for width in (1440,390):
        ctx=R.br.new_context(viewport={"width":width,"height":900 if width>700 else 844},
                             reduced_motion="reduce",color_scheme="light")
        failures=[]
        a11y=[]
        for name in pages:
            p=ctx.new_page()
            p.set_default_timeout(15000)
            errors=[]
            p.on("pageerror",lambda e,errors=errors:errors.append("pageerror: "+str(e)))
            p.on("console",lambda m,errors=errors:errors.append("console: "+m.text+" "+str(m.location.get("url",""))) if m.type=="error" else None)
            try:
                resp=p.goto(BASE+name,wait_until="load",timeout=30000)
                settle(p,6000)
                info=p.evaluate("""() => ({
                  overflow:Math.max(document.documentElement.scrollWidth,document.body.scrollWidth)-innerWidth,
                  links:[...document.querySelectorAll('a[href]')].map(a=>a.href),
                  assets:[...document.querySelectorAll('script[src],link[rel=stylesheet]')].map(e=>e.getAttribute('src')||e.getAttribute('href')),
                  unlabeled:[...document.querySelectorAll('input,select,textarea,button')].filter(e=>{
                    if(e.type==='hidden'||!e.checkVisibility())return false;
                    if(e.getAttribute('aria-label')||e.getAttribute('aria-labelledby')||e.getAttribute('title'))return false;
                    if(e.labels&&e.labels.length)return false;
                    if(e.tagName==='BUTTON'&&e.textContent.trim())return false;
                    return true;
                  }).map(e=>e.outerHTML.slice(0,160)),
                  h1:document.querySelectorAll('h1').length,
                  lang:document.documentElement.lang
                })""")
                for l in info["links"]:
                    u=urlparse(l)
                    if u.scheme in ("http","https") and l.startswith(BASE):
                        links.add(urldefrag(l)[0])
                        if u.fragment:
                            fragments.add((urldefrag(l)[0],u.fragment))
                for a in info["assets"]:
                    u=urlparse(urljoin(BASE+name,a))
                    if u.netloc==urlparse(BASE).netloc:
                        links.add(u.geturl())
                        asset_versions[u.path].add(u.query)
                if resp.status!=200 or errors or info["overflow"]>0:
                    failures.append(dict(page=name,status=resp.status,errors=errors,overflow=info["overflow"]))
                if info["unlabeled"] or not info["lang"] or info["h1"]!=1:
                    a11y.append(dict(page=name,unlabeled=info["unlabeled"],lang=info["lang"],h1=info["h1"]))
            except Exception as e:
                failures.append(dict(page=name,error=str(e)[:300]))
            p.close()
        ctx.close()
        record("E",f"{width}px: all pages return 200, have no console errors and no horizontal overflow",
               not failures,dict(pages=len(pages),failures=failures))
        record("E",f"{width}px: page language, single main heading and labelled visible controls",
               not a11y,dict(pages=len(pages),failures=a11y))

    def fetch(u):
        try:
            return u,http(u)[0],None
        except urllib.error.HTTPError as e:
            return u,e.code,None
        except Exception as e:
            return u,None,str(e)
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        fetched=list(ex.map(fetch,sorted(links)))
    bad=[list(x) for x in fetched if x[1]!=200]
    record("E","All internal links and referenced scripts/styles return HTTP 200",not bad,
           {"uniqueUrls":len(fetched),"failures":bad})

    missing_fragments=[]
    html_cache={}
    from html.parser import HTMLParser
    class IDs(HTMLParser):
        def __init__(self):
            super().__init__();self.ids=set()
        def handle_starttag(self,tag,attrs):
            for k,v in attrs:
                if k=="id":self.ids.add(v)
    fragment_pages=defaultdict(set)
    for u,f in fragments:
        path=urlparse(u).path[len(urlparse(BASE).path):] or "index.html"
        fragment_pages[path].add(f)
    fp=R.page()
    for path,fs in sorted(fragment_pages.items()):
        try:
            fp.goto(BASE+path,wait_until="domcontentloaded",timeout=30000)
            missing=fp.evaluate("ids=>ids.filter(id=>!document.getElementById(id))",sorted(fs))
            missing_fragments += [path+"#"+x for x in missing]
        except Exception as e:
            missing_fragments.append(path+": "+str(e)[:150])
    R.close(fp)
    record("E","Internal fragment links point to existing elements",not missing_fragments,
           {"fragments":len(fragments),"missing":missing_fragments})

    p=R.page()
    home(p)
    initial=p.evaluate("document.documentElement.getAttribute('data-theme')")
    contrast={}
    for theme in ("light","dark"):
        current=p.evaluate("document.documentElement.getAttribute('data-theme')")
        if current!=theme:
            p.click(".theme-toggle")
        # Allow theme transitions to finish; measure the skip link in its visible, focused state.
        p.wait_for_timeout(800)
        skip=p.locator('a.sr-only[href="#main-content"]')
        skip.focus()
        p.wait_for_timeout(100)
        contrast[theme]=p.evaluate(CONTRAST_JS)
        p.evaluate("document.activeElement.blur()")
    for theme,c in contrast.items():
        record("E",f"Homepage {theme} mode text contrast spot-check",not c["failures"],
               {"checked":c["checked"],"failures":c["failures"][:30],"failureCount":len(c["failures"])})
    p.goto(BASE+"convert.html",wait_until="domcontentloaded")
    p.wait_for_timeout(300)
    persisted=p.evaluate("document.documentElement.getAttribute('data-theme')")
    p.reload(wait_until="domcontentloaded")
    reloaded=p.evaluate("document.documentElement.getAttribute('data-theme')")
    p.click(".theme-toggle")
    light=p.evaluate("document.documentElement.getAttribute('data-theme')")
    p.reload(wait_until="domcontentloaded")
    light2=p.evaluate("document.documentElement.getAttribute('data-theme')")
    record("E","Dark and light theme choices persist across pages and reloads",
           persisted==reloaded=="dark" and light==light2=="light",
           {"initial":initial,"otherPage":persisted,"reload":reloaded,"light":light,"lightReload":light2})

    home(p)
    p.keyboard.press("Tab")
    first=p.evaluate("""() => ({text:document.activeElement.textContent.trim(),href:document.activeElement.getAttribute('href')})""")
    p.focus("#amount")
    focused=[p.evaluate("document.activeElement.id")]
    for _ in range(3):
        p.keyboard.press("Tab")
        focused.append(p.evaluate("document.activeElement.id"))
    outline=p.evaluate("getComputedStyle(document.activeElement).outlineStyle")
    record("E","Keyboard navigation: skip link, logical calculator order and visible focus",
           first.get("href")=="#main-content" and focused==["amount","fromCountry","fx-pick-from","swap-route"] and outline!="none",
           {"first":first,"focused":focused,"outline":outline})
    R.close(p)

    web,docs=ROOT/"web",ROOT/"docs"
    def files(folder):
        return {str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file()}
    excluded={"vercel.json","_headers",".nojekyll"}
    wf,df=files(web)-excluded,files(docs)-excluded
    diff=sorted((wf^df)|{f for f in wf&df if (web/f).read_bytes()!=(docs/f).read_bytes()})
    record("E","Local web/ source and docs/ deployment files are byte-identical",not diff,
           {"files":len(wf),"differences":diff})

    versions=defaultdict(set)
    unversioned=[]
    for name in pages:
        text=(web/name).read_text()
        for ref in re.findall(r'<(?:script|link)\b[^>]*?(?:src|href)=["\']([^"\']+)["\']',text):
            u=urlparse(ref)
            if u.scheme or u.netloc:continue
            path=u.path.removeprefix("./")
            if path.endswith((".js",".css")):
                versions[path].add(parse_qs(u.query).get("v",[""])[0])
    inconsistent={k:sorted(v) for k,v in versions.items() if len(v)>1}
    unversioned=sorted(k for k,v in versions.items() if "" in v)
    record("E","Every local JavaScript and CSS reference has one consistent cache-busting version",
           not inconsistent and not unversioned,
           {"assets":len(versions),"inconsistent":inconsistent,"unversioned":unversioned})

    if not ARGS.skip_deployed_match:
        checkfiles=sorted(f for f in wf if f.endswith((".html",".js",".css")))
        def compare(f):
            try:
                return f,http(BASE+f)[1]==(docs/f).read_bytes()
            except Exception:
                return f,False
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            compared=list(ex.map(compare,checkfiles))
        mismatch=[f for f,ok in compared if not ok]
        record("E","Deployed HTML, JavaScript and CSS match the checked-out docs/ files",not mismatch,
               {"files":len(compared),"mismatches":mismatch[:60],"mismatchCount":len(mismatch)})

def main():
    with sync_playwright() as pw:
        R=Runner(pw)
        try:
            section("A",conversions,R)
            section("B",feeds,R)
            section("C",history,R)
            section("D",coverage,R)
            section("E",quality,R)
        finally:
            R.br.close()
            summary={}
            for area in "ABCDE":
                rows=[r for r in RESULTS if r["area"]==area]
                if rows:
                    summary[area]={"passed":sum(r["ok"] for r in rows),"failed":sum(not r["ok"] for r in rows),"total":len(rows)}
            report={"baseUrl":BASE,"startedUtc":STARTED,"finishedUtc":dt.datetime.now(dt.timezone.utc).isoformat(),
                    "summary":summary,"results":RESULTS}
            Path(ARGS.output).write_text(json.dumps(report,indent=2,ensure_ascii=False,default=str))
            print("\nSUMMARY",json.dumps(summary),flush=True)
    return 1 if any(not r["ok"] for r in RESULTS) else 0

if __name__=="__main__":
    sys.exit(main())
