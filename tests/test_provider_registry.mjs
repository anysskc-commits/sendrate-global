#!/usr/bin/env node
/**
 * Unit tests for SendRate Global's Modular Provider Registry & Quote Engine (web/quote-engine.js).
 * Tests: parallel execution, timeout, retry limit, payload validation, currency validation,
 * partial failure isolation, stale cache labeling, sorting by recipientGets, and honest status taxonomy.
 */
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const Engine = require("../web/quote-engine.js");

let passed = 0;
let failed = 0;

async function test(name, fn) {
  Engine.clearCache();
  try {
    await fn();
    passed++;
    console.log("PASS", name);
  } catch (err) {
    failed++;
    console.error("FAIL", name, "->", err && err.message ? err.message : err);
  }
}

function mockResp(body, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  };
}

// 1. Currency-code validation
await test("validates 3-letter ISO currency codes and rejects invalid input", async () => {
  assert.equal(Engine.validateCurrencyCode("USD"), true);
  assert.equal(Engine.validateCurrencyCode("npr"), true);
  assert.equal(Engine.validateCurrencyCode("US"), false);
  assert.equal(Engine.validateCurrencyCode("123"), false);
  assert.equal(Engine.validateCurrencyCode(""), false);
  const bad = await Engine.compare({ sendCountry: "US", receiveCountry: "NP", sourceCurrency: "BAD1", targetCurrency: "NPR", sendAmount: 1000 }, { forceBrowser: true });
  assert.equal(bad.quotes.length, 0);
  assert.ok(bad.error);
});

// 2. Quote normalization & bad payload rejection
await test("normalizeQuote rejects NaN, negative fees, zero rates, and bad currencies", async () => {
  assert.equal(Engine.normalizeQuote(null), null);
  assert.equal(Engine.normalizeQuote({ provider: "X", providerId: "x", rate: 0, fee: 1, totalPaid: 100, recipientGets: 100, sourceCurrency: "USD", targetCurrency: "NPR" }), null);
  assert.equal(Engine.normalizeQuote({ provider: "X", providerId: "x", rate: 148, fee: -5, totalPaid: 100, recipientGets: 14800, sourceCurrency: "USD", targetCurrency: "NPR" }), null);
  assert.equal(Engine.normalizeQuote({ provider: "X", providerId: "x", rate: NaN, fee: 0, totalPaid: 100, recipientGets: 14800, sourceCurrency: "USD", targetCurrency: "NPR" }), null);
  assert.equal(Engine.normalizeQuote({ provider: "X", providerId: "x", rate: 148, fee: 0, totalPaid: 100, recipientGets: 14800, sourceCurrency: "US", targetCurrency: "NPR" }), null);
  const ok = Engine.normalizeQuote({ provider: "Wise", providerId: "wise", rate: 148.5, fee: 5, totalPaid: 1000, recipientGets: 147757.5, sourceCurrency: "USD", targetCurrency: "NPR", sendCountry: "US", receiveCountry: "NP" });
  assert.equal(ok.kind, "live-quote");
  assert.equal(ok.provider, "Wise");
  assert.equal(ok.recipientGets, 147757.5);
  assert.equal(ok.totalPaid, 1000);
});

// 3. Parallel execution, sorting by recipientGets desc, and honest status classification
await test("runs adapters in parallel, sorts quotes by recipientGets desc, and classifies statuses", async () => {
  const wiseJson = {
    sourceCurrency: "USD",
    targetCurrency: "NPR",
    providers: [
      { alias: "wise", name: "Wise", type: "moneyTransferProvider", quotes: [{ rate: 149.0, fee: 10, receivedAmount: 147510, sourceCountry: "US", targetCountry: "NP", dateCollected: "2026-12-29T01:00:00Z" }] },
      { alias: "remitly", name: "Remitly", type: "moneyTransferProvider", quotes: [{ rate: 148.5, fee: 0, receivedAmount: 148500, sourceCountry: "US", targetCountry: "NP", dateCollected: "2026-12-29T01:00:00Z" }] },
      { alias: "bad-prov", name: "Bad", type: "moneyTransferProvider", quotes: [{ rate: -5, fee: 0, receivedAmount: -5000, sourceCountry: "US", targetCountry: "NP" }] },
    ],
  };
  const fetchFn = async (url) => {
    if (url.includes("api.wise.com")) return mockResp(wiseJson);
    if (url.includes("frankfurter")) return mockResp([{ date: "2026-12-28", base: "USD", quote: "NPR", rate: 148.88 }]);
    return mockResp({ observations: [] });
  };
  const res = await Engine.compare({ sendCountry: "US", receiveCountry: "NP", sourceCurrency: "USD", targetCurrency: "NPR", sendAmount: 1000 }, { forceBrowser: true, fetchFn, bypassCache: true });
  assert.equal(res.quotes.length, 2, "invalid negative quote must be filtered out");
  assert.equal(res.quotes[0].providerId, "remitly", "highest recipientGets must sort first");
  assert.equal(res.quotes[1].providerId, "wise");
  assert.equal(res.quotes[0].kind, "live-quote");
  assert.equal(res.referenceRates.length, 1, "reference rate kept separate from quotes");

  const stMap = Object.fromEntries(res.providerStatuses.map(s => [s.providerId, s.status]));
  assert.equal(stMap["remitly"], "ok");
  assert.equal(stMap["wise"], "ok");
  assert.equal(stMap["western-union"], "unsupported-corridor");
  assert.equal(stMap["taptap-send"], "requires-partnership");
  assert.equal(stMap["moneygram"], "requires-partnership");
  assert.equal(stMap["ria"], "requires-partnership");
});

