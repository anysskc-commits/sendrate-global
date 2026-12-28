(function () {
  "use strict";
  var $ = function (i) { return document.getElementById(i); };
  var CFG = window.SENDRATE_CONFIG || {};
  var seq = 0;
  var ALLOWED_LOGO_HOSTS = ["dq8dwmysp7hk1.cloudfront.net", "wise.com"];
  var C = {
    US:"USD", GB:"GBP", CA:"CAD", AU:"AUD", NZ:"NZD",
    DE:"EUR", FR:"EUR", ES:"EUR", IT:"EUR", NL:"EUR", IE:"EUR", PT:"EUR", AT:"EUR", BE:"EUR",
    CH:"CHF", SE:"SEK", NO:"NOK", DK:"DKK", PL:"PLN",
    AE:"AED", SA:"SAR", QA:"QAR", KW:"KWD", OM:"OMR", BH:"BHD",
    JP:"JPY", KR:"KRW", CN:"CNY", HK:"HKD", SG:"SGD", MY:"MYR", TH:"THB", ID:"IDR", PH:"PHP", VN:"VND",
    IN:"INR", NP:"NPR", PK:"PKR", BD:"BDT", LK:"LKR",
    TR:"TRY", EG:"EGP", MA:"MAD", NG:"NGN", GH:"GHS", KE:"KES", ZA:"ZAR",
    BR:"BRL", MX:"MXN", CO:"COP", PE:"PEN", AR:"ARS", CL:"CLP"
  };
  var QUICK = [["US", "NP"], ["US", "IN"], ["TH", "IN"], ["GB", "PH"], ["US", "MX"]];
  var names = new Intl.DisplayNames(["en"], { type: "region" });
  var cur = new Intl.DisplayNames(["en"], { type: "currency" });

  var currentList = [];
  var currentMeta = null;
  var currentSort = "payout";

  function flag(c) { return String.fromCodePoint(127397 + c.charCodeAt(0), 127397 + c.charCodeAt(1)); }
  function num(n) { return n.toLocaleString("en-US", { maximumFractionDigits: n < 1 ? 6 : 2 }); }
  function parseAmt(v) {
    var clean = String(v || "").replace(/[\u0966-\u096F]/g, function (d) { return String(d.charCodeAt(0) - 0x0966); }).replace(/[,\s]/g, "");
    return parseFloat(clean);
  }
  function opt(sel, value, text) {
    var o = document.createElement("option");
    o.value = value;
    o.textContent = text;
    sel.appendChild(o);
  }
  function el(tag, text, parent, cls) {
    var e = document.createElement(tag);
    if (text) e.textContent = text;
    if (cls) e.className = cls;
    if (parent) parent.appendChild(e);
    return e;
  }
  function safeLogoUrl(u) {
    if (!u || typeof u !== "string") return "";
    try {
      var parsed = new URL(u);
      if (parsed.protocol !== "https:" || parsed.username || parsed.password) return "";
      if (ALLOWED_LOGO_HOSTS.indexOf(parsed.hostname) === -1) return "";
      return parsed.href;
    } catch (e) {
      return "";
    }
  }
  function durationMinutes(v) {
    var m = /^PT(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?$/.exec(v || "");
    if (!m) return null;
    var h = +(m[1] || 0), min = +(m[2] || 0), sec = +(m[3] || 0);
    return h * 60 + min + sec / 60;
  }
  function formatDuration(v) {
    var mins = durationMinutes(v);
    if (mins === null) return "Check with provider";
    if (mins < 1) return "Under 1 min";
    if (mins < 60) return Math.round(mins) + " min";
    if (mins < 2880) return Math.round(mins / 60) + " h";
    return Math.round(mins / 1440) + " days";
  }
  function formatTimestamp(isoStr) {
    if (!isoStr) return "";
    var d = new Date(isoStr);
    return isNaN(d.getTime()) ? "" : d.toLocaleString();
  }
  function providerUrl(alias) {
    var key = String(alias || "").toLowerCase();
    var links = CFG.providerLinks || {};
    var u = links[key] || "";
    try {
      var parsed = new URL(u);
      return parsed.protocol === "https:" ? parsed.href : "";
    } catch (e) {
      return "";
    }
  }
  function makeAvatar(name, logos) {
    var box = el("span", "", null, "provider-avatar");
    var url = logos && logos.circle && safeLogoUrl(logos.circle.svgUrl || logos.circle.pngUrl);
    if (!url && logos && logos.normal) url = safeLogoUrl(logos.normal.svgUrl || logos.normal.pngUrl);
    if (url) {
      var img = document.createElement("img");
      img.src = url;
      img.alt = name;
      img.loading = "lazy";
      box.appendChild(img);
    } else {
      box.textContent = String(name || "?").slice(0, 2).toUpperCase();
    }
    return box;
  }

  Object.keys(C).sort(function (a, b) { return names.of(a).localeCompare(names.of(b)); }).forEach(function (k) {
    opt($("fromCountry"), k, flag(k) + " " + names.of(k));
    opt($("toCountry"), k, flag(k) + " " + names.of(k));
  });
  Array.from(new Set(Object.values(C))).sort().forEach(function (k) {
    opt($("fromCur"), k, k + " — " + cur.of(k));
    opt($("toCur"), k, k + " — " + cur.of(k));
  });

  var q = new URLSearchParams(location.search);
  var home = (navigator.language || "").split("-")[1];
  var qsSend = (q.get("send") || "").toUpperCase();
  var qsRecv = (q.get("receive") || "").toUpperCase();
  var a = C[qsSend] ? qsSend : C[home] ? home : "US";
  var b = C[qsRecv] ? qsRecv : a === "IN" ? "US" : "IN";
  $("fromCountry").value = a;
  $("toCountry").value = b;
  $("fromCur").value = C[a];
  $("toCur").value = C[b];

  var MAX_AMOUNT = 1000000000;
  var qAmt = parseAmt(q.get("amount"));
  if (qAmt > 0 && qAmt <= MAX_AMOUNT) $("amount").value = qAmt;
  [["sc", "fromCur"], ["tc", "toCur"]].forEach(function (p) {
    var v = (q.get(p[0]) || "").toUpperCase();
    if (Object.keys(C).some(function (k) { return C[k] === v; })) $(p[1]).value = v;
  });

  var quickBox = $("quick-routes");
  if (quickBox) {
    QUICK.forEach(function (pair) {
      var btn = el("button", flag(pair[0]) + " " + pair[0] + " → " + flag(pair[1]) + " " + pair[1], quickBox, "route-chip-btn");
      btn.type = "button";
      btn.onclick = function () {
        $("fromCountry").value = pair[0];
        $("toCountry").value = pair[1];
        $("fromCur").value = C[pair[0]];
        $("toCur").value = C[pair[1]];
        compare();
      };
    });
  }

  function updatePresetHighlight() {
    var val = parseAmt($("amount").value);
    var btns = document.querySelectorAll("#amount-presets .preset-btn");
    Array.prototype.forEach.call(btns, function (btn) {
      btn.classList.toggle("active", Number(btn.getAttribute("data-amt")) === val);
    });
  }

  Array.prototype.forEach.call(document.querySelectorAll("#amount-presets .preset-btn"), function (btn) {
    btn.addEventListener("click", function () {
      $("amount").value = btn.getAttribute("data-amt");
      updatePresetHighlight();
      compare();
    });
  });

  if ($("swap-route")) {
    $("swap-route").addEventListener("click", function () {
      var fc = $("fromCountry").value, tc = $("toCountry").value;
      var fcur = $("fromCur").value, tcur = $("toCur").value;
      $("fromCountry").value = tc;
      $("toCountry").value = fc;
      $("fromCur").value = tcur;
      $("toCur").value = fcur;
      compare();
    });
  }

  function reset() {
    seq++;
    currentList = [];
    currentMeta = null;
    $("results").textContent = "";
    $("status").textContent = "Press Compare providers to see quotes.";
    $("ref").textContent = "";
    if ($("best-offer")) { $("best-offer").textContent = ""; $("best-offer").hidden = true; }
    if ($("calc-toolbar")) $("calc-toolbar").hidden = true;
    if ($("directory-providers")) { $("directory-providers").textContent = ""; $("directory-providers").hidden = true; }
  }

  function sortItems(list, mode) {
    var copy = list.slice();
    if (mode === "fee") {
      copy.sort(function (x, y) { return x.q.fee - y.q.fee || y.q.receivedAmount - x.q.receivedAmount; });
    } else if (mode === "rate") {
      copy.sort(function (x, y) { return y.q.rate - x.q.rate || y.q.receivedAmount - x.q.receivedAmount; });
    } else if (mode === "speed") {
      copy.sort(function (x, y) {
        var dx = durationMinutes(((x.q.deliveryEstimation || {}).duration || {}).max);
        var dy = durationMinutes(((y.q.deliveryEstimation || {}).duration || {}).max);
        if (dx === null && dy === null) return y.q.receivedAmount - x.q.receivedAmount;
        if (dx === null) return 1;
        if (dy === null) return -1;
        return dx - dy || y.q.receivedAmount - x.q.receivedAmount;
      });
    } else {
      copy.sort(function (x, y) { return y.q.receivedAmount - x.q.receivedAmount; });
    }
    return copy;
  }

  function renderBestOffer(top, meta) {
    var box = $("best-offer");
    if (!box) return;
    box.textContent = "";
    if (!top) { box.hidden = true; return; }
    box.hidden = false;
    var wrap = el("div", "", box, "best-offer-card");
    var topRow = el("div", "", wrap, "best-offer-top");
    el("span", "Best verified available offer", topRow, "best-offer-kicker");
    el("span", meta.stale ? "Saved quote (cached)" : "Verified live quote · Wise Comparison API", topRow, meta.stale ? "qbadge qbadge-stale" : "qbadge qbadge-live");

    var brandRow = el("div", "", wrap, "quote-brand");
    brandRow.appendChild(makeAvatar(top.name, top.logos));
    var titleWrap = el("div", "", brandRow);
    el("strong", top.name, titleWrap);
    var collected = formatTimestamp(top.q.dateCollected || meta.at);
    if (collected) el("div", "Quote timestamp: " + collected, titleWrap, "metric-label");

    var grid = el("div", "", wrap, "best-offer-grid");
    var cells = [
      ["Recipient receives", num(top.q.receivedAmount) + " " + meta.t, true],
      ["Provider rate", "1 " + meta.s + " = " + num(top.q.rate) + " " + meta.t, false],
      ["Transfer fee", num(top.q.fee) + " " + meta.s, false],
      ["Estimated delivery", formatDuration(((top.q.deliveryEstimation || {}).duration || {}).max), false]
    ];
    cells.forEach(function (c) {
      var cell = el("div", "", grid, "metric-cell");
      el("span", c[0], cell, "metric-label");
      el("span", c[1], cell, c[2] ? "metric-val-lg" : "metric-val");
    });
  }

  function renderCards() {
    var resultsBox = $("results");
    resultsBox.textContent = "";
    if (!currentList.length || !currentMeta) return;
    var meta = currentMeta;
    var sorted = sortItems(currentList, currentSort);
    var byPayout = sortItems(currentList, "payout");
    var topRecv = byPayout[0].q.receivedAmount;

    sorted.forEach(function (item, idx) {
      var x = item.q;
      var isBestPayout = x.receivedAmount === topRecv;
      var card = el("article", "", resultsBox, isBestPayout ? "quote quote-best" : "quote");
      var d = (x.deliveryEstimation || {}).duration || {};

      var head = el("div", "", card, "quote-head");
      var brand = el("div", "", head, "quote-brand");
      brand.appendChild(makeAvatar(item.name, item.logos));
      var nameBox = el("div", "", brand);
      el("h3", item.name, nameBox);
      el("span", meta.stale ? "Saved copy" : "Verified live quote", nameBox, meta.stale ? "qbadge qbadge-stale" : "qbadge qbadge-live");

      el("span", isBestPayout ? "#1 Best payout" : "#" + (idx + 1), head, isBestPayout ? "quote-badge quote-badge-best" : "quote-badge");

      var payoutRow = el("div", "", card, "quote-payout-row");
      el("strong", "Receives " + num(x.receivedAmount) + " " + meta.t, payoutRow);
      if (!isBestPayout && topRecv > x.receivedAmount) {
        el("span", "−" + num(topRecv - x.receivedAmount) + " " + meta.t + " vs #1", payoutRow, "quote-diff");
      }

      var bgrid = el("div", "", card, "quote-breakdown");
      var metrics = [
        ["Amount sent", num(meta.amt) + " " + meta.s],
        ["Transfer fee", num(x.fee) + " " + meta.s],
        ["Exchange rate", num(x.rate) + " " + meta.t],
        ["Effective rate", (x.receivedAmount / meta.amt).toPrecision(6) + " " + meta.t],
        ["Delivery speed", formatDuration(d.max)]
      ];
      if (meta.mid) {
        var diffPct = ((x.rate / meta.mid - 1) * 100);
        metrics.push(["Vs reference rate", (diffPct >= 0 ? "+" : "") + diffPct.toFixed(2) + "%"]);
      }
      metrics.forEach(function (m) {
        var cell = el("div", "", bgrid, "metric-cell");
        el("span", m[0], cell, "metric-label");
        el("span", m[1], cell, "metric-val");
      });

      if (Math.abs((meta.amt - x.fee) * x.rate - x.receivedAmount) > x.receivedAmount * 0.01) {
        el("p", "Check this quote: the amount received differs slightly from (amount − fee) × rate. Confirm final terms on the provider checkout page.", card, "quote-warning");
      }

      var foot = el("div", "", card, "quote-foot");
      var ts = formatTimestamp(x.dateCollected || meta.at);
      el("span", "Source: Wise Comparison API v4" + (ts ? " · Collected " + ts : "") + " · Payout method: confirm at checkout.", foot);
      var href = providerUrl(item.alias);
      if (href) {
        var aLink = el("a", "Visit " + item.name + " ↗", foot, "quote-cta");
        aLink.href = href;
        aLink.target = "_blank";
        aLink.rel = "noopener noreferrer";
      }
    });
  }

  function renderDirectoryFallback(liveAliases, targetCur) {
    var box = $("directory-providers");
    if (!box) return;
    box.textContent = "";
    var excluded = (CFG.excludedAliases || []).map(function (x) { return x.toLowerCase(); });
    var dirList = (CFG.providers || []).filter(function (p) {
      var al = String(p.alias || "").toLowerCase();
      if (excluded.indexOf(al) !== -1) return false;
      if (liveAliases.indexOf(al) !== -1) return false;
      if (targetCur === "NPR" || targetCur === "INR") {
        return (p.destinations || []).indexOf(targetCur) !== -1;
      }
      return al !== "taptap-send";
    });
    if (!dirList.length) { box.hidden = true; return; }
    box.hidden = false;
    el("h3", "Additional providers (directory only — live quote unavailable)", box);
    el("p", "These providers did not return a country-verified live quote in this feed for the selected route. No rates, fees, or rankings are estimated — check their official sites directly.", box, "fine");
    var grid = el("div", "", box, "dir-grid");
    dirList.forEach(function (p) {
      var card = el("article", "", grid, "dir-card");
      var head = el("div", "", card, "quote-head");
      el("h4", p.name, head);
      el("span", "Directory only", head, "qbadge qbadge-dir");
      var payoutList = p.payouts && p.payouts[targetCur];
      if (payoutList && payoutList.length) {
        el("p", "Payout methods (" + targetCur + "): " + payoutList.join(", ") + ".", card);
      } else {
        el("p", "Supported destinations in SendRate directory: " + (p.destinations || []).join(", ") + ".", card);
      }
      if (p.speed && p.speed[targetCur]) {
        el("p", p.speed[targetCur], card);
      }
      var linkRow = el("p", "", card);
      var aLink = el("a", "Check rates on " + p.name + " ↗", linkRow);
      aLink.href = p.url;
      aLink.target = "_blank";
      aLink.rel = "noopener noreferrer";
    });
  }

  function compare() {
    reset();
    updatePresetHighlight();
    var s = $("fromCur").value, t = $("toCur").value;
    var sc = $("fromCountry").value, tc = $("toCountry").value;
    var amt = parseAmt($("amount").value), id = seq;
    if (!(amt > 0 && amt <= MAX_AMOUNT)) {
      $("status").textContent = "Enter an amount above zero and no more than 1,000,000,000.";
      return;
    }
    try { history.replaceState(null, "", "?send=" + sc + "&receive=" + tc + "&amount=" + amt + "&sc=" + s + "&tc=" + t); } catch (e) {}
    $("status").textContent = "Checking live provider quotes and reference rate…";

    var mid = null;
    var ref = s === t ? Promise.resolve() : SR.get(CFG.ratesApi + "?base=" + s + "&quotes=" + t, 3600000).then(function (e) {
      var r = e.data && e.data[0];
      if (id !== seq || !r || !(r.rate > 0)) return;
      mid = r.rate;
      $("ref").textContent = "Indicative reference rate: 1 " + s + " = " + num(r.rate) + " " + t + " (" + num(amt) + " " + s + " ≈ " + num(amt * r.rate) + " " + t + " before provider fees · Source: Frankfurter, dated " + r.date + (e.stale ? ", saved copy" : "") + ").";
    }).catch(function () {});

    var url = CFG.comparisonApi + "?sourceCurrency=" + s + "&targetCurrency=" + t + "&sendAmount=" + amt + "&sourceCountry=" + sc + "&targetCountry=" + tc;
    Promise.all([SR.get(url, 300000), ref]).then(function (res) {
      if (id !== seq) return;
      var e = res[0], list = [], liveAliases = [];
      var excluded = (CFG.excludedAliases || ["instarem"]).map(function (x) { return x.toLowerCase(); });
      (e.data && e.data.providers || []).forEach(function (p) {
        var alias = String((p && p.alias) || "").toLowerCase();
        if (!p || excluded.indexOf(alias) !== -1) return;
        var ok = (p.quotes || []).filter(function (x) {
          return x.receivedAmount > 0 && x.rate > 0 && x.fee >= 0 && x.sourceCountry === sc && x.targetCountry === tc;
        }).sort(function (x, y) { return y.receivedAmount - x.receivedAmount; });
        if (ok.length) {
          liveAliases.push(alias);
          list.push({ name: p.name || p.alias, alias: alias, logos: p.logos || null, q: ok[0] });
        }
      });

      currentList = list;
      currentMeta = { s: s, t: t, sc: sc, tc: tc, amt: amt, mid: mid, at: e.at, stale: !!e.stale };

      $("status").textContent = list.length
        ? list.length + " country-verified quote" + (list.length === 1 ? "" : "s") + " for " + names.of(sc) + " (" + s + ") to " + names.of(tc) + " (" + t + "). Retrieved " + new Date(e.at).toLocaleString() + (e.stale ? " (saved copy — live service could not be reached)" : "") + "."
        : "No country-verified live quotes were returned for " + names.of(sc) + " (" + s + ") to " + names.of(tc) + " (" + t + "). This does not mean no provider serves this route — see the directory below or check providers directly.";

      if (list.length) {
        var byPayout = sortItems(list, "payout");
        renderBestOffer(byPayout[0], currentMeta);
        if ($("calc-toolbar")) $("calc-toolbar").hidden = false;
        renderCards();
      }
      renderDirectoryFallback(liveAliases, t);
    }).catch(function () {
      if (id === seq) {
        $("status").textContent = "Live quote service could not be reached right now. Please try again shortly.";
        renderDirectoryFallback([], t);
      }
    });
  }

  Array.prototype.forEach.call(document.querySelectorAll("#sort-bar .sort-btn"), function (btn) {
    btn.addEventListener("click", function () {
      currentSort = btn.getAttribute("data-sort") || "payout";
      Array.prototype.forEach.call(document.querySelectorAll("#sort-bar .sort-btn"), function (b) {
        b.classList.toggle("active", b === btn);
      });
      renderCards();
    });
  });

  if ($("copy-link")) {
    $("copy-link").addEventListener("click", function () {
      var btn = $("copy-link");
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(location.href).then(function () {
          btn.textContent = "Link copied ✓";
          setTimeout(function () { btn.textContent = "Copy link"; }, 2000);
        }).catch(function () {
          btn.textContent = "Copy URL from address bar";
          setTimeout(function () { btn.textContent = "Copy link"; }, 2500);
        });
      }
    });
  }

  if ($("save-comparison")) {
    $("save-comparison").addEventListener("click", function () {
      if (!currentMeta || !currentList.length) return;
      var top = sortItems(currentList, "payout")[0];
      var saved = SR.store("sendrate:saved-comparisons") || [];
      saved.unshift({
        at: Date.now(),
        sc: currentMeta.sc,
        tc: currentMeta.tc,
        s: currentMeta.s,
        t: currentMeta.t,
        amt: currentMeta.amt,
        bestProvider: top.name,
        bestReceived: top.q.receivedAmount,
        url: location.search
      });
      SR.store("sendrate:saved-comparisons", saved.slice(0, 10));
      var btn = $("save-comparison");
      btn.textContent = "Saved to Dashboard ✓";
      setTimeout(function () { btn.textContent = "Save comparison"; }, 2200);
    });
  }

  $("fromCountry").onchange = function () { $("fromCur").value = C[$("fromCountry").value]; reset(); };
  $("toCountry").onchange = function () { $("toCur").value = C[$("toCountry").value]; reset(); };
  ["fromCur", "toCur", "amount"].forEach(function (i) { $(i).oninput = function () { updatePresetHighlight(); reset(); }; });
  $("amount").onkeydown = function (e) { if (e.key === "Enter") compare(); };
  $("go").onclick = compare;
  updatePresetHighlight();
  compare();
})();
