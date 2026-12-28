/*
 * SendRate Global — Browser Multi-Source Live Quote Engine.
 * Supports:
 *   1. Secure server-side API (SENDRATE_CONFIG.quoteApi + "/api/v1/quotes") when configured.
 *   2. Direct CORS-safe live browser adapters in parallel (Wise Comparison API v4,
 *      Bank of Canada Official Daily FX, Frankfurter API v2) with source-specific TTL
 *      caching, retry with backoff, and strict data-type labeling.
 */
(function () {
  "use strict";
  var CFG = window.SENDRATE_CONFIG || {};
  var CACHE_PREFIX = "sr:qe:v1:";
  var memCache = {};

  var BOC_SUPPORTED = {
    AUD: 1, BRL: 1, CAD: 1, CHF: 1, CNY: 1, EUR: 1, GBP: 1, HKD: 1,
    IDR: 1, INR: 1, JPY: 1, KRW: 1, MXN: 1, NOK: 1, NZD: 1, PEN: 1,
    SAR: 1, SEK: 1, SGD: 1, TRY: 1, TWD: 1, USD: 1, ZAR: 1
  };

  function nowIso() {
    return new Date().toISOString();
  }

  function safeUrl(u) {
    if (!u || typeof u !== "string") return "";
    try {
      var p = new URL(u);
      return p.protocol === "https:" ? p.href : "";
    } catch (e) {
      return "";
    }
  }

  function providerUrl(alias) {
    var links = CFG.providerLinks || {};
    return safeUrl(links[String(alias || "").toLowerCase()] || "");
  }

  function parseIsoDurationMinutes(v) {
    var m = /^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?)?$/.exec(v || "");
    if (!m) return null;
    var d = +(m[1] || 0), h = +(m[2] || 0), min = +(m[3] || 0), sec = +(m[4] || 0);
    if (!d && !h && !min && !sec && String(v).indexOf("0") === -1) return null;
    return Math.round((d * 1440 + h * 60 + min + sec / 60) * 100) / 100;
  }

  function formatDelivery(mins) {
    if (mins === null || mins === undefined) return "Not disclosed";
    if (mins < 1) return "Under 1 min";
    if (mins < 60) return Math.round(mins) + " min";
    if (mins < 2880) return Math.round(mins / 60) + " h";
    return Math.round(mins / 1440) + " days";
  }

  function recalculatePayout(sendAmount, fee, rate) {
    var net = Math.max(0, Number(sendAmount) - Math.max(0, Number(fee)));
    return Math.round(net * Number(rate) * 100) / 100;
  }

  function cacheGet(key, allowStale) {
    var entry = memCache[key];
    if (!entry) {
      try {
        var raw = localStorage.getItem(CACHE_PREFIX + key);
        if (raw) entry = JSON.parse(raw);
      } catch (e) {}
    }
    if (!entry || !entry.at) return null;
    var age = Date.now() - entry.at;
    if (age <= entry.ttl) return { value: entry.value, at: entry.at, stale: false };
    if (allowStale) return { value: entry.value, at: entry.at, stale: true };
    return null;
  }

  function cacheSet(key, value, ttlMs) {
    var rec = { value: value, at: Date.now(), ttl: ttlMs };
    memCache[key] = rec;
    try {
      localStorage.setItem(CACHE_PREFIX + key, JSON.stringify(rec));
    } catch (e) {}
  }

  function fetchJsonWithRetry(url, retries, timeoutMs) {
    var maxRetries = typeof retries === "number" ? retries : 1;
    var timeout = timeoutMs || 9000;
    function attempt(n) {
      var ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
      var timer = ctrl ? setTimeout(function () { ctrl.abort(); }, timeout) : null;
      return fetch(url, ctrl ? { signal: ctrl.signal } : undefined).then(function (r) {
        if (timer) clearTimeout(timer);
        if (!r.ok) {
          var err = new Error("HTTP " + r.status);
          err.status = r.status;
          throw err;
        }
        return r.json();
      }).catch(function (err) {
        if (timer) clearTimeout(timer);
        var st = err && err.status;
        if (n < maxRetries && st !== 400 && st !== 401 && st !== 403 && st !== 404 && st !== 429) {
          return new Promise(function (resolve) {
            setTimeout(resolve, 350 * Math.pow(2, n));
          }).then(function () { return attempt(n + 1); });
        }
        throw err;
      });
    }
    return attempt(0);
  }

  function markCached(items, cachedAtIso, ttlSec) {
    return (items || []).map(function (q) {
      var copy = Object.assign({}, q);
      if (copy.dataType === "live_provider_quote" || copy.dataType === "bank_transfer_quote") {
        copy.freshness = "cached";
        copy.notes = (copy.notes ? copy.notes + " " : "") + "Served from " + Math.round(ttlSec / 60) + "-min cache (collected " + cachedAtIso + ").";
      }
      return copy;
    });
  }

  function runCachedAdapter(adapter, req, bypassCache) {
    var started = Date.now();
    var key = adapter.cacheKey(req);
    var ttlMs = adapter.cacheTtlSeconds * 1000;

    if (!bypassCache) {
      var hit = cacheGet(key, false);
      if (hit) {
        var atIso = new Date(hit.at).toISOString();
        var cq = markCached(hit.value.quotes, atIso, adapter.cacheTtlSeconds);
        var cr = markCached(hit.value.referenceRates, atIso, adapter.cacheTtlSeconds);
        return Promise.resolve({
          quotes: cq,
          referenceRates: cr,
          status: {
            adapterId: adapter.id,
            label: adapter.label,
            category: adapter.category,
            status: "cached",
            quoteCount: cq.length + cr.length,
            retrievedAt: atIso,
            cacheTtlSeconds: adapter.cacheTtlSeconds,
            latencyMs: Date.now() - started,
            detail: "Served from browser cache (" + hit.value.detail + ")",
            sourceUrl: adapter.sourceUrl
          }
        });
      }
    }

    return adapter.fetchLive(req).then(function (res) {
      cacheSet(key, res, ttlMs);
      var count = res.quotes.length + res.referenceRates.length;
      return {
        quotes: res.quotes,
        referenceRates: res.referenceRates,
        status: {
          adapterId: adapter.id,
          label: adapter.label,
          category: adapter.category,
          status: count > 0 ? "ok" : "empty",
          quoteCount: count,
          retrievedAt: nowIso(),
          cacheTtlSeconds: adapter.cacheTtlSeconds,
          latencyMs: Date.now() - started,
          detail: res.detail,
          sourceUrl: adapter.sourceUrl
        }
      };
    }).catch(function (err) {
      var stale = cacheGet(key, true);
      if (stale) {
        var staleIso = new Date(stale.at).toISOString();
        var sq = markCached(stale.value.quotes, staleIso, adapter.cacheTtlSeconds);
        var sr = markCached(stale.value.referenceRates, staleIso, adapter.cacheTtlSeconds);
        return {
          quotes: sq,
          referenceRates: sr,
          status: {
            adapterId: adapter.id,
            label: adapter.label,
            category: adapter.category,
            status: "cached",
            quoteCount: sq.length + sr.length,
            retrievedAt: staleIso,
            cacheTtlSeconds: adapter.cacheTtlSeconds,
            latencyMs: Date.now() - started,
            detail: "Live request failed (" + (err && err.message || "error") + "); using cached copy.",
            sourceUrl: adapter.sourceUrl
          }
        };
      }
      var isRl = err && err.status === 429;
      return {
        quotes: [],
        referenceRates: [],
        status: {
          adapterId: adapter.id,
          label: adapter.label,
          category: adapter.category,
          status: isRl ? "rate_limited" : "error",
          quoteCount: 0,
          retrievedAt: nowIso(),
          cacheTtlSeconds: adapter.cacheTtlSeconds,
          latencyMs: Date.now() - started,
          detail: (err && err.message) ? String(err.message) : "Upstream request failed",
          sourceUrl: adapter.sourceUrl
        }
      };
    });
  }

  // Adapter 1: Wise Comparison API v4 (transfer services + customer bank wire quotes)
  var wiseAdapter = {
    id: "wise_comparison_v4",
    label: "Wise Comparison API v4",
    category: "provider_aggregator",
    cacheTtlSeconds: 300,
    sourceUrl: CFG.comparisonApi || "https://api.wise.com/v4/comparisons",
    cacheKey: function (req) {
      return "wise:" + req.sendCountry + ":" + req.receiveCountry + ":" + req.sourceCurrency + ":" + req.targetCurrency + ":" + req.sendAmount;
    },
    fetchLive: function (req) {
      var url = this.sourceUrl + "?sourceCurrency=" + encodeURIComponent(req.sourceCurrency)
        + "&targetCurrency=" + encodeURIComponent(req.targetCurrency)
        + "&sendAmount=" + encodeURIComponent(req.sendAmount)
        + "&sourceCountry=" + encodeURIComponent(req.sendCountry)
        + "&targetCountry=" + encodeURIComponent(req.receiveCountry);
      var excluded = (CFG.excludedAliases || ["instarem"]).map(function (x) { return String(x).toLowerCase(); });
      return fetchJsonWithRetry(url, 1, 9000).then(function (data) {
        var quotes = [];
        var retrieved = nowIso();
        var providers = (data && Array.isArray(data.providers)) ? data.providers : [];
        providers.forEach(function (p) {
          if (!p || typeof p !== "object") return;
          var alias = typeof p.alias === "string" ? p.alias.toLowerCase() : "";
          if (!alias || excluded.indexOf(alias) !== -1) return;
          var name = typeof p.name === "string" && p.name.trim() ? p.name.trim() : alias;
          var rawQuotes = Array.isArray(p.quotes) ? p.quotes : [];
          var isBankProv = String(p.type || "").toLowerCase() === "bank";
          var XOOM_SEND = ["US", "CA", "GB", "DE", "FR", "ES", "IT", "NL", "IE", "BE", "AT", "PT"];
          var OFX_SEND = ["US", "GB", "CA", "AU", "NZ", "SG", "HK", "DE", "FR", "ES", "IT", "NL", "IE"];
          var ok = rawQuotes.filter(function (x) {
            if (!x || typeof x !== "object"
              || !(Number(x.receivedAmount) > 0)
              || !(Number(x.rate) > 0)
              || !(Number(x.fee) >= 0)) {
              return false;
            }
            if (x.sourceCountry != null && typeof x.sourceCountry !== "string") return false;
            if (x.targetCountry != null && typeof x.targetCountry !== "string") return false;
            var scVal = typeof x.sourceCountry === "string" && x.sourceCountry.trim() ? x.sourceCountry.trim().toUpperCase() : null;
            var tcVal = typeof x.targetCountry === "string" && x.targetCountry.trim() ? x.targetCountry.trim().toUpperCase() : null;
            if (scVal === req.sendCountry && tcVal === req.receiveCountry) return true;
            if (isBankProv && scVal === req.sendCountry && tcVal === null) return true;
            if (alias === "xoom" && scVal === null && tcVal === req.receiveCountry && XOOM_SEND.indexOf(req.sendCountry) !== -1) return true;
            if (alias === "ofx" && scVal === null && tcVal === null && OFX_SEND.indexOf(req.sendCountry) !== -1) return true;
            if (!isBankProv && scVal === null && tcVal === null && ["monese", "revolut", "paypal", "skrill"].indexOf(alias) !== -1) return true;
            return false;
          }).sort(function (a, b) { return Number(b.receivedAmount) - Number(a.receivedAmount); });
          if (!ok.length) return;
          var best = ok[0];
          var isBank = p.type === "bank";
          var rate = Number(best.rate);
          var fee = Number(best.fee);
          var recv = Math.round(Number(best.receivedAmount) * 100) / 100;
          var recalc = recalculatePayout(req.sendAmount, fee, rate);
          var dur = best.deliveryEstimation && best.deliveryEstimation.duration;
          var isoMin = dur && typeof dur.min === "string" ? dur.min : null;
          var minM = parseIsoDurationMinutes(isoMin);
          var maxM = parseIsoDurationMinutes(dur && typeof dur.max === "string" ? dur.max : null);
          var collected = (typeof best.dateCollected === "string" && best.dateCollected) ? best.dateCollected : retrieved;
          quotes.push({
            id: "wise_v4:" + alias,
            alias: alias,
            name: name,
            institutionType: isBank ? "bank" : "money_transfer",
            corridor: {
              sendCountry: req.sendCountry,
              receiveCountry: req.receiveCountry,
              sourceCurrency: req.sourceCurrency,
              targetCurrency: req.targetCurrency
            },
            sendAmount: req.sendAmount,
            exchangeRate: rate,
            transferFee: fee,
            feeCurrency: req.sourceCurrency,
            totalCost: req.sendAmount,
            amountConverted: Math.max(0, Math.round((req.sendAmount - fee) * 100) / 100),
            feeMode: "included_in_send",
            recipientGets: recv,
            recalculatedRecipientGets: recalc,
            payoutMethod: "provider_quoted",
            deliveryEstimate: {
              label: formatDelivery(minM),
              minMinutes: minM,
              maxMinutes: maxM,
              isoDuration: isoMin
            },
            paymentMethod: req.paymentMethod || "bank",
            dataType: isBank ? "bank_transfer_quote" : "live_provider_quote",
            freshness: "live",
            source: "Wise Comparison API v4",
            sourceUrl: wiseAdapter.sourceUrl,
            officialUrl: providerUrl(alias),
            retrievedAt: retrieved,
            quoteTimestamp: collected,
            notes: isBank
              ? "Customer bank wire quote collected via Wise Comparison API v4. Intermediary fees may vary by account tier."
              : "Country-verified transfer quote collected via Wise Comparison API v4.",
            logos: (p.logos && typeof p.logos === "object") ? p.logos : null
          });
        });
        var bankN = quotes.filter(function (q) { return q.institutionType === "bank"; }).length;
        var trN = quotes.length - bankN;
        return {
          quotes: quotes,
          referenceRates: [],
          detail: quotes.length
            ? "Returned " + quotes.length + " verified quote(s) (" + trN + " transfer, " + bankN + " bank)."
            : "No country-verified quotes for " + req.sendCountry + " → " + req.receiveCountry + "."
        };
      });
    }
  };

  // Adapter 2: Bank of Canada Valet API (Official Central Bank Published Daily FX)
  var bocAdapter = {
    id: "bank_of_canada_valet",
    label: "Bank of Canada (Official Daily FX)",
    category: "official_central_bank",
    cacheTtlSeconds: 3600,
    sourceUrl: CFG.bankOfCanadaApi || "https://www.bankofcanada.ca/valet/observations",
    cacheKey: function (req) {
      return "boc:" + req.sourceCurrency + ":" + req.targetCurrency;
    },
    fetchLive: function (req) {
      var sc = req.sourceCurrency, tc = req.targetCurrency;
      if (sc === tc || !BOC_SUPPORTED[sc] || !BOC_SUPPORTED[tc]) {
        return Promise.resolve({
          quotes: [],
          referenceRates: [],
          detail: "Pair " + sc + "/" + tc + " not published in Bank of Canada daily series."
        });
      }
      var series = [];
      if (sc !== "CAD") series.push("FX" + sc + "CAD");
      if (tc !== "CAD") series.push("FX" + tc + "CAD");
      var url = this.sourceUrl + "/" + series.join(",") + "/json?recent=1";
      return fetchJsonWithRetry(url, 1, 7000).then(function (data) {
        var obsList = (data && Array.isArray(data.observations)) ? data.observations : [];
        var obs = obsList.length ? obsList[obsList.length - 1] : null;
        if (!obs || typeof obs !== "object") {
          return { quotes: [], referenceRates: [], detail: "No Bank of Canada observation returned." };
        }
        var pubDate = typeof obs.d === "string" ? obs.d : "";
        var srcCad = sc === "CAD" ? 1 : Number(obs["FX" + sc + "CAD"] && obs["FX" + sc + "CAD"].v);
        var dstCad = tc === "CAD" ? 1 : Number(obs["FX" + tc + "CAD"] && obs["FX" + tc + "CAD"].v);
        if (!(srcCad > 0 && dstCad > 0)) {
          return { quotes: [], referenceRates: [], detail: "Missing Bank of Canada observation for " + sc + "/" + tc + "." };
        }
        var rate = Math.round((srcCad / dstCad) * 1000000) / 1000000;
        var payout = recalculatePayout(req.sendAmount, 0, rate);
        var retrieved = nowIso();
        var isCross = sc !== "CAD" && tc !== "CAD";
        return {
          quotes: [],
          referenceRates: [{
            id: "boc:" + sc + "_" + tc,
            alias: "bank-of-canada",
            name: "Bank of Canada (Official Published Rate)",
            institutionType: "central_bank",
            corridor: {
              sendCountry: req.sendCountry,
              receiveCountry: req.receiveCountry,
              sourceCurrency: sc,
              targetCurrency: tc
            },
            sendAmount: req.sendAmount,
            exchangeRate: rate,
            transferFee: 0,
            feeCurrency: sc,
            recipientGets: payout,
            recalculatedRecipientGets: payout,
            payoutMethod: "official_rate_reference",
            deliveryEstimate: { label: "Official benchmark", minMinutes: null, maxMinutes: null, isoDuration: null },
            paymentMethod: "benchmark",
            dataType: "official_bank_published_rate",
            freshness: "official_published",
            source: "Bank of Canada (Official Daily FX)",
            sourceUrl: url,
            officialUrl: "https://www.bankofcanada.ca/rates/exchange/daily-exchange-rates/",
            retrievedAt: retrieved,
            quoteTimestamp: pubDate || retrieved,
            notes: "Official Bank of Canada business-day rate (" + pubDate + "), "
              + (isCross ? "computed via CAD cross-rate. " : "published directly. ")
              + "Benchmark only — commercial banks add spread and wire fees."
          }],
          detail: "Official Bank of Canada daily rate (" + pubDate + ")."
        };
      });
    }
  };

  // Adapter 3: Frankfurter API v2 (Indicative Market Reference)
  var frankfurterAdapter = {
    id: "frankfurter_v2",
    label: "Frankfurter API v2 (Indicative Reference)",
    category: "market_reference",
    cacheTtlSeconds: 3600,
    sourceUrl: CFG.ratesApi || "https://api.frankfurter.dev/v2/rates",
    cacheKey: function (req) {
      return "frankfurter:" + req.sourceCurrency + ":" + req.targetCurrency;
    },
    fetchLive: function (req) {
      if (req.sourceCurrency === req.targetCurrency) {
        return Promise.resolve({ quotes: [], referenceRates: [], detail: "Same currency pair." });
      }
      var url = this.sourceUrl + "?base=" + encodeURIComponent(req.sourceCurrency) + "&quotes=" + encodeURIComponent(req.targetCurrency);
      return fetchJsonWithRetry(url, 1, 8000).then(function (data) {
        var row = Array.isArray(data) && data[0];
        var rate = row ? Number(row.rate) : 0;
        if (!(rate > 0)) {
          return { quotes: [], referenceRates: [], detail: "No reference rate returned." };
        }
        var pubDate = typeof row.date === "string" ? row.date : "";
        var payout = recalculatePayout(req.sendAmount, 0, rate);
        var retrieved = nowIso();
        return {
          quotes: [],
          referenceRates: [{
            id: "frankfurter:" + req.sourceCurrency + "_" + req.targetCurrency,
            alias: "frankfurter",
            name: "Frankfurter Central-Bank Blend",
            institutionType: "central_bank",
            corridor: {
              sendCountry: req.sendCountry,
              receiveCountry: req.receiveCountry,
              sourceCurrency: req.sourceCurrency,
              targetCurrency: req.targetCurrency
            },
            sendAmount: req.sendAmount,
            exchangeRate: rate,
            transferFee: 0,
            feeCurrency: req.sourceCurrency,
            recipientGets: payout,
            recalculatedRecipientGets: payout,
            payoutMethod: "official_rate_reference",
            deliveryEstimate: { label: "Indicative reference", minMinutes: null, maxMinutes: null, isoDuration: null },
            paymentMethod: "benchmark",
            dataType: "indicative_market_reference",
            freshness: "indicative",
            source: "Frankfurter API v2",
            sourceUrl: frankfurterAdapter.sourceUrl,
            officialUrl: "https://frankfurter.dev/",
            retrievedAt: retrieved,
            quoteTimestamp: pubDate || retrieved,
            notes: "Indicative central-bank blend reference rate (" + pubDate + "). Not a customer transfer quote."
          }],
          detail: "Indicative reference rate (" + pubDate + ")."
        };
      });
    }
  };

  function runBrowserAdapters(req, bypassCache, backendFallbackNote) {
    var adapters = [wiseAdapter, bocAdapter, frankfurterAdapter];
    return Promise.all(adapters.map(function (a) { return runCachedAdapter(a, req, bypassCache); })).then(function (results) {
      var quotes = [];
      var refs = [];
      var statuses = [];
      if (backendFallbackNote) {
        statuses.push(backendFallbackNote);
      }
      results.forEach(function (r) {
        statuses.push(r.status);
        quotes = quotes.concat(r.quotes);
        refs = refs.concat(r.referenceRates);
      });
      quotes.sort(function (a, b) { return b.recipientGets - a.recipientGets; });
      var bankCount = quotes.filter(function (q) { return q.institutionType === "bank"; }).length;
      var best = quotes[0] || null;
      var worst = quotes.length >= 2 ? quotes[quotes.length - 1] : null;
      return {
        corridor: req,
        generatedAt: nowIso(),
        mode: "browser_multi_source",
        summary: {
          totalQuotes: quotes.length,
          transferServiceCount: quotes.length - bankCount,
          bankCount: bankCount,
          bestQuote: best,
          payoutGapVsLowest: (best && worst) ? Math.round((best.recipientGets - worst.recipientGets) * 100) / 100 : null
        },
        quotes: quotes,
        referenceRates: refs,
        sourceStatuses: statuses
      };
    });
  }

  function compare(req, opts) {
    var bypass = !!(opts && opts.bypassCache);
    var apiBase = typeof CFG.quoteApi === "string" ? CFG.quoteApi.trim().replace(/\/+$/, "") : "";
    if (apiBase) {
      var url = apiBase + "/api/v1/quotes?send=" + encodeURIComponent(req.sendCountry)
        + "&receive=" + encodeURIComponent(req.receiveCountry)
        + "&amount=" + encodeURIComponent(req.sendAmount)
        + "&sc=" + encodeURIComponent(req.sourceCurrency)
        + "&tc=" + encodeURIComponent(req.targetCurrency)
        + "&paymentMethod=" + encodeURIComponent(req.paymentMethod || "bank")
        + (bypass ? "&refresh=1" : "");
      return fetchJsonWithRetry(url, 0, 9000).then(function (data) {
        if (data && Array.isArray(data.quotes) && Array.isArray(data.sourceStatuses)) {
          data.mode = "server_api";
          return data;
        }
        throw new Error("Unexpected server API response");
      }).catch(function (err) {
        return runBrowserAdapters(req, bypass, {
          adapterId: "server_api",
          label: "SendRate Server API",
          category: "backend",
          status: "error",
          quoteCount: 0,
          retrievedAt: nowIso(),
          cacheTtlSeconds: 0,
          latencyMs: 0,
          detail: "Server API unreachable (" + (err && err.message || "error") + "); fell back to direct browser adapters.",
          sourceUrl: apiBase
        });
      });
    }
    return runBrowserAdapters(req, bypass, null);
  }

  function getCached(req) {
    var w = cacheGet(wiseAdapter.cacheKey(req), false);
    if (!w || !w.value || !Array.isArray(w.value.quotes) || !w.value.quotes.length) return null;
    var atIso = new Date(w.at).toISOString();
    var quotes = markCached(w.value.quotes, atIso, wiseAdapter.cacheTtlSeconds)
      .sort(function (a, b) { return b.recipientGets - a.recipientGets; });
    var refs = [];
    var boc = cacheGet(bocAdapter.cacheKey(req), false);
    if (boc && boc.value && boc.value.referenceRates) refs = refs.concat(boc.value.referenceRates);
    var fr = cacheGet(frankfurterAdapter.cacheKey(req), false);
    if (fr && fr.value && fr.value.referenceRates) refs = refs.concat(fr.value.referenceRates);
    return { corridor: req, generatedAt: atIso, mode: "cached_instant", quotes: quotes, referenceRates: refs, sourceStatuses: [] };
  }

  window.SENDRATE_ENGINE = {
    compare: compare,
    getCached: getCached,
    recalculatePayout: recalculatePayout
  };
})();
