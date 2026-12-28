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
  var POPULAR_CORRIDORS = [
    { sc: "TH", tc: "IN", from: "THB", to: "INR", amount: 1000, label: "Thailand → India" },
    { sc: "US", tc: "IN", from: "USD", to: "INR", amount: 1000, label: "USA → India" },
    { sc: "NP", tc: "IN", from: "NPR", to: "INR", amount: 100000, label: "Nepal → India" },
    { sc: "GB", tc: "NP", from: "GBP", to: "NPR", amount: 1000, label: "UK → Nepal" },
    { sc: "IN", tc: "NP", from: "INR", to: "NPR", amount: 100000, label: "India → Nepal" },
    { sc: "US", tc: "NP", from: "USD", to: "NPR", amount: 1000, label: "USA → Nepal" }
  ];
  var names = new Intl.DisplayNames(["en"], { type: "region" });
  var cur = new Intl.DisplayNames(["en"], { type: "currency" });

  var currentList = [];
  var currentMeta = null;
  var currentSort = "payout";
  var currentFilter = "all";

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
    if (mins === null) return "Not disclosed";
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
  function isBankItem(item) {
    return item && item.type === "bank";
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

  // Default route: Thailand -> India, 1,000 THB -> INR (overridden by URL params when present)
  var q = new URLSearchParams(location.search);
  var qsSend = (q.get("send") || "").toUpperCase();
  var qsRecv = (q.get("receive") || "").toUpperCase();
  var a = C[qsSend] ? qsSend : "TH";
  var b = C[qsRecv] ? qsRecv : (a === "IN" ? "NP" : "IN");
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

  // Popular transfer corridors section
  var popBox = $("popular-corridors");
  if (popBox) {
    POPULAR_CORRIDORS.forEach(function (c) {
      var btn = el("button", "", popBox, "corridor-card");
      btn.type = "button";
      el("span", flag(c.sc) + " → " + flag(c.tc) + "  " + c.label, btn, "corridor-title");
      el("span", num(c.amount) + " " + c.from + " → " + c.to, btn, "corridor-sub");
      btn.onclick = function () {
        $("fromCountry").value = c.sc;
        $("toCountry").value = c.tc;
        $("fromCur").value = c.from;
        $("toCur").value = c.to;
        $("amount").value = String(c.amount);
        compare();
        var cmp = $("compare");
        if (cmp && cmp.scrollIntoView) cmp.scrollIntoView({ behavior: "smooth", block: "start" });
      };
    });
  }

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
    currentFilter = "all";
    $("results").textContent = "";
    $("status").textContent = "Press Compare Rates to check live quotes.";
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

  function filterItems(list, filterMode) {
    if (filterMode === "bank") return list.filter(isBankItem);
    if (filterMode === "transfer") return list.filter(function (x) { return !isBankItem(x); });
    if (filterMode === "fast") {
      return list.filter(function (x) {
        var m = durationMinutes(((x.q.deliveryEstimation || {}).duration || {}).max);
        return m !== null && m <= 60;
      });
    }
    return list;
  }

  function updateFilterCounts() {
    var counts = {
      all: currentList.length,
      transfer: filterItems(currentList, "transfer").length,
      bank: filterItems(currentList, "bank").length,
      fast: filterItems(currentList, "fast").length
    };
    var labels = { all: "All", transfer: "Transfer services", bank: "Banks", fast: "Fast delivery" };
    Array.prototype.forEach.call(document.querySelectorAll("#filter-bar .filter-btn"), function (btn) {
      var key = btn.getAttribute("data-filter") || "all";
      btn.textContent = labels[key] + " (" + counts[key] + ")";
      btn.classList.toggle("active", key === currentFilter);
    });
  }

  function renderBestOffer(byPayout, meta) {
    var box = $("best-offer");
    if (!box) return;
    box.textContent = "";
    if (!byPayout || !byPayout.length) { box.hidden = true; return; }
    box.hidden = false;
    var top = byPayout[0];
    var wrap = el("div", "", box, "summary-card");

    var topRow = el("div", "", wrap, "best-offer-top");
    el("span", "Highest verified recipient payout", topRow, "best-offer-kicker");
    el("span", meta.stale ? "Cached quote · Wise Comparison API v4" : "Live verified quote · Wise Comparison API v4", topRow, meta.stale ? "qbadge qbadge-stale" : "qbadge qbadge-live");

    // Plain-English explanation of the result
    var leadText = "Sending " + num(meta.amt) + " " + meta.s + " from " + names.of(meta.sc) + " to " + names.of(meta.tc) + ": " + top.name + " currently delivers the highest payout at " + num(top.q.receivedAmount) + " " + meta.t + ".";
    if (byPayout.length >= 2) {
      var lowest = byPayout[byPayout.length - 1];
      var diff = top.q.receivedAmount - lowest.q.receivedAmount;
      if (diff > 0.01) {
        leadText += " That is " + num(diff) + " " + meta.t + " more than the lowest live option (" + lowest.name + " at " + num(lowest.q.receivedAmount) + " " + meta.t + ").";
      }
    } else {
      leadText += " Only 1 verified live quote was returned for this corridor — check banks and other providers below before sending.";
    }
    el("p", leadText, wrap, "summary-lead");

    var grid = el("div", "", wrap, "best-offer-grid");
    var durText = formatDuration(((top.q.deliveryEstimation || {}).duration || {}).max);
    var cells = [
      ["You send", num(meta.amt) + " " + meta.s, false],
      ["Recipient receives", num(top.q.receivedAmount) + " " + meta.t, true],
      ["Exchange rate", "1 " + meta.s + " = " + num(top.q.rate) + " " + meta.t, false],
      ["Transfer fee", num(top.q.fee) + " " + meta.s + (durText !== "Not disclosed" ? " · " + durText : ""), false]
    ];
    cells.forEach(function (c) {
      var cell = el("div", "", grid, "metric-cell");
      el("span", c[0], cell, "metric-label");
      el("span", c[1], cell, c[2] ? "metric-val-lg" : "metric-val");
    });
  }

  function renderTable() {
    var resultsBox = $("results");
    resultsBox.textContent = "";
    if (!currentList.length || !currentMeta) return;

    updateFilterCounts();
    var meta = currentMeta;
    var filtered = filterItems(currentList, currentFilter);
    if (!filtered.length) {
      var emptyMsg = currentFilter === "bank"
        ? "No live bank quotes were returned by the feed for this corridor. See corridor banks in the information-only section below."
        : currentFilter === "fast"
          ? "No live quotes with a disclosed delivery time under 1 hour were returned for this corridor."
          : "No matching options for this filter.";
      el("p", emptyMsg, resultsBox, "filter-empty");
      return;
    }

    var sorted = sortItems(filtered, currentSort);
    var allByPayout = sortItems(currentList, "payout");
    var topRecv = allByPayout[0].q.receivedAmount;

    var table = el("table", "", resultsBox, "cmp-table");
    var thead = el("thead", "", table);
    var headRow = el("tr", "", thead);
    ["Provider / Bank", "Exchange Rate", "Transfer Fee", "Recipient Gets", "Delivery Time", "Quote Status"].forEach(function (h) {
      el("th", h, headRow);
    });

    var tbody = el("tbody", "", table);

    sorted.forEach(function (item, idx) {
      var x = item.q;
      var isBest = x.receivedAmount === topRecv;
      var isBank = isBankItem(item);
      var d = (x.deliveryEstimation || {}).duration || {};
      var ts = formatTimestamp(x.dateCollected || meta.at);
      var detailId = "cmp-detail-" + idx;

      var tr = el("tr", "", tbody, isBest ? "cmp-row cmp-row-best" : "cmp-row");

      // Col 1: Provider / Bank
      var tdName = el("td", "", tr, "cmp-cell-brand");
      tdName.setAttribute("data-label", "Provider / Bank");
      var brandWrap = el("div", "", tdName, "quote-brand");
      brandWrap.appendChild(makeAvatar(item.name, item.logos));
      var nameStack = el("div", "", brandWrap, "brand-stack");
      var titleLine = el("div", "", nameStack, "brand-title-line");
      el("strong", item.name, titleLine);
      if (isBest) el("span", "Best payout", titleLine, "best-pill");
      el("span", isBank ? "Bank" : "Transfer service", nameStack, isBank ? "inst-tag inst-tag-bank" : "inst-tag inst-tag-transfer");

      // Col 2: Exchange Rate
      var tdRate = el("td", "", tr);
      tdRate.setAttribute("data-label", "Exchange Rate");
      el("div", "1 " + meta.s + " = " + num(x.rate) + " " + meta.t, tdRate, "cell-strong");
      if (meta.mid) {
        var diffPct = ((x.rate / meta.mid - 1) * 100);
        el("div", (diffPct >= 0 ? "+" : "") + diffPct.toFixed(2) + "% vs ref", tdRate, "cell-sub");
      }

      // Col 3: Transfer Fee
      var tdFee = el("td", "", tr);
      tdFee.setAttribute("data-label", "Transfer Fee");
      el("div", num(x.fee) + " " + meta.s, tdFee, "cell-strong");
      if (isBank) el("div", "Intermediary fees may apply", tdFee, "cell-sub");

      // Col 4: Recipient Gets (most prominent)
      var tdRecv = el("td", "", tr, "cmp-cell-payout");
      tdRecv.setAttribute("data-label", "Recipient Gets");
      el("div", num(x.receivedAmount) + " " + meta.t, tdRecv, "payout-figure");
      if (!isBest && topRecv > x.receivedAmount) {
        el("div", "−" + num(topRecv - x.receivedAmount) + " " + meta.t + " vs best", tdRecv, "quote-diff");
      } else if (isBest && currentList.length > 1) {
        el("div", "Highest payout", tdRecv, "payout-best-note");
      }

      // Col 5: Delivery Time
      var tdSpeed = el("td", "", tr);
      tdSpeed.setAttribute("data-label", "Delivery Time");
      el("div", formatDuration(d.max), tdSpeed, "cell-strong");

      // Col 6: Quote Status & Actions
      var tdStatus = el("td", "", tr, "cmp-cell-status");
      tdStatus.setAttribute("data-label", "Quote Status");
      el("span", meta.stale ? "Cached quote" : "Live verified quote", tdStatus, meta.stale ? "qbadge qbadge-stale" : "qbadge qbadge-live");
      var actRow = el("div", "", tdStatus, "row-actions");
      var detBtn = el("button", "Details", actRow, "btn-details");
      detBtn.type = "button";
      detBtn.setAttribute("aria-expanded", "false");
      detBtn.setAttribute("aria-controls", detailId);

      var href = providerUrl(item.alias);
      if (href) {
        var aLink = el("a", "Visit ↗", actRow, "row-visit");
        aLink.href = href;
        aLink.target = "_blank";
        aLink.rel = "noopener noreferrer";
      }

      // Expandable Detail Row
      var dtr = el("tr", "", tbody, "cmp-detail-row");
      dtr.id = detailId;
      dtr.hidden = true;
      var dtd = el("td", "", dtr);
      dtd.colSpan = 6;
      var panel = el("div", "", dtd, "detail-panel");
      var dGrid = el("div", "", panel, "detail-grid");
      var detailPairs = [
        ["Institution type", isBank ? "Bank (international wire / remittance)" : "Money transfer service"],
        ["Effective rate", "1 " + meta.s + " = " + (x.receivedAmount / meta.amt).toPrecision(6) + " " + meta.t + " (after fee)"],
        ["Quote source", "Wise Comparison API v4"],
        ["Collected timestamp", ts || "Timestamp not supplied"]
      ];
      detailPairs.forEach(function (pair) {
        var cell = el("div", "", dGrid, "detail-item");
        el("span", pair[0], cell, "metric-label");
        el("span", pair[1], cell, "metric-val");
      });

      if (Math.abs((meta.amt - x.fee) * x.rate - x.receivedAmount) > x.receivedAmount * 0.01) {
        el("p", "Note: Recipient payout differs slightly from (amount − fee) × rate. Confirm exact fee breakdown on checkout.", panel, "quote-warning");
      }
      if (isBank) {
        el("p", "Bank disclosure: Exchange rates and sending, intermediary, or receiving bank charges can vary by account tier, customer type, and transfer channel. Verify final terms directly with " + item.name + ".", panel, "fine");
      } else {
        el("p", "Payout methods and delivery speed depend on funding method and destination rules. Confirm final checkout terms directly with " + item.name + ".", panel, "fine");
      }

      detBtn.addEventListener("click", function () {
        var open = dtr.hidden;
        dtr.hidden = !open;
        detBtn.setAttribute("aria-expanded", open ? "true" : "false");
        detBtn.textContent = open ? "Hide details" : "Details";
      });
    });
  }

  function renderDirectoryFallback(liveAliases, sc, tc, targetCur) {
    var box = $("directory-providers");
    if (!box) return;
    box.textContent = "";
    var excluded = (CFG.excludedAliases || []).map(function (x) { return x.toLowerCase(); });

    // Eligible money transfer providers without a live quote
    var dirProviders = (CFG.providers || []).filter(function (p) {
      var al = String(p.alias || "").toLowerCase();
      if (excluded.indexOf(al) !== -1 || liveAliases.indexOf(al) !== -1) return false;
      if (al === "taptap-send") {
        var okSend = (p.supportedSendCountries || []).indexOf(sc) !== -1;
        var okRecv = (p.supportedReceiveCountries || []).indexOf(tc) !== -1;
        return okSend && okRecv;
      }
      if (targetCur === "NPR" || targetCur === "INR") {
        return (p.destinations || []).indexOf(targetCur) !== -1;
      }
      return true;
    }).map(function (p) {
      return {
        name: p.name,
        type: "moneyTransferProvider",
        url: p.url,
        detailsUrl: p.detailsUrl,
        summary: (p.payouts && p.payouts[targetCur]) ? ("Payout options: " + p.payouts[targetCur].join(", ") + ".") : "Check supported payout options on official site.",
        note: (p.speed && p.speed[targetCur]) || "No live quote returned in this feed for the selected route."
      };
    });

    // Relevant corridor banks (in sending or receiving country) without a live quote
    var dirBanks = (CFG.banks || []).filter(function (b) {
      var al = String(b.alias || "").toLowerCase();
      if (excluded.indexOf(al) !== -1 || liveAliases.indexOf(al) !== -1) return false;
      var inCountry = (b.countries || []).indexOf(sc) !== -1 || (b.countries || []).indexOf(tc) !== -1;
      return inCountry;
    }).map(function (b) {
      return {
        name: b.name,
        type: "bank",
        url: b.url,
        summary: "Channels: " + (b.channels || []).join(", ") + ".",
        note: b.note || "Bank rates and fees vary by account type and channel."
      };
    });

    var combined = dirBanks.concat(dirProviders);
    if (!combined.length) { box.hidden = true; return; }
    box.hidden = false;

    el("h3", "Information only — live quote unavailable", box);
    el("p", "These corridor banks and transfer services did not return a country-verified live quote in this feed. No rates, fees, or payouts are estimated — check their official websites directly.", box, "fine");

    var grid = el("div", "", box, "dir-grid");
    combined.forEach(function (item) {
      var card = el("article", "", grid, "dir-card");
      var head = el("div", "", card, "quote-head");
      el("h4", item.name, head);
      el("span", item.type === "bank" ? "Bank · Quote unavailable" : "Transfer service · Quote unavailable", head, "qbadge qbadge-dir");
      el("p", item.summary, card);
      el("p", item.note, card, "fine");
      if (item.url) {
        var a = el("a", "Check " + item.name + " directly ↗", card);
        a.href = item.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
      }
      if (item.detailsUrl) {
        var sp = el("p", "", card);
        var dLink = el("a", "Official corridor guide ↗", sp);
        dLink.href = item.detailsUrl;
        dLink.target = "_blank";
        dLink.rel = "noopener noreferrer";
      }
    });
  }

  function compare() {
    reset();
    var s = $("fromCur").value, t = $("toCur").value;
    var sc = $("fromCountry").value, tc = $("toCountry").value;
    var amt = parseAmt($("amount").value), id = seq;
    if (!(amt > 0 && amt <= MAX_AMOUNT)) {
      $("status").textContent = "Enter an amount above zero and no more than 1,000,000,000.";
      return;
    }
    try { history.replaceState(null, "", "?send=" + sc + "&receive=" + tc + "&amount=" + amt + "&sc=" + s + "&tc=" + t); } catch (e) {}
    $("status").textContent = "Checking live provider and bank quotes…";

    var mid = null;
    var ref = s === t ? Promise.resolve() : SR.get(CFG.ratesApi + "?base=" + s + "&quotes=" + t, 3600000).then(function (e) {
      var r = e.data && e.data[0];
      if (id !== seq || !r || !(r.rate > 0)) return;
      mid = r.rate;
      $("ref").textContent = "Indicative market reference rate (not a transfer quote): 1 " + s + " = " + num(r.rate) + " " + t + " (" + num(amt) + " " + s + " ≈ " + num(amt * r.rate) + " " + t + " · Source: Frankfurter, " + r.date + (e.stale ? ", cached" : "") + ").";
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
          list.push({
            name: p.name || p.alias,
            alias: alias,
            type: p.type === "bank" ? "bank" : "moneyTransferProvider",
            logos: p.logos || null,
            q: ok[0]
          });
        }
      });

      currentList = list;
      currentMeta = { s: s, t: t, sc: sc, tc: tc, amt: amt, mid: mid, at: e.at, stale: !!e.stale };

      var bankCount = list.filter(isBankItem).length;
      var trCount = list.length - bankCount;
      $("status").textContent = list.length
        ? list.length + " verified live quote" + (list.length === 1 ? "" : "s") + " (" + trCount + " transfer service" + (trCount === 1 ? "" : "s") + ", " + bankCount + " bank" + (bankCount === 1 ? "" : "s") + ") for " + names.of(sc) + " (" + s + ") → " + names.of(tc) + " (" + t + "). Updated " + new Date(e.at).toLocaleString() + (e.stale ? " (cached copy)" : "") + "."
        : "No verified live quotes available for " + names.of(sc) + " (" + s + ") → " + names.of(tc) + " (" + t + ") in this feed. See indicative reference rate above and corridor banks/providers below.";

      if (list.length) {
        var byPayout = sortItems(list, "payout");
        renderBestOffer(byPayout, currentMeta);
        if ($("calc-toolbar")) $("calc-toolbar").hidden = false;
        renderTable();
      }
      renderDirectoryFallback(liveAliases, sc, tc, t);
    }).catch(function () {
      if (id === seq) {
        $("status").textContent = "Live quote service could not be reached right now. Please try again shortly.";
        renderDirectoryFallback([], sc, tc, t);
      }
    });
  }

  Array.prototype.forEach.call(document.querySelectorAll("#filter-bar .filter-btn"), function (btn) {
    btn.addEventListener("click", function () {
      currentFilter = btn.getAttribute("data-filter") || "all";
      renderTable();
    });
  });

  if ($("sort-select")) {
    $("sort-select").addEventListener("change", function () {
      currentSort = $("sort-select").value || "payout";
      renderTable();
    });
  }

  if ($("copy-link")) {
    $("copy-link").addEventListener("click", function () {
      var btn = $("copy-link");
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(location.href).then(function () {
          btn.textContent = "Link copied";
          setTimeout(function () { btn.textContent = "Copy link"; }, 1800);
        }).catch(function () {});
      }
    });
  }

  if ($("save-comparison")) {
    $("save-comparison").addEventListener("click", function () {
      if (!currentList.length || !currentMeta) return;
      var btn = $("save-comparison");
      var top = sortItems(currentList, "payout")[0];
      var entry = {
        sc: currentMeta.sc,
        tc: currentMeta.tc,
        s: currentMeta.s,
        t: currentMeta.t,
        amt: currentMeta.amt,
        bestProvider: top.name,
        bestRecv: top.q.receivedAmount,
        savedAt: new Date().toISOString()
      };
      try {
        var existing = JSON.parse(localStorage.getItem("sendrate:saved_comparisons") || "[]");
        if (!Array.isArray(existing)) existing = [];
        existing.unshift(entry);
        localStorage.setItem("sendrate:saved_comparisons", JSON.stringify(existing.slice(0, 12)));
        btn.textContent = "Saved";
        setTimeout(function () { btn.textContent = "Save"; }, 2000);
      } catch (err) {
        btn.textContent = "Storage blocked";
      }
    });
  }

  $("fromCountry").onchange = function () { $("fromCur").value = C[$("fromCountry").value]; reset(); };
  $("toCountry").onchange = function () { $("toCur").value = C[$("toCountry").value]; reset(); };
  $("fromCur").onchange = $("toCur").onchange = reset;
  $("amount").onkeydown = function (e) { if (e.key === "Enter") compare(); };
  $("go").onclick = compare;
  compare();
})();