// 4. Unsupported corridor (HTTP 200 with empty providers, like QAR -> NPR)
await test("classifies empty Wise 200 response as unsupported-corridor while keeping reference rate", async () => {
  const fetchFn = async (url) => {
    if (url.includes("api.wise.com")) return mockResp({ sourceCurrency: "QAR", targetCurrency: "NPR", providers: [] });
    if (url.includes("frankfurter")) return mockResp([{ date: "2026-12-28", base: "QAR", quote: "NPR", rate: 40.901 }]);
    return mockResp({ observations: [] });
  };
  const res = await Engine.compare({ sendCountry: "QA", receiveCountry: "NP", sourceCurrency: "QAR", targetCurrency: "NPR", sendAmount: 1000 }, { forceBrowser: true, fetchFn, bypassCache: true });
  assert.equal(res.quotes.length, 0);
  assert.equal(res.referenceRates.length, 1);
  const wiseSt = res.providerStatuses.find(s => s.providerId === "wise");
  assert.equal(wiseSt.status, "unsupported-corridor");
});

// 5. Partial failure isolation: one adapter throws, other adapters still succeed
await test("partial failure: Wise 503 does not break reference rates or partner statuses", async () => {
  let wiseCalls = 0;
  const fetchFn = async (url) => {
    if (url.includes("api.wise.com")) {
      wiseCalls++;
      return mockResp({}, 503);
    }
    if (url.includes("frankfurter")) return mockResp([{ date: "2026-12-28", base: "USD", quote: "NPR", rate: 148.88 }]);
    return mockResp({ observations: [] });
  };
  const res = await Engine.compare({ sendCountry: "US", receiveCountry: "NP", sourceCurrency: "USD", targetCurrency: "NPR", sendAmount: 1000 }, { forceBrowser: true, fetchFn, bypassCache: true, backoffMs: 5 });
  assert.equal(wiseCalls, 2, "5xx should retry exactly once (1 initial + 1 retry)");
  assert.equal(res.quotes.length, 0);
  assert.equal(res.referenceRates.length, 1);
  const wiseSt = res.providerStatuses.find(s => s.providerId === "wise");
  assert.equal(wiseSt.status, "temporarily-unavailable");
});

// 6. Retry limit: 4xx does NOT retry, classifies as api-error
await test("4xx response does not retry and classifies as api-error", async () => {
  let calls = 0;
  const fetchFn = async (url) => {
    if (url.includes("api.wise.com")) {
      calls++;
      return mockResp({}, 400);
    }
    return mockResp([]);
  };
  const res = await Engine.compare({ sendCountry: "US", receiveCountry: "NP", sourceCurrency: "USD", targetCurrency: "NPR", sendAmount: 1000 }, { forceBrowser: true, fetchFn, bypassCache: true, backoffMs: 5 });
  assert.equal(calls, 1, "400 must not retry");
  const wiseSt = res.providerStatuses.find(s => s.providerId === "wise");
  assert.equal(wiseSt.status, "api-error");
});

// 7. Request timeout handling via AbortController
await test("timeout aborts hung request and classifies as temporarily-unavailable", async () => {
  const fetchFn = (url, init) => {
    if (url.includes("api.wise.com")) {
      return new Promise((_, reject) => {
        init.signal.addEventListener("abort", () => {
          const e = new Error("Aborted");
          e.name = "AbortError";
          reject(e);
        });
      });
    }
    return Promise.resolve(mockResp([]));
  };
  const res = await Engine.compare({ sendCountry: "US", receiveCountry: "NP", sourceCurrency: "USD", targetCurrency: "NPR", sendAmount: 1000 }, { forceBrowser: true, fetchFn, bypassCache: true, timeoutMs: 30, retries: 0 });
  assert.equal(res.quotes.length, 0);
  const wiseSt = res.providerStatuses.find(s => s.providerId === "wise");
  assert.equal(wiseSt.status, "temporarily-unavailable");
});

// 8. Currency mismatch payload rejection
await test("rejects Wise response whose currency does not match requested corridor", async () => {
  const fetchFn = async (url) => {
    if (url.includes("api.wise.com")) {
      return mockResp({ sourceCurrency: "EUR", targetCurrency: "NPR", providers: [{ alias: "wise", name: "Wise", type: "moneyTransferProvider", quotes: [{ rate: 160, fee: 5, receivedAmount: 159200, sourceCountry: "US", targetCountry: "NP" }] }] });
    }
    return mockResp([]);
  };
  const res = await Engine.compare({ sendCountry: "US", receiveCountry: "NP", sourceCurrency: "USD", targetCurrency: "NPR", sendAmount: 1000 }, { forceBrowser: true, fetchFn, bypassCache: true, retries: 0 });
  assert.equal(res.quotes.length, 0);
  const wiseSt = res.providerStatuses.find(s => s.providerId === "wise");
  assert.equal(wiseSt.status, "api-error");
});

