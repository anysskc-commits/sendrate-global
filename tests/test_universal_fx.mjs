// Universal FX engine tests: live verification of 20 required pairs + deterministic edge cases.
import { createRequire } from "node:module";
import assert from "node:assert/strict";

const require = createRequire(import.meta.url);
const FX = require("../web/fx-engine.js");

let passed = 0;
let failed = 0;
const failures = [];
function check(name, cond, detail = "") {
  if (cond) { passed++; console.log("PASS " + name + (detail ? " - " + detail : "")); }
  else { failed++; failures.push(name); console.log("FAIL " + name + (detail ? " - " + detail : "")); }
}

function memStorage() {
  const m = new Map();
  return {
    getItem: (k) => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => { m.set(k, String(v)); },
    removeItem: (k) => { m.delete(k); },
  };
}

function jsonResponse(body, status = 200) {
  return { ok: status >= 200 && status < 300, status, json: async () => body };
}

const PAIRS = [
  ["USD", "NPR"], ["NPR", "USD"], ["QAR", "NPR"], ["NPR", "QAR"], ["USD", "EUR"],
  ["EUR", "GBP"], ["GBP", "USD"], ["USD", "INR"], ["INR", "JPY"], ["AED", "MYR"],
  ["MYR", "AED"], ["CAD", "AUD"], ["AUD", "CAD"], ["SGD", "THB"], ["THB", "SGD"],
  ["CHF", "ZAR"], ["SAR", "PHP"], ["BDT", "KWD"], ["JPY", "EUR"], ["NZD", "CAD"],
];

const CURRENCIES = ["USD","EUR","GBP","NPR","QAR","AED","MYR","SAR","PHP","BDT","KWD","CHF","ZAR","SGD","THB","NZD","CAD","AUD","INR","JPY"];

// ---------- Deterministic mock providers ----------
// Rates expressed as units per USD.
const USD_RATES = {
  USD: 1, EUR: 0.92, GBP: 0.78, JPY: 150, NPR: 148.88, INR: 93, QAR: 3.64, AED: 3.6725,
  MYR: 4.45, SAR: 3.75, PHP: 58.5, BDT: 122, KWD: 0.307, CHF: 0.88, ZAR: 18.2, SGD: 1.34,
  THB: 34.5, NZD: 1.7, CAD: 1.4, AUD: 1.52,
};

function makeMock(cfg = {}) {
  const calls = [];
  const fkDate = cfg.fkDate || "2026-12-28";
  const erDate = cfg.erDate || "2026-12-28";
  const fkMissing = new Set(cfg.fkMissing || []);
  const erMissing = new Set(cfg.erMissing || []);
  const fetchMock = async (url, init) => {
    calls.push(url);
    const u = new URL(url);
    const isFk = u.hostname === "api.frankfurter.dev";
    const isEr = u.hostname === "open.er-api.com";
    const mode = isFk ? (cfg.primary || "ok") : isEr ? (cfg.secondary || "ok") : "ok";
    if (mode === "down") return jsonResponse({ error: "unavailable" }, 503);
    if (mode === "timeout") {
      return new Promise((_, reject) => {
        const err = new Error("aborted");
        err.name = "AbortError";
        if (init && init.signal) init.signal.addEventListener("abort", () => reject(err));
        // never resolves otherwise; engine timeout rejects
      });
    }
    if (mode === "network") throw new TypeError("fetch failed");
    if (isFk && u.pathname === "/v2/currencies") {
      return jsonResponse(CURRENCIES.map((c) => ({ iso_code: c, name: c, type: "currency" })));
    }
    if (isFk && u.pathname === "/v2/rates") {
      const base = u.searchParams.get("base");
      const quotes = (u.searchParams.get("quotes") || "").split(",").filter(Boolean);
      if (!(base in USD_RATES) || fkMissing.has(base)) return jsonResponse({ status: 422, message: "invalid currency: " + base }, 422);
      const rows = [];
      for (const q of quotes) {
        if (!(q in USD_RATES) || fkMissing.has(q)) return jsonResponse({ status: 422, message: "invalid currency: " + q }, 422);
        const date = (cfg.fkDates && cfg.fkDates[q]) || fkDate;
        rows.push({ date, base, quote: q, rate: USD_RATES[q] / USD_RATES[base] });
      }
      return jsonResponse(rows);
    }
    if (isEr) {
      const base = decodeURIComponent(u.pathname.split("/").pop());
      if (!(base in USD_RATES) || erMissing.has(base)) return jsonResponse({ result: "error", "error-type": "unsupported-code" });
      const rates = {};
      for (const [k, v] of Object.entries(USD_RATES)) if (!erMissing.has(k)) rates[k] = v / USD_RATES[base];
      const d = new Date(erDate + "T00:02:31Z");
      return jsonResponse({ result: "success", time_last_update_unix: Math.floor(d.getTime() / 1000), time_last_update_utc: d.toUTCString(), base_code: base, rates });
    }
    return jsonResponse({}, 404);
  };
  return { fetchMock, calls };
}

