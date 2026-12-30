#!/usr/bin/env python3
"""Exercise every selectable homepage country in both directions using mocked quotes."""
from pathlib import Path
import json, re, sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from urllib.parse import parse_qs,urlparse
import web_security_test as W

source=(Path(W.__file__).parent/"priority1_browser_test.py").read_text()
ns={"__name__":"fixture"}
exec(source.split("def wait(p):")[0],ns)
requests=[]
def handler(r):
 if "api.wise.com" in r.request.url:
  q={k:v[0] for k,v in parse_qs(urlparse(r.request.url).query).items()}
  requests.append(q)
  amount=float(q["sendAmount"])
  return r.fulfill(headers=ns["CORS"],json=dict(sourceCurrency=q["sourceCurrency"],targetCurrency=q["targetCurrency"],
   sourceCountry=q["sourceCountry"],targetCountry=q["targetCountry"],amount=amount,amountType="SEND",
   providers=[{"alias":"wise","name":"Wise","type":"moneyTransferProvider","quotes":[dict(
    rate=2,fee=1,receivedAmount=(amount-1)*2,sourceCountry=q["sourceCountry"],targetCountry=q["targetCountry"],
    dateCollected="2026-12-29T01:00:00Z")]}]))
 return ns["handler"](r)

home=(Path(W.__file__).parents[1]/"web"/"home.js").read_text()
block=home.split("var C = {",1)[1].split("};",1)[0]
mapping=dict(re.findall(r'([A-Z]{2}):"([A-Z]{3})"',block))

fx=(Path(W.__file__).parents[1]/"web"/"fx-engine.js").read_text()
for cur,country in re.findall(r'"([A-Z]{3})\|([A-Z]{2})\|',fx):
 mapping.setdefault(country,cur)
mapping.setdefault("EU","EUR")

with ns["sync_playwright"]() as pw:
 br=pw.chromium.launch()
 ctx=br.new_context(viewport={"width":1280,"height":900},reduced_motion="reduce")
 p=ctx.new_page()
 errors=[]
 p.on("pageerror",lambda e:errors.append(str(e)))
 p.route("**/*",handler)
 p.goto(ns["base"]+ns["US"])
 p.wait_for_selector("#results .cmp-row")
 countries=p.locator("#fromCountry option").evaluate_all("es=>es.map(e=>e.value)")
 failures=[]
 checked=0
 for i,c in enumerate(countries):
  if c not in mapping:
   failures.append([c,"country mapping missing"]);continue
  other="JP" if mapping[c]!="JPY" else "GB"
  sending,receiving=(c,other) if i%2==0 else (other,c)
  p.evaluate("""([a,b]) => {
    for(const [id,v] of [['fromCountry',a],['toCountry',b]]){
      const e=document.getElementById(id);e.value=v;e.dispatchEvent(new Event('change',{bubbles:true}));
    }
  }""",[sending,receiving])
  try:
   p.wait_for_function("""([a,b,s,t]) => {
    const q=new URLSearchParams(location.search);
    return q.get('send')===a&&q.get('receive')===b&&q.get('sc')===s&&q.get('tc')===t&&
      document.querySelector('#fromCur').value===s&&document.querySelector('#toCur').value===t&&
      document.querySelector('#results').getAttribute('aria-busy')==='false'&&
      document.querySelector('#results .cmp-row')&&
      document.querySelector('#best-offer .qs-gets .qs-value')&&
      document.querySelector('#best-offer .qs-gets .qs-value').textContent.includes(t);
   }""",arg=[sending,receiving,mapping[sending],mapping[receiving]],timeout=5000)
   checked+=1
  except Exception as e:
   failures.append([sending,receiving,p.url,p.inner_text("#status"),p.inner_text("#results")[:150]])
 p.wait_for_timeout(100)
 print(json.dumps({"countries":len(countries),"passed":checked,"failures":failures,"errors":errors},ensure_ascii=False))
 br.close()
ns["server"].shutdown()
sys.exit(1 if failures or errors or not checked else 0)
