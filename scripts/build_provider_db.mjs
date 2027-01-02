#!/usr/bin/env node
/**
 * Builds web/providers-db.js from live Wise Comparison API v4 responses across
 * representative global corridors. Records ONLY verified facts observed live;
 * providers without a public unauthenticated API are explicitly marked
 * "requires-partnership" with unknown coverage rather than guessed.
 *
 * Usage: node scripts/build_provider_db.mjs
 */
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const engine = require("../web/quote-engine.js");

const CORRIDORS = [
  // Required 10 + SA->PK + reverses
  { from: "US", to: "JP", sc: "USD", tc: "JPY", amt: 1000 },
  { from: "JP", to: "US", sc: "JPY", tc: "USD", amt: 100000 },
  { from: "AE", to: "NP", sc: "AED", tc: "NPR", amt: 1000 },
  { from: "NP", to: "AE", sc: "NPR", tc: "AED", amt: 100000 },
  { from: "QA", to: "NP", sc: "QAR", tc: "NPR", amt: 1000 },
  { from: "NP", to: "QA", sc: "NPR", tc: "QAR", amt: 100000 },
  { from: "US", to: "NP", sc: "USD", tc: "NPR", amt: 1000 },
  { from: "NP", to: "US", sc: "NPR", tc: "USD", amt: 100000 },
  { from: "US", to: "IN", sc: "USD", tc: "INR", amt: 1000 },
  { from: "IN", to: "US", sc: "INR", tc: "USD", amt: 50000 },
  { from: "GB", to: "IN", sc: "GBP", tc: "INR", amt: 1000 },
  { from: "IN", to: "GB", sc: "INR", tc: "GBP", amt: 50000 },
  { from: "AU", to: "PH", sc: "AUD", tc: "PHP", amt: 1000 },
  { from: "PH", to: "AU", sc: "PHP", tc: "AUD", amt: 50000 },
  { from: "CA", to: "BD", sc: "CAD", tc: "BDT", amt: 1000 },
  { from: "BD", to: "CA", sc: "BDT", tc: "CAD", amt: 100000 },
  { from: "DE", to: "IN", sc: "EUR", tc: "INR", amt: 1000 },
  { from: "IN", to: "DE", sc: "INR", tc: "EUR", amt: 50000 },
  { from: "SA", to: "PK", sc: "SAR", tc: "PKR", amt: 1000 },
  { from: "PK", to: "SA", sc: "PKR", tc: "SAR", amt: 100000 },
  // Additional major global corridors for breadth
  { from: "GB", to: "NP", sc: "GBP", tc: "NPR", amt: 1000 },
  { from: "DE", to: "NP", sc: "EUR", tc: "NPR", amt: 1000 },
  { from: "US", to: "MX", sc: "USD", tc: "MXN", amt: 1000 },
  { from: "US", to: "PH", sc: "USD", tc: "PHP", amt: 1000 },
  { from: "GB", to: "NG", sc: "GBP", tc: "NGN", amt: 1000 },
  { from: "DE", to: "US", sc: "EUR", tc: "USD", amt: 1000 },
  { from: "CA", to: "AU", sc: "CAD", tc: "AUD", amt: 1000 },
  { from: "SG", to: "IN", sc: "SGD", tc: "INR", amt: 1000 },
  { from: "TH", to: "IN", sc: "THB", tc: "INR", amt: 10000 },
  { from: "AU", to: "NP", sc: "AUD", tc: "NPR", amt: 1000 },
];

// Every main sending market against the main receiving countries.
const SEND = { US: "USD", GB: "GBP", AU: "AUD", CA: "CAD", NZ: "NZD", SG: "SGD", HK: "HKD", JP: "JPY", AE: "AED", MY: "MYR", CH: "CHF", SE: "SEK", NO: "NOK", DK: "DKK", PL: "PLN", DE: "EUR", FR: "EUR", ES: "EUR", IT: "EUR", NL: "EUR", IE: "EUR" };
const RECEIVE = { IN: "INR", PH: "PHP", NP: "NPR", PK: "PKR", BD: "BDT", LK: "LKR", MX: "MXN", NG: "NGN", KE: "KES", VN: "VND", ID: "IDR", TH: "THB", CN: "CNY", EG: "EGP", MA: "MAD" };
const seen = new Set(CORRIDORS.map(c => `${c.from}-${c.to}-${c.tc}`));
for (const [from, sc] of Object.entries(SEND)) for (const [to, tc] of Object.entries(RECEIVE)) {
  if (!seen.has(`${from}-${to}-${tc}`)) CORRIDORS.push({ from, to, sc, tc, amt: sc === "JPY" ? 100000 : 1000 });
}