function engine(cfg = {}, storage = memStorage()) {
  const mock = makeMock(cfg);
  const e = FX.createEngine({ fetch: mock.fetchMock, storage, timeoutMs: cfg.timeoutMs || 200, now: () => new Date("2026-12-28T12:00:00Z") });
  return { e, calls: mock.calls, storage };
}

async function livePairs() {
  console.log("\n== Live verification of 20 required pairs ==");
  const e = FX.createEngine({ storage: memStorage() });
  const results = {};
  for (const [a, b] of PAIRS) {
    let r;
    try { r = await e.convert(1000, a, b); } catch (err) { r = { ok: false, errorCode: String(err) }; }
    results[a + b] = r;
    check(`live ${a} → ${b}`, r.ok && r.rate > 0 && isFinite(r.convertedAmount) && Math.abs(r.convertedAmount - 1000 * r.rate) < 1e-6 && !r.isStale,
      r.ok ? `rate=${r.rate} method=${r.method} source=${r.source} date=${r.date}` : `${r.errorCode}: ${r.message}`);
  }
  console.log("\n== Reverse-conversion reciprocal consistency (live) ==");
  for (let i = 0; i < PAIRS.length; i++) {
    const [a, b] = PAIRS[i];
    const rev = PAIRS.find(([x, y]) => x === b && y === a);
    if (!rev) continue;
    const f = results[a + b], rr = results[b + a];
    if (!f || !rr || !f.ok || !rr.ok) { check(`reciprocal ${a}/${b}`, false, "missing live result"); continue; }
    const prod = f.rate * rr.rate;
    check(`reciprocal ${a}→${b} × ${b}→${a} ≈ 1`, Math.abs(prod - 1) < 0.01, `product=${prod.toFixed(6)}`);
  }
  const cat = await e.loadSupportedCurrencies();
  const codes = new Set(cat.currencies.map((c) => c.code));
  const missing = [...new Set(PAIRS.flat())].filter((c) => !codes.has(c));
  check("live dynamic currency catalog covers all required currencies", cat.dynamic && missing.length === 0, `catalog=${cat.currencies.length} missing=${missing.join(",") || "none"}`);
}

