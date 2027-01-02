import assert from "node:assert/strict";
import { createRequire } from "node:module";
import fs from "node:fs";
import vm from "node:vm";
const require = createRequire(import.meta.url);
vm.runInNewContext(fs.readFileSync(new URL("../web/config.js", import.meta.url), "utf8"), { window: globalThis });
const E = require("../web/quote-engine.js");

const req = { sendCountry:"US", receiveCountry:"IN", sourceCurrency:"USD", targetCurrency:"INR", sendAmount:1000 };
const RECENT = new Date(Date.now()-3600000).toISOString();
const quote = (extra={}) => ({rate:90, fee:5, receivedAmount:89550, sourceCountry:"US", targetCountry:"IN", dateCollected:RECENT, ...extra});
const provider = (alias, quotes=[quote()], extra={}) => ({alias, name:alias, type:"moneyTransferProvider", quotes, ...extra});
function run(body, r=req) {
  const failed = !!(body && body.errorText);
  return E.compare(r, {
    forceBrowser:true,
    adapters:E.getAdapters().filter(a=>a.kind==="live-aggregator" || a.kind==="partner-only"),
    backoffMs:1,
    fetchFn:async()=>({ok:!failed,status:failed?400:200,json:async()=>body})
  });
}
let passed=0, failed=0;
async function test(name,fn) {
 E.clearCache();
 try { await fn(); passed++; console.log("PASS",name); }
 catch(e) { failed++; console.error("FAIL",name,e); }
}

await test("normalizes payout methods separately from payment methods",()=>{
 const cases={BANK_DEPOSIT:"bank_deposit","Bank transfer":"bank_deposit",CASH_PICKUP:"cash_pickup",mobileWallet:"mobile_wallet",HOME_DELIVERY:"home_delivery",CARD:"card",OTHER:"other"};
 for(const [k,v] of Object.entries(cases)) assert.equal(E.normalizePayoutMethod(k),v);
 for(const bad of [null,undefined,"","provider_quoted","__proto__","constructor",{},3]) assert.equal(E.normalizePayoutMethod(bad),null);
 const m=E.extractQuoteMethods({payInMethod:"DEBIT_CARD",payOutMethod:"CASH_PICKUP"});
 assert.deepEqual(m.payoutMethods,["cash_pickup"]);
 assert.equal(m.paymentMethod,"debit_card");
 assert.equal(m.upstreamMethodFields.payOutMethod,"CASH_PICKUP");
});

await test("absent payout information remains undisclosed",async()=>{
 const res=await run({providers:[
  provider("western-union",[quote({payInMethod:"BANK_TRANSFER"})],{payoutMethods:["CASH_PICKUP"]}),
  provider("chase",[quote()],{type:"bank"})
 ]});
 assert.equal(res.quotes.length,2);
 for(const q of res.quotes){
  assert.equal(q.payoutMethod,null);
  assert.deepEqual(q.payoutMethods,[]);
  assert.equal(q.deliveryMethod,"Not disclosed");
  assert.equal(q.deliveryEstimate.label,"Not disclosed");
 }
 assert.equal(res.quotes.find(q=>q.alias==="western-union").paymentMethod,"bank");
 assert.equal(res.quotes.find(q=>q.alias==="chase").paymentMethod,null);
 assert.deepEqual(E.availablePayouts(res.quotes),[]);
});

await test("filters distinct disclosed payout quotes",async()=>{
 const res=await run({providers:[
  provider("remitly",[quote({payOutMethod:"BANK_DEPOSIT"}),quote({payOutMethod:"CASH_PICKUP",fee:10,receivedAmount:89100})]),
  provider("wise")
 ]});
 assert.equal(res.quotes.length,3);
 assert.deepEqual(E.availablePayouts(res.quotes),["bank_deposit","cash_pickup"]);
 assert.equal(E.filterPayouts(res.quotes,"cash_pickup")[0].recipientGets,89100);
 assert.equal(E.filterPayouts(res.quotes,"mobile_wallet").length,0);
 assert.equal(E.filterPayouts(res.quotes,"all").length,3);
});

await test("rejects mismatched countries, currencies and amounts",async()=>{
 const providers=[provider("remitly",[
  quote({sourceCountry:"GB"}),quote({targetCountry:"NP"}),quote({sourceCurrency:"EUR"}),
  quote({targetCurrency:"NPR"}),quote({sendAmount:500})
 ])];
 assert.equal((await run({providers})).quotes.length,0);
 for(const mismatch of [{sourceCountry:"GB"},{targetCountry:"NP"},{sourceCurrency:"EUR"},{targetCurrency:"NPR"},{amount:500},{amountType:"RECEIVE"}]){
  E.clearCache();
  assert.equal((await run({...mismatch,providers:[provider("wise")]})).quotes.length,0,JSON.stringify(mismatch));
 }
 E.clearCache();
 const ok=await run({providers:[provider("wise")]});
 assert.equal(ok.quotes.length,1);
 assert.equal(E.isVerifiedQuote(ok.quotes[0],{...req,sendCountry:"GB"}),false);
});

await test("validates fees and recipient payouts",async()=>{
 assert.equal(E.recalculatePayout(1000,5,90),89550);
 const res=await run({providers:[
  provider("wise"),provider("remitly",[quote({fee:null})]),provider("xoom",[quote({fee:""})]),
  provider("ofx",[quote({fee:-1})]),provider("paypal",[quote({fee:1000})]),
  provider("skrill",[quote({receivedAmount:99999})]),provider("world-remit",[quote({receivedAmount:false})])
 ]});
 assert.deepEqual(res.quotes.map(q=>q.alias),["wise"]);
 assert.equal(res.quotes[0].fee,5);
 assert.equal(res.quotes[0].recalculatedRecipientGets,89550);
});