const EXCLUDED = new Set(["instarem"]);
const XOOM_SEND = new Set(["US", "CA", "GB", "DE", "FR", "ES", "IT", "NL", "IE", "BE", "AT", "PT"]);
const OFX_SEND = new Set(["US", "GB", "CA", "AU", "NZ", "SG", "HK", "DE", "FR", "ES", "IT", "NL", "IE"]);

function quoteMatchesCorridor(p, q, c) {
  if (!q || !(Number(q.receivedAmount) > 0) || !(Number(q.rate) > 0) || !(Number(q.fee) >= 0)) return false;
  const alias = String(p.alias || "").toLowerCase();
  const isBank = String(p.type || "").toLowerCase() === "bank";
  const scVal = typeof q.sourceCountry === "string" && q.sourceCountry.trim() ? q.sourceCountry.trim().toUpperCase() : null;
  const tcVal = typeof q.targetCountry === "string" && q.targetCountry.trim() ? q.targetCountry.trim().toUpperCase() : null;
  if (scVal === c.from && tcVal === c.to) return true;
  if (isBank && scVal === c.from && tcVal === null) return true;
  if (alias === "xoom" && scVal === null && tcVal === c.to && XOOM_SEND.has(c.from)) return true;
  if (alias === "ofx" && scVal === null && tcVal === null && OFX_SEND.has(c.from)) return true;
  if (!isBank && scVal === null && tcVal === null && ["monese", "revolut", "paypal", "skrill"].includes(alias)) return true;
  return false;
}

async function probeCorridor(c) {
  const url = `https://api.wise.com/v4/comparisons?sourceCurrency=${c.sc}&targetCurrency=${c.tc}&sendAmount=${c.amt}&sourceCountry=${c.from}&targetCountry=${c.to}`;
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 9000);
  try {
    const res = await fetch(url, { signal: ctrl.signal });
    clearTimeout(timer);
    if (!res.ok) return { corridor: c, ok: false, status: res.status, providers: [] };
    const data = await res.json();
    const providers = Array.isArray(data?.providers) ? data.providers : [];
    const matched = [];
    for (const p of providers) {
      const alias = String(p?.alias || "").toLowerCase();
      if (!alias || EXCLUDED.has(alias) || alias === "taptap-send" || alias === "taptapsend") continue;
      const validQuotes = (Array.isArray(p.quotes) ? p.quotes : []).filter(q => quoteMatchesCorridor(p, q, c));
      if (!validQuotes.length) continue;
      matched.push({
        id: alias,
        name: String(p.name || alias).trim(),
        institutionType: String(p.type || "").toLowerCase() === "bank" ? "bank" : "money_transfer",
        payoutMethods: [...new Set(validQuotes.flatMap(q => engine.extractQuoteMethods(q).payoutMethods))],
      });
    }
    return { corridor: c, ok: true, status: res.status, providers: matched };
  } catch (err) {
    clearTimeout(timer);
    return { corridor: c, ok: false, status: 0, providers: [], error: String(err.message || err) };
  }
}

const verifiedAt = new Date().toISOString();
const provMap = new Map();
let answered = 0;

// Four at a time with a pause in between, to stay light on the source.
for (let i = 0; i < CORRIDORS.length; i += 4) {
  const batch = CORRIDORS.slice(i, i + 4);
  const results = await Promise.all(batch.map(probeCorridor));
  answered += results.filter(r => r.ok).length;
  if (results.some(r => r.status === 429)) throw new Error("The source asked us to slow down. Nothing was written.");
  await new Promise(done => setTimeout(done, 250));
  for (const r of results) {
    const c = r.corridor;
    const key = `${c.from}->${c.to}:${c.sc}->${c.tc}`;
    for (const p of r.providers) {
      if (!provMap.has(p.id)) {
        provMap.set(p.id, {
          id: p.id,
          name: p.name,
          institutionType: p.institutionType,
          sendingCountries: new Set(),
          receivingCountries: new Set(),
          sendingCurrencies: new Set(),
          receivingCurrencies: new Set(),
          verifiedCorridors: new Set(),
          payoutMethods: [],
          deliveryMethods: [],
          apiIntegrationStatus: "live-via-wise-comparison",
          verificationStatus: "verified-live",
          lastVerifiedAt: verifiedAt,
        });
      }
      const entry = provMap.get(p.id);
      for (const method of p.payoutMethods) {
        if (!entry.payoutMethods.includes(method)) entry.payoutMethods.push(method);
        if (!entry.deliveryMethods.includes(method)) entry.deliveryMethods.push(method);
      }
      entry.sendingCountries.add(c.from);
      entry.receivingCountries.add(c.to);
      entry.sendingCurrencies.add(c.sc);
      entry.receivingCurrencies.add(c.tc);
      entry.verifiedCorridors.add(key);
    }
  }
}