async function edgeCases() {
  console.log("\n== Edge case 1: same-currency conversion ==");
  {
    const { e, calls } = engine();
    const r = await e.convert("250.50", "usd", "USD");
    check("USD → USD returns 1:1", r.ok && r.rate === 1 && r.convertedAmount === 250.5 && r.method === "same-currency" && r.source === "Same currency (1:1)" && !r.isStale, JSON.stringify(r));
    check("same-currency makes no provider request", calls.length === 0);
  }

  console.log("\n== Edge case 2: missing / unsupported pair ==");
  {
    const { e } = engine();
    const r = await e.convert(100, "USD", "ZZZ");
    check("USD → ZZZ returns UNSUPPORTED_PAIR without a rate", !r.ok && r.errorCode === "UNSUPPORTED_PAIR" && r.rate === undefined, JSON.stringify(r));
    const r2 = await e.convert(100, "", "NPR");
    check("empty currency rejected", !r2.ok && r2.errorCode === "INVALID_CURRENCY", JSON.stringify(r2));
    const r3 = await e.convert(100, "US", "NPR");
    check("malformed currency code rejected", !r3.ok && r3.errorCode === "INVALID_CURRENCY");
  }
  {
    // Known-format code that providers reject (catalog says supported? AAA not in catalog)
    const { e } = engine();
    const r = await e.convert(100, "AAA", "EUR");
    check("unknown code AAA → EUR is not fabricated", !r.ok && r.rate === undefined, JSON.stringify(r));
  }

  console.log("\n== Edge case 3: provider outage & cross-rate ==");
  {
    const { e } = engine({ primary: "down" });
    const r = await e.convert(1000, "QAR", "NPR");
    check("primary 503 → secondary direct succeeds", r.ok && r.method === "direct-secondary" && r.source === "ExchangeRate-API Open" && Math.abs(r.rate - USD_RATES.NPR / USD_RATES.QAR) < 1e-9, JSON.stringify({ rate: r.rate, method: r.method, source: r.source }));
  }
  {
    // Primary lacks the pair (partial), secondary direct lacks it too, USD legs available -> cross-rate
    const { e } = engine({ fkMissing: [], erMissing: [], primary: "ok" });
    // Force direct endpoints to miss by making direct base lookups unsupported while USD legs work:
    // simulate by marking nothing missing but intercepting direct QAR base on both providers.
    const storage = memStorage();
    const base = makeMock({});
    const fetchPartial = async (url, init) => {
      const u = new URL(url);
      if (u.hostname === "api.frankfurter.dev" && u.pathname === "/v2/rates" && u.searchParams.get("base") === "QAR") {
        return jsonResponse({ status: 422, message: "invalid currency: QAR" }, 422);
      }
      if (u.hostname === "open.er-api.com" && u.pathname.endsWith("/QAR")) {
        return jsonResponse({ result: "error", "error-type": "unsupported-code" });
      }
      return base.fetchMock(url, init);
    };
    const e2 = FX.createEngine({ fetch: fetchPartial, storage, timeoutMs: 200, now: () => new Date("2026-12-28T12:00:00Z") });
    const r = await e2.convert(1000, "QAR", "NPR");
    const expected = USD_RATES.NPR / USD_RATES.QAR;
    check("direct unavailable on both → USD cross-rate computed", r.ok && r.isCrossRate === true && r.method === "cross-rate" && r.pivot === "USD" && Math.abs(r.rate - expected) < 1e-9, JSON.stringify({ rate: r.rate, method: r.method, source: r.source, date: r.date }));
    check("cross-rate clearly labelled as calculated", r.ok && /Calculated cross-rate via USD/.test(r.source), r.source);
    void e;
  }
  {
    // Misaligned dates: USD→QAR dated 2026-12-20, USD→NPR dated 2026-12-28 -> reject cross-rate
    const storage = memStorage();
    const base = makeMock({ fkDates: { QAR: "2026-12-20" }, erDate: "2026-12-28" });
    const fetchPartial = async (url, init) => {
      const u = new URL(url);
      if (u.hostname === "api.frankfurter.dev" && u.pathname === "/v2/rates" && u.searchParams.get("base") === "QAR") return jsonResponse({ status: 422 }, 422);
      if (u.hostname === "open.er-api.com" && u.pathname.endsWith("/QAR")) return jsonResponse({ result: "error", "error-type": "unsupported-code" });
      // secondary USD table: make QAR leg old? secondary uses one date for all, so aligned.
      // To make secondary misaligned is impossible within one payload; instead make secondary unavailable so only primary legs (misaligned) remain.
      if (u.hostname === "open.er-api.com") return jsonResponse({}, 503);
      return base.fetchMock(url, init);
    };
    const e = FX.createEngine({ fetch: fetchPartial, storage, timeoutMs: 200, now: () => new Date("2026-12-28T12:00:00Z") });
    const r = await e.convert(1000, "QAR", "NPR");
    check("misaligned cross-rate dates (>1 day) are rejected", !r.ok && r.rate === undefined, JSON.stringify(r));
  }
  {
    // Dates exactly 1 day apart are accepted
    const storage = memStorage();
    const base = makeMock({ fkDates: { QAR: "2026-12-27" } });
    const fetchPartial = async (url, init) => {
      const u = new URL(url);
      if (u.hostname === "api.frankfurter.dev" && u.pathname === "/v2/rates" && u.searchParams.get("base") === "QAR") return jsonResponse({ status: 422 }, 422);
      if (u.hostname === "open.er-api.com") return jsonResponse({}, 503);
      return base.fetchMock(url, init);
    };
    const e = FX.createEngine({ fetch: fetchPartial, storage, timeoutMs: 200 });
    const r = await e.convert(1000, "QAR", "NPR");
    check("cross-rate legs 1 calendar day apart are accepted", r.ok && r.isCrossRate && r.date === "2026-12-27", JSON.stringify({ ok: r.ok, date: r.date, method: r.method }));
  }

  console.log("\n== Edge case 4: network timeout ==");
  {
    const { e } = engine({ primary: "timeout", secondary: "timeout", timeoutMs: 150 });
    const started = Date.now();
    const r = await e.convert(1000, "USD", "NPR");
    const elapsed = Date.now() - started;
    check("timeouts on both providers resolve to PROVIDER_UNAVAILABLE (no cache)", !r.ok && r.errorCode === "PROVIDER_UNAVAILABLE" && r.rate === undefined, `${r.errorCode} in ${elapsed}ms`);
    check("timeout is bounded by AbortController timeout", elapsed < 5000, `${elapsed}ms`);
  }
  {
    const { e } = engine({ primary: "timeout", timeoutMs: 150 });
    const r = await e.convert(1000, "EUR", "GBP");
    check("primary timeout → secondary succeeds", r.ok && r.method === "direct-secondary", JSON.stringify({ method: r.method, rate: r.rate }));
  }
  {
    const { e } = engine({ primary: "network", secondary: "network" });
    const r = await e.convert(1000, "USD", "EUR");
    check("network failure handled cleanly", !r.ok && r.errorCode === "PROVIDER_UNAVAILABLE", JSON.stringify(r));
  }

  console.log("\n== Edge case 5: invalid amounts ==");
  {
    const { e } = engine();
    for (const bad of [0, "0", -100, "-100", "abc", "", "   ", NaN, null, undefined, "12abc", Infinity]) {
      const r = await e.convert(bad, "USD", "NPR");
      check(`invalid amount ${JSON.stringify(bad === undefined ? "undefined" : bad)} rejected`, !r.ok && r.errorCode === "INVALID_AMOUNT", r.errorCode);
    }
    const dec = await e.convert("1,234.56", "USD", "NPR");
    check("decimal amount with thousands separator accepted", dec.ok && Math.abs(dec.amount - 1234.56) < 1e-9 && Math.abs(dec.convertedAmount - 1234.56 * dec.rate) < 1e-6);
    const big = await e.convert("10000000", "USD", "NPR");
    check("large amount 10,000,000 accepted", big.ok && Math.abs(big.convertedAmount - 10000000 * big.rate) < 1e-3);
    const nep = await e.convert("१००", "USD", "NPR");
    check("Nepali digits accepted", nep.ok && nep.amount === 100);
  }

  console.log("\n== Edge case 6: reverse conversions ==");
  {
    const { e } = engine();
    for (const [a, b] of [["QAR", "NPR"], ["NPR", "QAR"], ["BDT", "KWD"], ["JPY", "EUR"]]) {
      const f = await e.convert(100, a, b);
      const r = await e.convert(100, b, a);
      check(`mock reciprocal ${a}/${b}`, f.ok && r.ok && Math.abs(f.rate * r.rate - 1) < 1e-9, f.ok && r.ok ? (f.rate * r.rate).toFixed(12) : "failed");
    }
    const f = await e.convert(100, "QAR", "NPR");
    const back = await e.convert(f.convertedAmount, "NPR", "QAR");
    check("converting back returns the original amount", back.ok && Math.abs(back.convertedAmount - 100) < 1e-6, back.ok ? String(back.convertedAmount) : back.errorCode);
  }

  console.log("\n== Edge case 7: cached-rate stale fallback ==");
  {
    const storage = memStorage();
    const live = engine({}, storage);
    const first = await live.e.convert(1000, "BDT", "KWD");
    check("live rate stored in cache", first.ok && !!storage.getItem("sr_fx_cache_v1:BDT:KWD"), storage.getItem("sr_fx_cache_v1:BDT:KWD"));
    const down = engine({ primary: "down", secondary: "down" }, storage);
    const stale = await down.e.convert(2000, "BDT", "KWD");
    check("both providers fail → cached rate served as stale", stale.ok && stale.isStale === true && stale.rate === first.rate && stale.date === first.date && stale.source === first.source, JSON.stringify({ rate: stale.rate, date: stale.date, isStale: stale.isStale, label: stale.staleLabel }));
    check("stale label preserves original rate date", stale.ok && stale.staleLabel === "Cached (Stale) — original rate date " + first.date, stale.staleLabel);
    check("stale converted amount uses cached rate", stale.ok && Math.abs(stale.convertedAmount - 2000 * first.rate) < 1e-9);
    const none = engine({ primary: "down", secondary: "down" }, storage);
    const miss = await none.e.convert(10, "CHF", "ZAR");
    check("outage with no cached rate → PROVIDER_UNAVAILABLE, no invented rate", !miss.ok && miss.errorCode === "PROVIDER_UNAVAILABLE" && miss.rate === undefined, JSON.stringify(miss));
    const timeoutCached = engine({ primary: "timeout", secondary: "timeout", timeoutMs: 150 }, storage);
    const st2 = await timeoutCached.e.convert(1, "BDT", "KWD");
    check("timeout with cached rate → stale cached fallback", st2.ok && st2.isStale === true && st2.date === first.date);
  }
}

await livePairs();
await edgeCases();
console.log(`\n${passed}/${passed + failed} checks passed`);
if (failed) { console.log("Failures: " + failures.join("; ")); process.exit(1); }
