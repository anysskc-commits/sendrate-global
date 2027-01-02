#!/usr/bin/env python3
"""Offline browser regression tests for the Priority 1 global comparison homepage."""
import functools, http.server, json, sys, threading
from urllib.parse import parse_qs, urlparse
import web_security_test as W
from playwright.sync_api import sync_playwright
# Provider quote times are relative to the test run so quotes count as recent under the 6-hour "Live" rule.
import datetime as _dt
RECENT = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(minutes=10)).isoformat().replace("+00:00", "Z")
RECENT_ATTR = _dt.datetime.fromisoformat(RECENT.replace("Z", "+00:00")).isoformat(timespec="milliseconds").replace("+00:00", "Z")
OLD_QUOTE = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(hours=15)).isoformat().replace("+00:00", "Z")
ANCIENT_QUOTE = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(hours=90)).isoformat().replace("+00:00", "Z")
FUTURE_QUOTE = (_dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(hours=3)).isoformat().replace("+00:00", "Z")

CORS = {"Access-Control-Allow-Origin": "*"}
US = "index.html?send=US&receive=IN&amount=1000&sc=USD&tc=INR"
state = {"mode": "normal", "held": []}

def handler(r):
    url = r.request.url
    if urlparse(url).hostname == "127.0.0.1":
        return r.continue_()
    q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    mode = state["mode"]
    if "api.wise.com" in url:
        if mode == "hold":
            state["held"].append(r)
            return
        if mode == "error":
            return r.fulfill(status=400, body="INTERNAL_UPSTREAM_DETAIL", headers=CORS)
        amount = float(q.get("sendAmount", 1000))
        sc, tc = q.get("sourceCountry"), q.get("targetCountry")
        def offer(rate, fee, **extra):
            d = dict(rate=rate, fee=fee, receivedAmount=round((amount-fee)*rate, 2),
                     sourceCountry=sc, targetCountry=tc, dateCollected=RECENT)
            d.update(extra)
            return d
        name = W.EVIL if mode == "hostile" else "Remitly"
        providers = [
            {"alias":"wise","name":"Wise","type":"moneyTransferProvider","quotes":[offer(
                91,20,deliveryEstimation={"duration":{"min":"PT30M","max":"PT30M"},"providerGivesEstimate":True},
                **({"payOutMethod":"BANK_DEPOSIT","payInMethod":"DEBIT_CARD"} if mode=="methods" else {}))]},
            {"alias":"remitly","name":name,"type":"moneyTransferProvider","quotes":[offer(
                90,0,**({"payOutMethod":"CASH_PICKUP"} if mode=="methods" else {}))]},
            {"alias":"chase","name":"Chase","type":"bank","quotes":[offer(85,0)]},
            {"alias":"xoom","name":"Xoom","type":"moneyTransferProvider","quotes":[offer(95,0,targetCountry="ZZ")]},
            {"alias":"taptap-send","name":"Taptap Send","type":"moneyTransferProvider","quotes":[offer(96,0)]},
        ]
        if mode == "oldtop":
            # The highest payout (Remitly) was collected 15 hours ago.
            providers = [
                {"alias":"remitly","name":"Remitly","type":"moneyTransferProvider","quotes":[offer(90,0,dateCollected=OLD_QUOTE)]},
                {"alias":"wise","name":"Wise","type":"moneyTransferProvider","quotes":[offer(89,5)]},
            ]
        if mode == "ancienttop":
            # The highest payout was collected more than 48 hours ago.
            providers = [
                {"alias":"remitly","name":"Remitly","type":"moneyTransferProvider","quotes":[offer(90,0,dateCollected=ANCIENT_QUOTE)]},
                {"alias":"wise","name":"Wise","type":"moneyTransferProvider","quotes":[offer(89,5)]},
            ]
        if mode in ("oldquote", "notime", "futurequote"):
            # Wise collected Xoom 15 hours ago; the other quotes were collected minutes ago.
            stamp = {"oldquote": OLD_QUOTE, "notime": None, "futurequote": FUTURE_QUOTE}[mode]
            providers = [
                {"alias":"remitly","name":"Remitly","type":"moneyTransferProvider","quotes":[offer(90,0)]},
                {"alias":"wise","name":"Wise","type":"moneyTransferProvider","quotes":[offer(89,5)]},
                {"alias":"xoom","name":"Xoom","type":"moneyTransferProvider","quotes":[offer(80,4,dateCollected=stamp)]},
            ]
        if sc == "QA" or mode == "empty":
            providers = []
        if mode == "tie":
            providers = [
                {"alias":"remitly","name":"Remitly","type":"moneyTransferProvider","quotes":[offer(90,0)]},
                {"alias":"wise","name":"Wise","type":"moneyTransferProvider","quotes":[offer(90,0)]},
            ]
        return r.fulfill(json=dict(sourceCurrency=q["sourceCurrency"],targetCurrency=q["targetCurrency"],
                                   sourceCountry=sc,targetCountry=tc,amount=amount,amountType="SEND",providers=providers),headers=CORS)
    if "bankofcanada.ca" in url:
        return r.fulfill(json={"observations":[]},headers=CORS)
    if "currencies" in url:
        return r.fulfill(json=[],headers=CORS)
    if "open.er-api.com" in url:
        base=urlparse(url).path.rsplit("/",1)[-1]
        return r.fulfill(json={"result":"success","base_code":base,"time_last_update_unix":1798416151,
                               "rates":{base:1,"USD":1,"INR":90,"NPR":90,"EUR":1,"GBP":1,"QAR":1}},headers=CORS)
    quotes=[x for x in q.get("quotes","").split(",") if x]
    return r.fulfill(json=[{"date":str(W.TODAY),"base":q.get("base","USD"),"quote":x,"rate":90} for x in quotes],headers=CORS)