// A partial survey would silently drop providers, so it is never written.
if (answered < CORRIDORS.length * 0.95) throw new Error(`Only ${answered} of ${CORRIDORS.length} routes answered. Nothing was written.`);

// Explicitly record major providers that have no open unauthenticated public quote API
const PARTNER_ONLY = [
  { id: "taptap-send", name: "Taptap Send", note: "Public endpoint returns HTTP 400 BAD_HEADER; requires partner/affiliate API credentials." },
  { id: "moneygram", name: "MoneyGram", note: "Direct fee estimator returns HTTP 403 DataDome CAPTCHA; requires MoneyGram Partner API credentials (occasionally surfaced via Wise v4 on select EU corridors)." },
  { id: "ria", name: "Ria Money Transfer", note: "Direct calculator returns HTTP 403 Cloudflare challenge; requires Ria Partner API credentials." },
  { id: "xe", name: "Xe", note: "Direct API returns HTTP 403 without Authorization credentials; requires commercial Xe API key." },
  { id: "revolut", name: "Revolut", note: "Public quote endpoint returns HTTP 401; requires authenticated partner API." },
];

for (const p of PARTNER_ONLY) {
  if (!provMap.has(p.id)) {
    provMap.set(p.id, {
      id: p.id,
      name: p.name,
      institutionType: "money_transfer",
      sendingCountries: null,
      receivingCountries: null,
      sendingCurrencies: null,
      receivingCurrencies: null,
      verifiedCorridors: [],
      payoutMethods: ["unknown"],
      deliveryMethods: ["unknown"],
      apiIntegrationStatus: "requires-partnership",
      verificationStatus: "unverified-no-public-api",
      lastVerifiedAt: verifiedAt,
      note: p.note,
    });
  } else {
    provMap.get(p.id).note = p.note;
  }
}

const providers = Array.from(provMap.values())
  .map(p => ({
    id: p.id,
    name: p.name,
    institutionType: p.institutionType,
    sendingCountries: p.sendingCountries ? Array.from(p.sendingCountries).sort() : "unknown",
    receivingCountries: p.receivingCountries ? Array.from(p.receivingCountries).sort() : "unknown",
    sendingCurrencies: p.sendingCurrencies ? Array.from(p.sendingCurrencies).sort() : "unknown",
    receivingCurrencies: p.receivingCurrencies ? Array.from(p.receivingCurrencies).sort() : "unknown",
    verifiedCorridors: Array.isArray(p.verifiedCorridors) ? p.verifiedCorridors : Array.from(p.verifiedCorridors).sort(),
    payoutMethods: p.payoutMethods,
    deliveryMethods: p.deliveryMethods,
    apiIntegrationStatus: p.apiIntegrationStatus,
    verificationStatus: p.verificationStatus,
    lastVerifiedAt: p.lastVerifiedAt,
    ...(p.note ? { note: p.note } : {}),
  }))
  .sort((a, b) => (b.verifiedCorridors.length - a.verifiedCorridors.length) || a.name.localeCompare(b.name));

const payload = {
  schemaVersion: 1,
  generatedAt: verifiedAt,
  corridorsProbed: CORRIDORS.length,
  source: "Live Wise Comparison API v4 probe (scripts/build_provider_db.mjs)",
  note: "Corridor coverage reflects ONLY verified live responses observed at generatedAt. Final display eligibility is always decided by live validated quotes at query time.",
  providers,
};

const outPath = path.resolve("web/providers-db.js");
const js = `/*
 * SendRate Global — Verified Provider Capability Database.
 * Generated by scripts/build_provider_db.mjs on ${verifiedAt} from live API probes.
 * Do not invent or guess corridor coverage. Final display is always gated on live quotes.
 */
(function (root) {
  "use strict";
  var DB = ${JSON.stringify(payload)};
  if (root) root.SENDRATE_PROVIDERS_DB = DB;
  if (typeof module !== "undefined" && module.exports) module.exports = DB;
})(typeof window !== "undefined" ? window : globalThis);
`;

fs.writeFileSync(outPath, js, "utf8");
console.log(`Wrote ${outPath} (${providers.length} providers, ${CORRIDORS.length} corridors probed)`);
for (const p of providers) {
  console.log(`  - ${p.name} (${p.id}): ${p.apiIntegrationStatus} | ${p.verificationStatus} | ${p.verifiedCorridors.length} verified corridors`);
}