// 9. Same-currency handling
await test("same-currency request skips upstream Wise call and returns unsupported-corridor", async () => {
  let called = false;
  const fetchFn = async () => { called = true; return mockResp({}); };
  const res = await Engine.compare({ sendCountry: "US", receiveCountry: "US", sourceCurrency: "USD", targetCurrency: "USD", sendAmount: 1000 }, { forceBrowser: true, fetchFn, bypassCache: true });
  assert.equal(called, false);
  assert.equal(res.quotes.length, 0);
  const wiseSt = res.providerStatuses.find(s => s.providerId === "wise");
  assert.equal(wiseSt.status, "unsupported-corridor");
});

// 10. Monitoring log records outcomes
await test("in-memory monitoring log records adapter runs", async () => {
  const fetchFn = async (url) => {
    if (url.includes("api.wise.com")) return mockResp({ sourceCurrency: "USD", targetCurrency: "INR", providers: [] });
    return mockResp([]);
  };
  await Engine.compare({ sendCountry: "US", receiveCountry: "IN", sourceCurrency: "USD", targetCurrency: "INR", sendAmount: 1000 }, { forceBrowser: true, fetchFn, bypassCache: true });
  const log = Engine.getLog();
  assert.ok(log.length > 0);
  assert.ok(log.some(e => e.adapterId === "wise_comparison_v4"));
});


// 11. Strict no cross-country quote reuse
await test("never reuses a quote from another sending or receiving country", async () => {
  const wiseJson = {
    sourceCurrency: "EUR",
    targetCurrency: "NPR",
    providers: [
      { alias: "bnp", name: "BNP Paribas", type: "bank", quotes: [{ rate: 155.4, fee: 0, receivedAmount: 155400, sourceCountry: "FR", targetCountry: null }] },
      { alias: "wise", name: "Wise", type: "moneyTransferProvider", quotes: [{ rate: 159.7, fee: 13.66, receivedAmount: 157531, sourceCountry: "DE", targetCountry: "NP" }] },
    ],
  };
  const fetchFn = async (url) => url.includes("api.wise.com") ? mockResp(wiseJson) : mockResp([]);
  const res = await Engine.compare({ sendCountry: "DE", receiveCountry: "NP", sourceCurrency: "EUR", targetCurrency: "NPR", sendAmount: 1000 }, { forceBrowser: true, fetchFn, bypassCache: true });
  assert.equal(res.quotes.length, 1);
  assert.equal(res.quotes[0].providerId, "wise", "FR bank quote must not leak into DE->NP");
  assert.equal(res.availabilityReason, "ok");
});

// 12. Provider capability database loaded and structured accurately
await test("provider capability database exposes verified providers and honest partner-only entries", async () => {
  const db = Engine.getProviderDb();
  assert.ok(db && Array.isArray(db.providers) && db.providers.length >= 10);
  const wise = db.providers.find(p => p.id === "wise");
  assert.equal(wise.verificationStatus, "verified-live");
  assert.ok(wise.verifiedCorridors.length > 0);
  const taptap = db.providers.find(p => p.id === "taptap-send");
  assert.equal(taptap.apiIntegrationStatus, "requires-partnership");
  assert.equal(taptap.sendingCountries, "unknown");
});

// 13. Availability reason classification
await test("distinguishes route-not-supported vs provider-api-unavailable vs invalid-currency-combination", async () => {
  const emptyFn = async (url) => url.includes("api.wise.com") ? mockResp({ sourceCurrency: "QAR", targetCurrency: "NPR", providers: [] }) : mockResp([]);
  const r1 = await Engine.compare({ sendCountry: "QA", receiveCountry: "NP", sourceCurrency: "QAR", targetCurrency: "NPR", sendAmount: 1000 }, { forceBrowser: true, fetchFn: emptyFn, bypassCache: true });
  assert.equal(r1.availabilityReason, "route-not-supported");

  const failFn = async (url) => url.includes("api.wise.com") ? mockResp({}, 503) : mockResp([]);
  const r2 = await Engine.compare({ sendCountry: "US", receiveCountry: "NP", sourceCurrency: "USD", targetCurrency: "NPR", sendAmount: 1000 }, { forceBrowser: true, fetchFn: failFn, bypassCache: true, backoffMs: 5 });
  assert.equal(r2.availabilityReason, "provider-api-unavailable");

  const r3 = await Engine.compare({ sendCountry: "US", receiveCountry: "US", sourceCurrency: "USD", targetCurrency: "USD", sendAmount: 1000 }, { forceBrowser: true, fetchFn: emptyFn, bypassCache: true });
  assert.equal(r3.availabilityReason, "invalid-currency-combination");
});

console.log("\nSummary: " + passed + " passed, " + failed + " failed");
if (failed > 0) process.exit(1);