await test("ranks by recipient payout after fees",async()=>{
 const res=await run({providers:[
  provider("wise",[quote({rate:91,fee:50,receivedAmount:86450})]),
  provider("remitly",[quote({rate:90,fee:0,receivedAmount:90000})])
 ]});
 assert.deepEqual(res.quotes.map(q=>q.alias),["remitly","wise"]);
});

await test("uses only supplied delivery estimates and timestamps",async()=>{
 const res=await run({providers:[
  provider("wise",[quote({deliveryEstimation:{duration:{min:"PT30M",max:"PT1H"},providerGivesEstimate:true},markup:0,isConsideredMidMarketRate:true})]),
  provider("remitly",[quote({dateCollected:null,deliveryEstimation:{duration:{min:"PT30M",max:"PT1H"},providerGivesEstimate:false}})])
 ]});
 const w=res.quotes.find(q=>q.alias==="wise"),r=res.quotes.find(q=>q.alias==="remitly");
 assert.equal(w.deliveryEstimate.label,"30 min");
 assert.equal(w.deliveryEstimate.maxMinutes,60);
 assert.equal(w.isConsideredMidMarketRate,true);
 assert.equal(r.quoteTimestamp,null);
 assert.equal(r.deliveryEstimate.label,"Not disclosed");
});

await test("quotes collected over 48 hours ago never outrank current ones",async()=>{
 const ago=h=>new Date(Date.now()-h*3600000).toISOString();
 const res=await run({providers:[
  provider("wells-fargo",[quote({rate:99,fee:0,receivedAmount:99000,dateCollected:ago(49)})],{type:"bank"}),
  provider("remitly",[quote({dateCollected:ago(47)})]),
  provider("wise",[quote({rate:95,fee:5,receivedAmount:94525,dateCollected:ago(60)}),quote({dateCollected:ago(1)})])
 ]});
 assert.equal(res.quotes.at(-1).alias,"wells-fargo");
 assert.equal(res.quotes.at(-1).isOutdated,true);
 assert.equal(res.quotes.at(-1).freshness,"stale");
 const wise=res.quotes.find(q=>q.alias==="wise"); // its current quote wins over its older, higher one
 assert.equal(wise.recipientGets,89550); assert.equal(wise.isOutdated,false);
 assert.equal(res.quotes.find(q=>q.alias==="remitly").isOutdated,false);
});

await test("distinguishes live, cached and stale quotes",async()=>{
 const real=Date.now;
 try{
  let now=real(); Date.now=()=>now;
  assert.equal((await run({providers:[provider("wise")]})).quotes[0].freshness,"live");
  assert.equal((await run({providers:[]})).quotes[0].freshness,"cached");
  assert.equal(E.getCached(req).quotes[0].freshness,"cached");
  now+=301000;
  assert.equal(E.getCached(req),null);
  const stale=await run({errorText:"private upstream detail"});
  assert.equal(stale.quotes[0].freshness,"stale");
  assert.equal(stale.quotes[0].quoteTimestamp,RECENT);
  assert.ok(!JSON.stringify(stale.sourceStatuses).includes("private upstream detail"));
 }finally{Date.now=real;}
});

await test("excludes unsupported routes, partner-only providers and reference rates",async()=>{
 const res=await run({providers:[provider("taptap-send"),provider("wise")]});
 assert.deepEqual(res.quotes.map(q=>q.alias),["wise"]);
 const q=res.quotes[0];
 assert.equal(E.isVerifiedQuote({...q,kind:"reference"},req),false);
 assert.equal(E.isVerifiedQuote({...q,dataType:"indicative_market_reference"},req),false);
 const db=E.getProviderDb();
 assert.equal(db.providers.find(p=>p.id==="taptap-send").apiIntegrationStatus,"requires-partnership");
 for(const p of db.providers) for(const m of [...p.payoutMethods,...p.deliveryMethods]) assert.ok(m === "unknown" || E.normalizePayoutMethod(m));
 E.clearCache();
 const empty=await run({providers:[]},{sendCountry:"QA",receiveCountry:"NP",sourceCurrency:"QAR",targetCurrency:"NPR",sendAmount:1000});
 assert.equal(empty.quotes.length,0);
 assert.equal(empty.availabilityReason,"route-not-supported");
});

await test("allows only verified HTTPS provider hosts",()=>{
 assert.ok(E.verifiedProviderUrl("wise").startsWith("https://"));
 for(const url of ["http://wise.com/","javascript:alert(1)","https://wise.com.evil.example/","https://evil.example/","https://user:pass@wise.com/","https://wise.com:8443/"])
  assert.equal(E.verifiedProviderUrl("wise",url),"",url);
 assert.equal(E.verifiedProviderUrl("unknown-provider","https://wise.com/"),"");
});

await test("API errors return no quotes and hide upstream messages",async()=>{
 const adapters=E.getAdapters().filter(a=>a.kind==="live-aggregator");
 const res=await E.compare(req,{forceBrowser:true,adapters,backoffMs:1,fetchFn:async()=>{throw new Error("SENSITIVE_UPSTREAM");}});
 assert.equal(res.quotes.length,0);
 assert.equal(res.availabilityReason,"provider-api-unavailable");
 assert.ok(!JSON.stringify(res).includes("SENSITIVE_UPSTREAM"));
});

console.log(passed + " priority 1 engine tests passed; " + failed + " failed");
process.exitCode=failed?1:0;