server=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(W.Quiet,directory=str(W.SITE)))
threading.Thread(target=server.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{server.server_port}/"

def wait(p):
    p.wait_for_function("""() => document.querySelector('#results').getAttribute('aria-busy') !== 'true' &&
        (document.querySelector('#results .cmp-row, #results .empty-quotes-card') ||
         (document.querySelector('#payout-filter') && !document.querySelector('#calc-toolbar').hidden))""",timeout=15000)
    p.wait_for_timeout(100)

def params(p):
    return {k:v[0] for k,v in parse_qs(urlparse(p.url).query).items()}

def values(p):
    return tuple(p.input_value("#"+x) for x in ("fromCountry","toCountry","fromCur","toCur","amount"))

def rows(p):
    return p.locator("#results .cmp-row").evaluate_all("es=>es.map(e=>e.dataset.provider)")

check=W.check
with sync_playwright() as pw:
    br=pw.chromium.launch()
    errors=[]
    def fresh(path=US,width=1440,mode="normal",ready=True):
        state["mode"]=mode
        ctx=br.new_context(viewport={"width":width,"height":900},reduced_motion="reduce")
        p=ctx.new_page()
        p.on("pageerror",lambda e:errors.append(str(e)))
        p.route("**/*",handler)
        p.goto(base+path,wait_until="domcontentloaded")
        if ready: wait(p)
        return ctx,p

    ctx,p=fresh(US+"&utm_source=share&tag=a&tag=b#compare")
    check("country and currency deep link",values(p)==("US","IN","USD","INR","1000"),str(values(p)))
    check("ranking uses payout after fees",rows(p)==["remitly","wise","chase"],str(rows(p)))
    check("wrong-corridor and partner-only providers excluded", "xoom" not in rows(p) and "taptap-send" not in rows(p))
    check("fee and recipient payout displayed","20 USD" in p.inner_text('[data-provider="wise"] .cmp-cell-fee') and "89,180 INR" in p.inner_text('[data-provider="wise"] .cmp-cell-payout'))
    best=p.inner_text("#best-offer")
    check("best deal saves against next-best offer","820 INR vs next-best offer (Wise)" in best,best)
    check("best deal includes required details",all(x in best for x in ["Remitly","90,000 INR","1 USD = 90 INR","Transfer fee","Estimated delivery\nNot disclosed","Payout method\nBank deposit","Continue to provider","Verified quote","Provider quote, collected by Wise","Quote:"]) and p.locator("#best-offer .provider-avatar").count()==1,best)
    check("bank deposit is shown for quotes from the Wise feed, which only covers bank transfers", "Payout: Bank deposit" in p.inner_text("#results") and "Payout: Not disclosed" not in p.inner_text("#results"))
    check("payout selector hidden when no payout options can be shown", not p.locator("#payout-filter-wrap").is_visible() and not p.locator(".mf-payout-row").is_visible())
    check("copy link button removed", p.locator("#copy-link, #copy-link-status").count() == 0 and "Copy link" not in p.inner_text("#transfer-calculator"))
    check("delivery estimates shown only when supplied","30 min" in p.inner_text('[data-provider="wise"]') and "Not disclosed" in p.inner_text('[data-provider="remitly"] .cmp-speed'))
    check("quote timestamp is separate and machine readable",p.locator("#results .cmp-status time").first.get_attribute("datetime")==RECENT_ATTR)
    links=p.locator("#results .btn-row-send, #best-offer .btn-gold-cta").evaluate_all("es=>es.map(e=>({href:e.href,rel:e.rel}))")
    check("official links are HTTPS and isolated",len(links)==4 and all(x["href"].startswith("https://") and "noopener" in x["rel"] for x in links),str(links))
    check("partner sources remain in collapsed disclosure",not p.locator("#checked-sources").evaluate("e=>e.open") and p.locator('#checked-sources [data-state="partner-only"]').count()>=4 and "Taptap Send" not in p.inner_text("#results"))

    p.select_option("#fromCountry","QA")
    wait(p)
    check("sending country selects local currency",p.input_value("#fromCur")=="QAR")
    p.select_option("#toCountry","PK")
    wait(p)
    check("receiving country selects local currency",p.input_value("#toCur")=="PKR")
    check("unsupported corridor has honest empty state",not rows(p) and p.locator("#best-offer").is_hidden() and "No verified remittance providers are currently available for this route." in p.inner_text("#results"))
    p.go_back(); wait(p)
    check("browser Back restores route",p.input_value("#fromCountry")=="QA" and p.input_value("#toCountry")=="IN")
    p.go_forward(); wait(p)
    check("browser Forward restores route",p.input_value("#toCountry")=="PK")
    p.click("#fx-pick-from")
    p.fill("#fx-picker-search","EUR")
    p.keyboard.press("Enter"); wait(p)
    check("manual currency override keeps country",p.input_value("#fromCountry")=="QA" and p.input_value("#fromCur")=="EUR")
    check("manual currency combination is explained",p.locator("#currency-notice").is_visible() and "QAR" in p.inner_text("#currency-notice"))
    p.click("#swap-route"); wait(p)
    check("swap exchanges countries and selected currencies",values(p)[:4]==("PK","QA","PKR","EUR"),str(values(p)))
    # After the swap the sending currency is PKR, whose quick amounts are 50,000 / 100,000 / 200,000 / 1,000,000.
    p.click('#amount-presets [data-amount="1000000"]'); wait(p)
    check("amount preset updates URL",params(p)["amount"]=="1000000")
    query=parse_qs(urlparse(p.url).query)
    check("unrelated query parameters and fragment preserved",query.get("utm_source")==["share"] and query.get("tag")==["a","b"] and urlparse(p.url).fragment=="compare",p.url)
    before=values(p)
    p.reload(); wait(p)
    check("refresh preserves route",values(p)==before,str(values(p)))

    for bad in ["0","-5","12abc","1000000001","1,2,3",""]:
        p.fill("#amount",bad)
        p.press("#amount","Enter")
        check("invalid amount rejected: "+repr(bad),p.locator("#amount-error").is_visible() and p.get_attribute("#amount","aria-invalid")=="true" and not rows(p) and p.locator("#best-offer").is_hidden())
    p.fill("#amount","१,२५०.५०")
    p.press("#amount","Enter"); wait(p)
    check("Nepali digits and grouped decimal amount accepted",params(p).get("amount")=="1250.5" and p.locator("#amount-error").is_hidden(),p.url)
    p.select_option("#fromCountry","US"); wait(p)
    p.select_option("#toCountry","IN"); wait(p)
    p.click("#fx-pick-to")
    p.fill("#fx-picker-search","USD")
    p.keyboard.press("Enter"); wait(p)
    check("same-currency route explains no cross-currency quotes","Both sides use USD" in p.inner_text("#currency-notice") and not rows(p))
    ctx.close()

    ctx,p=fresh("index.html?send=ZZ&receive=IN&amount=100&sc=XYZ",ready=True)
    check("invalid URL codes fall back with notice",p.locator("#url-notice").is_visible() and p.input_value("#fromCur")=="USD",p.inner_text("#url-notice"))
    ctx.close()
    ctx,p=fresh("index.html?from=GBP&to=INR&amount=250")
    check("legacy currency-pair link opens matching countries",values(p)==("GB","IN","GBP","INR","250"),str(values(p)))
    ctx.close()
    ctx,p=fresh("index.html?send=AE&receive=NP")
    check("country-only link uses local currencies",p.input_value("#fromCur")=="AED" and p.input_value("#toCur")=="NPR")
    ctx.close()

    ctx,p=fresh(mode="methods")
    p.locator("#filters-panel summary").click()
    options=p.locator("#payout-filter option").evaluate_all("es=>es.map(e=>e.value)")
    check("payout filter lists only present methods",options==["all","bank_deposit","cash_pickup"],str(options))
    check("payout selector shown when real payout options exist",p.locator("#payout-filter-wrap").is_visible() and not p.locator("#payout-filter").is_disabled())
    p.select_option("#payout-filter","bank_deposit")
    check("payout filter updates rows and best deal",rows(p)==["wise"] and "Wise" in p.inner_text("#best-offer .summary-title") and p.locator("#best-offer .summary-diff").count()==0)
    p.locator("#results .btn-expand").click()
    detail=p.inner_text("#results .cmp-detail-row:not([hidden])")
    check("details separate recipient payout from payment","Recipient payout method\nBank deposit" in detail and "Your payment method\nDebit card" in detail,detail)
    p.select_option("#payout-filter","cash_pickup")
    check("cash pickup filter excludes other methods",rows(p)==["remitly"])
    p.click('#filter-bar [data-filter="bank"]')
    check("combined filters show empty state",not rows(p) and "No live quotes match" in p.inner_text("#results"))
    p.click('#filter-bar [data-filter="all"]')
    p.select_option("#payout-filter","all")
    check("All restores payout ranking",rows(p)==["remitly","wise","chase"] and "820 INR" in p.inner_text("#best-offer"))
    state["mode"]="empty"
    p.select_option("#toCountry","AE"); wait(p)
    check("no-quote route clears previous payout methods",p.locator("#payout-filter").is_disabled() and p.locator("#payout-filter option").evaluate_all("es=>es.map(e=>e.value)")==["all"] and p.locator("#best-offer").is_hidden())
    check("no-quote route hides payout selector and its explanation",not p.locator(".mf-payout-row").is_visible() and not p.locator("#payout-filter-note").is_visible())
    state["mode"]="normal"
    p.select_option("#toCountry","NP"); wait(p)
    check("route change resets payout filter",p.input_value("#payout-filter")=="all" and p.locator("#payout-filter").is_disabled())
    check("route without disclosed payout methods hides payout selector",not p.locator(".mf-payout-row").is_visible())
    ctx.close()

    ctx,p=fresh(mode="tie")
    check("tied offers do not show savings",p.locator("#best-offer .summary-diff").count()==0)
    ctx.close()

    ctx,p=fresh()
    p.reload(); wait(p)
    check("cached quotes labeled", "Cached quote" in p.inner_text("#results") and "Cached quotes" in p.inner_text("#status"),p.inner_text("#status"))
    p.evaluate("""() => { for (const k of Object.keys(localStorage)) {
      if(k.startsWith('sr:qe:v3:')) { const v=JSON.parse(localStorage.getItem(k)); v.at-=600000; localStorage.setItem(k,JSON.stringify(v)); }
    }}""")
    state["mode"]="error"
    p.reload(); wait(p)
    check("expired quotes labeled stale fallback","Stale cached quote" in p.inner_text("#results") and "Live provider quote" not in p.inner_text("#results") and "collected by Wise" not in p.inner_text("#results"),p.inner_text("#status"))
    check("market references remain separate and unranked",p.locator("#ref .qbadge-ref").count()>0 and "Frankfurter" not in p.inner_text("#results"))
    ctx.close()

    ctx,p=fresh(mode="hold",ready=False)
    p.wait_for_selector("#results .skeleton-wrap")
    check("loading state announced",p.get_attribute("#results","aria-busy")=="true" and not rows(p))
    state["mode"]="normal"
    for r in state["held"]: handler(r)
    state["held"].clear()
    wait(p)
    check("loading state clears after response",p.get_attribute("#results","aria-busy")=="false" and len(rows(p))==3)
    ctx.close()

    ctx,p=fresh(mode="error")
    text=p.inner_text("body")
    check("API error is clear and hides upstream details",not rows(p) and p.locator("#best-offer").is_hidden() and "could not be reached" in p.inner_text("#status") and "INTERNAL_UPSTREAM_DETAIL" not in text)
    state["mode"]="normal"
    p.locator("#results .retry-quotes").click(); wait(p)
    check("retry recovers from API error",len(rows(p))==3)
    ctx.close()

    ctx,p=fresh()
    p.evaluate("""() => { window.SENDRATE_ENGINE.compare=()=>Promise.reject(new Error('INTERNAL_ENGINE_DETAIL')); localStorage.clear(); }""")
    p.click("#go"); p.wait_for_selector("#results .comparison-error")
    check("unexpected engine error clears loading state",p.locator("#results .skeleton-wrap").count()==0 and p.get_attribute("#results","aria-busy")=="false" and "INTERNAL_ENGINE_DETAIL" not in p.inner_text("body"))
    ctx.close()

    ctx,p=fresh(mode="hostile")
    check("untrusted provider text is escaped",p.evaluate("!window.__pwned") and p.locator("#results img[src='x'], #best-offer img[src='x']").count()==0)
    check("hostile candidate cannot inject provider link",p.evaluate("""() => {
      const q=window.SENDRATE_ENGINE.getCached({sendCountry:'US',receiveCountry:'IN',sourceCurrency:'USD',targetCurrency:'INR',sendAmount:1000}).quotes;
      q[0].officialUrl='https://evil.example/';
      return window.SENDRATE_ENGINE.sanitizeQuotes(q,{sendCountry:'US',receiveCountry:'IN',sourceCurrency:'USD',targetCurrency:'INR',sendAmount:1000})[0].officialUrl==='';
    }"""))
    ctx.close()

    ctx,p=fresh()
    check("copy link button removed from calculator", p.locator("#copy-link").count() == 0)
    p.evaluate("document.documentElement.setAttribute('data-theme','dark')")
    check("dark mode styles the homepage headline",p.locator(".hero-display").evaluate("e=>getComputedStyle(e).color") == "rgb(240, 253, 250)")
    ctx.close()

    for width in [1440,1280,768,430,390,360,320]:
        ctx,p=fresh(width=width,mode="methods")
        p.locator("#filters-panel summary").click()
        info=p.evaluate("""() => {
          const small=[];
          for(const e of document.querySelectorAll('#compare button,#compare select,#compare a,#compare summary,.hero-primary-cta,#compare input')){
            const r=e.getBoundingClientRect();
            if(!r.width||!r.height||e.classList.contains('fx-native-cur')||!e.checkVisibility())continue;
            if(r.width<43.5||r.height<43.5)small.push((e.id||e.className)+':'+Math.round(r.width)+'x'+Math.round(r.height));
          }
          const wrap=document.querySelector('#results');
          return {overflow:Math.max(document.documentElement.scrollWidth,document.body.scrollWidth)-innerWidth,
                  table:wrap.scrollWidth-wrap.clientWidth,small,
                  display:getComputedStyle(document.querySelector('.cmp-row')).display};
        }""")
        check(f"{width}px: no horizontal overflow",info["overflow"]<=0 and info["table"]<=0,str(info))
        check(f"{width}px: comparison controls have 44px touch targets",not info["small"],str(info["small"]))
        if width<=768:
            row=p.locator("#results .cmp-row").first
            check(f"{width}px: stacked cards retain all data",info["display"]=="grid" and all(x in row.inner_text() for x in ["Remitly","90,000 INR","0 USD","Cash pickup","Provider quote, collected by Wise","Send Money"]),row.inner_text())
        else:
            check(f"{width}px: desktop comparison remains a table",info["display"]=="table-row")

        p.evaluate("window.scrollTo(0, 0)")
        check(f"{width}px: calculator amount input is visible near top",p.locator("#amount").evaluate("e=>{const r=e.getBoundingClientRect();return r.top>=0&&r.top<innerHeight}"))
        p.locator("#go").focus()
        p.keyboard.press("Shift+Tab")
        p.keyboard.press("Tab")
        outline=p.locator("#go").evaluate("e=>getComputedStyle(e).outlineStyle")
        check(f"{width}px: Compare Transfers button has visible keyboard focus",outline!="none",outline)
        order=p.evaluate("""() => {
          const a=document.querySelector('#amount'); a.focus(); return document.activeElement.id;
        }""")
        focused=[order]
        for _ in range(3):
            p.keyboard.press("Tab")
            focused.append(p.evaluate("document.activeElement.id"))
        check(f"{width}px: logical calculator tab order",focused==["amount","fromCountry","fx-pick-from","swap-route"],str(focused))
        p.focus("#fx-pick-to"); p.keyboard.press("Enter")
        p.wait_for_function("() => document.activeElement && document.activeElement.id === 'fx-picker-search'")
        p.keyboard.press("Escape")
        check(f"{width}px: currency picker keyboard opens and restores focus",p.evaluate("document.activeElement.id")=="fx-pick-to" and p.locator("#fx-picker").is_hidden())
        toggle=p.locator("#results .btn-expand").first
        toggle.focus(); p.keyboard.press("Enter")
        check(f"{width}px: details open with keyboard and show focus",toggle.get_attribute("aria-expanded")=="true" and toggle.evaluate("e=>getComputedStyle(e).outlineStyle")!="none")
        premium=p.evaluate(r"""() => {
          const rect=q=>{const e=document.querySelector(q); if(!e) return null; const r=e.getBoundingClientRect();return {x:r.x,y:r.y+scrollY,right:r.right,bottom:r.bottom+scrollY,width:r.width,height:r.height};};
          const h=document.querySelector('.hero-display');
          return {text:h?h.textContent.replace(/\s+/g,' ').trim():null,
            h1s:document.querySelectorAll('h1').length,
            head:rect('.hero-copy'),map:rect('#hero-world-map'),calc:rect('#transfer-calculator'),
            globe:document.querySelectorAll('#hero-world-map svg.sr-globe').length,
            payout:!!document.querySelector('#transfer-calculator #payout-filter'),
            removed:document.querySelectorAll('.premium-trust,.premium-how,.rd-tools,.rd-calc-tabs,.rd-bottom-bar,.mf-page-title').length,
            menuBtn:(()=>{const b=document.querySelector('.mf-menu-btn');return !!b && b.checkVisibility();})(),
            navVisible:[...document.querySelectorAll('header .nav a')].filter(a=>a.checkVisibility()).length,
            goBottom:(()=>{const r=document.querySelector('#go').getBoundingClientRect();return Math.round(r.bottom+scrollY);})(),
            separate:!document.querySelector('#best-offer').contains(document.querySelector('#fx-strip'))&&!document.querySelector('#results').contains(document.querySelector('#fx-strip'))};
        }""")
        # Owner decision (Dec 30, later): keep the globe and the "Send Smarter. / Save More." headline.
        check(f"{width}px: Send Smarter headline kept, single h1",
              premium["text"]=="Send Smarter. Save More." and premium["h1s"]==1, str(premium))
        if width>1000:
            pos = premium["map"]["x"]>=premium["head"]["right"]-1 and premium["calc"]["y"]>=max(premium["head"]["bottom"],premium["map"]["bottom"])-1
        else:
            pos = premium["map"]["y"]>=premium["head"]["bottom"]-1 and premium["calc"]["y"]>=premium["map"]["bottom"]-1
        check(f"{width}px: globe beside headline on desktop, below headline and above calculator on mobile",
              premium["globe"]==1 and pos and premium["payout"], str(premium))
        check(f"{width}px: duplicate converter tab, promo sections, tool cards and bottom bar removed",premium["removed"]==0,str(premium))
        if width<=1000:
            check(f"{width}px: compact navigation (Menu button, no cut-off link row)",premium["menuBtn"] and premium["navVisible"]==0,str(premium))
        else:
            check(f"{width}px: desktop navigation shows all links",premium["navVisible"]==7 and not premium["menuBtn"],str(premium))
        layout=p.evaluate(r"""() => {
          const box=e=>{const r=e.getBoundingClientRect();return {left:r.left,right:r.right,top:r.top,bottom:r.bottom,width:r.width,height:r.height};};
          const q=s=>document.querySelector(s);
          const pairs=[['from','#fx-pick-from'],['to','#fx-pick-to']].map(([side,id])=>{
            const pick=q(id), country=q('#'+side+'Country'), card=pick.closest('.calc-pill-group'), cs=getComputedStyle(card);
            const c=box(card);
            return {side,pick:box(pick),country:box(country),card:c,
              inner:{left:c.left+parseFloat(cs.borderLeftWidth),right:c.right-parseFloat(cs.borderRightWidth),
                     top:c.top+parseFloat(cs.borderTopWidth),bottom:c.bottom-parseFloat(cs.borderBottomWidth)},
              content:[...pick.children].filter(e=>e.checkVisibility()).map(box)};
          });
          return {pairs,svg:box(q('#hero-world-map svg.sr-globe')),send:box(q('.calc-send-group')),recv:box(q('.calc-recv-group')),
                  calc:box(q('#transfer-calculator')),go:box(q('#go')),payout:box(q('#payout-filter-wrap'))};
        }""")
        def inside(a,b):
            return a["left"]>=b["left"]-.5 and a["right"]<=b["right"]+.5 and a["top"]>=b["top"]-.5 and a["bottom"]<=b["bottom"]+.5
        check(f"{width}px: currency pickers sit fully inside their cards",
              all(x["pick"]["width"]>0 and inside(x["pick"],x["inner"]) and inside(x["country"],x["inner"])
                  and all(inside(c,x["pick"]) for c in x["content"]) for x in layout["pairs"]),str(layout["pairs"]))
        check(f"{width}px: currency picker is beside its country picker",
              all(abs((x["pick"]["top"]+x["pick"]["bottom"])/2-(x["country"]["top"]+x["country"]["bottom"])/2)<=3
                  and x["country"]["right"]<=x["pick"]["left"]+.5 for x in layout["pairs"]),str(layout["pairs"]))
        if width<=1000:
            # Quick usability fix: the mobile globe is smaller (about 104px) so the calculator sits higher.
            check(f"{width}px: mobile globe is small (96-112px) so the calculator sits higher",
                  95.5<=layout["svg"]["height"]<=112.5 and 95.5<=layout["svg"]["width"]<=112.5,str(layout["svg"]))
        else:
            calc=p.locator("#transfer-calculator").evaluate("e=>{const s=getComputedStyle(e);return e.getBoundingClientRect().width-parseFloat(s.paddingLeft)-parseFloat(s.paddingRight)-parseFloat(s.borderLeftWidth)-parseFloat(s.borderRightWidth);}")
            check(f"{width}px: desktop payout method before full-width Compare button",
                  layout["payout"]["bottom"]<=layout["go"]["top"]+.5 and abs(layout["go"]["width"]-calc)<=2,str(layout))
            check(f"{width}px: desktop calculator cards have equal heights",
                  abs(layout["send"]["height"]-layout["recv"]["height"])<=1 and abs(layout["send"]["top"]-layout["recv"]["top"])<=1,str(layout))
        check(f"{width}px: indicative reference is outside quote results",premium["separate"])
        ctx.close()

    # The swap button must have its own space between the stacked calculator cards.
    ctx,p=fresh(width=390,mode="methods")
    for width in [320,360,390,412,430,768]:
        p.set_viewport_size({"width":width,"height":900})
        p.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
        sw=p.evaluate("""() => {
          const box=s=>{const r=document.querySelector(s).getBoundingClientRect();return {left:r.left,right:r.right,top:r.top,bottom:r.bottom};};
          const swap=document.querySelector('#swap-route'), a=box('#swap-route');
          // Include the visible ring drawn around the button.
          const ring=4, outer={left:a.left-ring,right:a.right+ring,top:a.top-ring,bottom:a.bottom+ring};
          const hit=b=>outer.left<b.right && outer.right>b.left && outer.top<b.bottom && outer.bottom>b.top;
          const targets=['.calc-send-group','.calc-recv-group','#fromCountry','#toCountry','#fx-pick-from','#fx-pick-to'];
          return {visible:swap.checkVisibility() && a.right>a.left && a.bottom>a.top,
                  hits:targets.filter(s=>hit(box(s))),
                  above:a.top-box('.calc-send-group').bottom,
                  below:box('.calc-recv-group').top-a.bottom,
                  overflow:document.documentElement.scrollWidth-innerWidth};
        }""")
        check(f"{width}px: swap button clear of both cards and pickers",
              sw["visible"] and not sw["hits"] and sw["above"]>=8 and sw["below"]>=8 and sw["overflow"]<=0,str(sw))
    ctx.close()

    # "Live" depends on the provider's own quote time (6-hour cut-off), not on when SendRate fetched the feed.
    def row_status(p, alias):
        return p.locator('#results .cmp-row[data-provider="' + alias + '"] .cmp-status').inner_text()
    for mode, expect in (("oldquote", "Earlier provider quote"), ("notime", "quote time not disclosed"), ("futurequote", "quote time not disclosed")):
        ctx,p=fresh(mode=mode)
        xoom = row_status(p, "xoom")
        remitly = row_status(p, "remitly")
        check(f"{mode}: quote without a recent provider quote time is not labelled Live", expect in xoom and "Live" not in xoom, xoom)
        check(f"{mode}: recently collected quote on the same route is labelled as collected by Wise, not Live", "Provider quote, collected by Wise" in remitly and "Live" not in remitly, remitly)
        check(f"{mode}: quote amounts are unchanged by the label", p.locator("#results .cmp-row").count() == 3, str(rows(p)))
        ctx.close()
    ctx,p=fresh("index.html?send=US&receive=NP&amount=1000&sc=USD&tc=NPR", mode="oldquote")
    kind = p.inner_text("#receive-kind") if p.locator("#receive-kind").count() else ""
    check("calculator preview names a recent quote collected by Wise without calling it live", "Best quote · Remitly" in kind, kind)
    ctx.close()
    ctx,p=fresh("index.html?send=US&receive=NP&amount=1000&sc=USD&tc=NPR", mode="oldtop")
    kind = p.inner_text("#receive-kind") if p.locator("#receive-kind").count() else ""
    best = p.inner_text("#best-offer")
    check("calculator preview does not say Best live quote when the top quote is 15 hours old", "Best live quote" not in kind and "Live provider quote" not in best and "Earlier provider quote" in best, kind + " | " + best[:200])
    ctx.close()

    ctx,p=fresh("index.html?send=US&receive=NP&amount=1000&sc=USD&tc=NPR", mode="ancienttop")
    check("a quote over 48 hours old is listed last even with the highest payout", rows(p) == ["wise","remitly"], str(rows(p)))
    check("the best deal is the current quote", p.locator("#best-offer .qs-bar").get_attribute("data-provider") == "wise" and "best payout" in p.inner_text("#best-offer").lower(), p.inner_text("#best-offer")[:200])
    old = p.locator('#results .cmp-row[data-provider="remitly"]').inner_text()
    check("the old quote shows its age and no rank", "3 days old, not ranked" in old and "#1" not in old and "Live" not in old, old)
    check("the page explains the old quote", "over 48 hours old and listed last" in p.locator("body").inner_text())
    p.click("#filters-panel summary.filters-summary"); p.select_option("#sort-select","rate"); p.wait_for_timeout(200)
    check("old quotes stay last in every order", rows(p) == ["wise","remitly"], str(rows(p)))
    ctx.close()

    check("no browser script errors",not errors,"; ".join(errors))
    br.close()
server.shutdown()
print(f"{sum(W.results)}/{len(W.results)} checks passed")
sys.exit(0 if all(W.results) else 1)
