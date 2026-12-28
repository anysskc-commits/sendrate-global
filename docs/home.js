(function () {
  "use strict";
  var $ = function (i) { return document.getElementById(i); };
  var CFG = window.SENDRATE_CONFIG || {};
  var ENGINE = window.SENDRATE_ENGINE;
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
    { sc: "US", tc: "IN", from: "USD", to: "INR", amount: 1000, label: "USA → India" },
    { sc: "GB", tc: "NP", from: "GBP", to: "NPR", amount: 1000, label: "UK → Nepal" },
    { sc: "US", tc: "MX", from: "USD", to: "MXN", amount: 1000, label: "USA → Mexico" },
    { sc: "US", tc: "PH", from: "USD", to: "PHP", amount: 1000, label: "USA → Philippines" },
    { sc: "GB", tc: "NG", from: "GBP", to: "NGN", amount: 1000, label: "UK → Nigeria" },
    { sc: "US", tc: "NP", from: "USD", to: "NPR", amount: 1000, label: "USA → Nepal" },
    { sc: "DE", tc: "IN", from: "EUR", to: "INR", amount: 1000, label: "Germany → India" },
    { sc: "AU", tc: "IN", from: "AUD", to: "INR", amount: 1000, label: "Australia → India" }
  ];
  var CUR_SYMBOLS = { USD: "$", GBP: "£", EUR: "€", CAD: "CA$", AUD: "A$", INR: "₹", NPR: "Rs ", JPY: "¥", MXN: "MX$", PHP: "₱", NGN: "₦", SGD: "S$", AED: "AED " };
  var CUR_TO_COUNTRY = {};
  Object.keys(C).forEach(function (cc) {
    var code = C[cc];
    if (!CUR_TO_COUNTRY[code]) CUR_TO_COUNTRY[code] = cc;
  });
  var names = new Intl.DisplayNames(["en"], { type: "region" });
  var cur = new Intl.DisplayNames(["en"], { type: "currency" });

  var currentList = [];
  var currentMeta = null;
  var currentSort = "payout";
  var currentRefRate = null;
  var currentRefSource = "";
  var currentFilter = "all";
  var autoRefreshEnabled = true;
  var autoRefreshTimer = null;
  var MAX_AMOUNT = 1000000000;

  function flag(c) { return String.fromCodePoint(127397 + c.charCodeAt(0), 127397 + c.charCodeAt(1)); }
  function num(n) { return Number(n).toLocaleString("en-US", { maximumFractionDigits: Number(n) < 1 ? 6 : 2 }); }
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
  function formatTimestamp(isoStr) {
    if (!isoStr) return "—";
    if (/^\d{4}-\d{2}-\d{2}$/.test(isoStr)) return isoStr;
    var d = new Date(isoStr);
    return isNaN(d.getTime()) ? String(isoStr) : d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
  }
  function formatFullTimestamp(isoStr) {
    if (!isoStr) return "—";
    var d = new Date(isoStr);
    return isNaN(d.getTime()) ? String(isoStr) : d.toLocaleString();
  }
  function isBankItem(item) {
    return item && item.institutionType === "bank";
  }
  function makeAvatar(name, logos, alias) {
    var box = el("span", "", null, "provider-avatar");
    var brands = CFG.providerBrands || {};
    var key = String(alias || "").toLowerCase();
    var brand = brands[key] || null;
    var initials = brand ? brand.initials : String(name || "?").replace(/[^A-Za-z0-9]/g, "").slice(0, 2).toUpperCase();
    if (brand) {
      box.style.background = brand.bg;
      box.style.color = brand.fg;
      box.style.borderColor = "transparent";
    }
    var circleLogo = logos && logos.circle;
    var normalLogo = logos && logos.normal;
    var src = safeLogoUrl((circleLogo && (circleLogo.svgUrl || circleLogo.pngUrl)) || (normalLogo && (normalLogo.svgUrl || normalLogo.pngUrl)));
    if (src) {
      var img = document.createElement("img");
      img.src = src;
      img.alt = "";
      img.width = 24;
      img.height = 24;
      img.loading = "eager";
      box.classList.add("provider-avatar-logo");
      box.style.background = "#ffffff";
      box.style.color = "#0f3d3e";
      img.onerror = function () {
        box.classList.remove("provider-avatar-logo");
        if (brand) { box.style.background = brand.bg; box.style.color = brand.fg; }
        box.textContent = initials;
      };
      box.appendChild(img);
    } else {
      box.textContent = initials;
    }
    return box;
  }

  function formatCurAmount(amount, currencyCode) {
    var sym = CUR_SYMBOLS[currencyCode];
    if (sym) return sym + num(amount);
    return num(amount) + " " + currencyCode;
  }

  function updatePresetChips(currencyCode, activeAmt) {
    var sym = CUR_SYMBOLS[currencyCode] || (currencyCode + " ");
    if ($("from-symbol")) {
      $("from-symbol").textContent = sym.trim();
    }
    var wrap = $("amount-presets");
    if (!wrap) return;
    Array.prototype.forEach.call(wrap.querySelectorAll(".preset-chip"), function (btn) {
      var val = Number(btn.getAttribute("data-amount"));
      btn.textContent = sym + val.toLocaleString("en-US");
      var isAct = Math.abs(Number(activeAmt) - val) < 0.001;
      btn.classList.toggle("active", isAct);
      btn.setAttribute("aria-pressed", isAct ? "true" : "false");
    });
  }

  function dataStatusMeta(item) {
    if (item.freshness === "cached") {
      return {
        label: item.institutionType === "bank" ? "Cached bank quote" : "Cached quote",
        cls: "qbadge qbadge-cached"
      };
    }
    if (item.dataType === "bank_transfer_quote" || item.institutionType === "bank") {
      return { label: "Bank transfer quote", cls: "qbadge qbadge-bank" };
    }
    if (item.dataType === "official_bank_published_rate") {
      return { label: "Official bank-published rate", cls: "qbadge qbadge-official" };
    }
    if (item.dataType === "indicative_market_reference") {
      return { label: "Indicative market reference", cls: "qbadge qbadge-ref" };
    }
    return { label: "Live provider quote", cls: "qbadge qbadge-live" };
  }

  // Populate country and currency selectors
  var countryCodes = Object.keys(C).sort(function (a, b) {
    return names.of(a).localeCompare(names.of(b));
  });
  countryCodes.forEach(function (code) {
    var label = flag(code) + " " + names.of(code);
    opt($("fromCountry"), code, label);
    opt($("toCountry"), code, label);
  });

  var curCodes = Array.from(new Set(Object.values(C))).sort();
  curCodes.forEach(function (code) {
    opt($("fromCur"), code, code);
    opt($("toCur"), code, code);
  });

  // Read URL params or default to USA -> India, $1,000 USD -> INR
  var q = new URLSearchParams(location.search);
  var defaultSend = "US", defaultReceive = "IN";
  var sendInit = (q.get("send") || defaultSend).toUpperCase();
  var recvInit = (q.get("receive") || defaultReceive).toUpperCase();
  $("fromCountry").value = C[sendInit] ? sendInit : defaultSend;
  $("toCountry").value = C[recvInit] ? recvInit : defaultReceive;
  var scInit = (q.get("sc") || C[$("fromCountry").value]).toUpperCase();
  var tcInit = (q.get("tc") || C[$("toCountry").value]).toUpperCase();
  $("fromCur").value = curCodes.indexOf(scInit) !== -1 ? scInit : C[$("fromCountry").value];
  $("toCur").value = curCodes.indexOf(tcInit) !== -1 ? tcInit : C[$("toCountry").value];
  var aInit = parseAmt(q.get("amount"));
  $("amount").value = (aInit > 0 && aInit <= MAX_AMOUNT) ? String(aInit) : "1000";

  // Popular corridor cards
  var popBox = $("popular-corridors");
  if (popBox) {
    POPULAR_CORRIDORS.forEach(function (p) {
      var btn = el("button", "", popBox, "corridor-chip");
      btn.type = "button";
      el("span", flag(p.sc) + " → " + flag(p.tc) + "  " + p.label, btn, "corridor-title");
      el("span", num(p.amount) + " " + p.from + " → " + p.to, btn, "corridor-sub");
      btn.addEventListener("click", function () {
        $("fromCountry").value = p.sc;
        $("toCountry").value = p.tc;
        $("fromCur").value = p.from;
        $("toCur").value = p.to;
        $("amount").value = String(p.amount);
        updatePresetChips(p.from, p.amount);
        compare(false);
        var target = $("compare");
        if (target && target.scrollIntoView) target.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    });
  }

  // Swap button
  if ($("swap-route")) {
    $("swap-route").addEventListener("click", function () {
      var fc = $("fromCountry").value, tc = $("toCountry").value;
      var fcur = $("fromCur").value, tcur = $("toCur").value;
      $("fromCountry").value = tc;
      $("toCountry").value = fc;
      $("fromCur").value = tcur;
      $("toCur").value = fcur;
      updatePresetChips(tcur, parseAmt($("amount").value));
      compare(false);
    });
  }

  function reset() {
    seq++;
    $("results").textContent = "";
    $("ref").textContent = "";
    if ($("receive-preview")) {
      $("receive-preview").textContent = "…";
      $("receive-preview").title = "";
    }
    if ($("best-offer")) { $("best-offer").hidden = true; $("best-offer").textContent = ""; }
    if ($("calc-toolbar")) $("calc-toolbar").hidden = true;
    if ($("directory-providers")) { $("directory-providers").hidden = true; $("directory-providers").textContent = ""; }
    currentList = [];
    currentMeta = null;
  }

  function sortItems(list, mode) {
    return list.slice().sort(function (a, b) {
      if (mode === "fee") return a.transferFee - b.transferFee || b.recipientGets - a.recipientGets;
      if (mode === "rate") return b.exchangeRate - a.exchangeRate || b.recipientGets - a.recipientGets;
      if (mode === "speed") {
        var am = (a.deliveryEstimate && a.deliveryEstimate.minMinutes != null) ? a.deliveryEstimate.minMinutes : 1e9;
        var bm = (b.deliveryEstimate && b.deliveryEstimate.minMinutes != null) ? b.deliveryEstimate.minMinutes : 1e9;
        return am - bm || b.recipientGets - a.recipientGets;
      }
      return b.recipientGets - a.recipientGets;
    });
  }

  function filterItems(list, filterMode) {
    if (filterMode === "bank") return list.filter(isBankItem);
    if (filterMode === "transfer") return list.filter(function (x) { return !isBankItem(x); });
    if (filterMode === "fast") {
      return list.filter(function (x) {
        var m = x.deliveryEstimate ? x.deliveryEstimate.minMinutes : null;
        return m !== null && m <= 60;
      });
    }
    return list;
  }

  function renderSourceStatuses(statuses) {
    var box = $("source-pills");
    if (!box) return;
    box.textContent = "";
    (statuses || []).forEach(function (st) {
      var pill = el("span", "", box, "source-pill source-pill-" + st.status);
      var tag = st.status === "ok" ? "Live"
        : st.status === "cached" ? "Cached"
        : st.status === "empty" ? "No pair data"
        : st.status === "rate_limited" ? "Rate limited"
        : "Unavailable";
      pill.textContent = st.label + " · " + tag + (st.quoteCount > 0 ? " (" + st.quoteCount + ")" : "");
      pill.title = (st.detail || "") + " · Checked " + formatFullTimestamp(st.retrievedAt);
    });
  }

  function renderReferenceRates(refs, amt, s, t) {
    var box = $("ref");
    currentRefRate = null;
    currentRefSource = "";
    if (!box) return;
    box.textContent = "";
    if (!refs || !refs.length) return;
    var bench = refs.filter(function (x) { return x.alias === "frankfurter" && x.exchangeRate > 0; })[0] || refs[0];
    if (bench && bench.exchangeRate > 0) { currentRefRate = bench.exchangeRate; currentRefSource = bench.source || "indicative mid-market"; }
    refs.forEach(function (r) {
      var chip = el("div", "", box, "ref-chip");
      var badge = dataStatusMeta(r);
      el("span", badge.label, chip, badge.cls);
      el("span", "1 " + s + " = " + num(r.exchangeRate) + " " + t, chip, "ref-rate");
      el("span", "≈ " + num(r.recipientGets) + " " + t + " · " + r.source, chip, "ref-meta");
      chip.title = "Source: " + r.source + " (" + r.quoteTimestamp + "). Reference benchmark — not a customer transfer quote.";
    });
  }

  function renderStatusChips(list, sc, tc, s, t, generatedAt, cachedCount) {
    var box = $("status");
    if (!box) return;
    box.textContent = "";
    var bankCount = list.filter(isBankItem).length;
    var trCount = list.length - bankCount;
    var lead = el("span", "", box, "status-chip status-chip-live");
    el("span", "", lead, "status-dot");
    el("span", list.length + " verified quote" + (list.length === 1 ? "" : "s"), lead);
    el("span", trCount + " transfer service" + (trCount === 1 ? "" : "s") + " · " + bankCount + " bank" + (bankCount === 1 ? "" : "s"), box, "status-chip");
    el("span", "Updated " + formatTimestamp(generatedAt) + (cachedCount === list.length ? " (cached)" : ""), box, "status-chip status-chip-muted");
  }

  function renderLoadingSkeleton() {
    var box = $("results");
    if (!box) return;
    box.textContent = "";
    var wrap = el("div", "", box, "skeleton-wrap");
    wrap.setAttribute("aria-hidden", "true");
    for (var i = 0; i < 4; i++) {
      var row = el("div", "", wrap, "skeleton-row");
      el("div", "", row, "sk-bar sk-prov");
      el("div", "", row, "sk-bar sk-num");
      el("div", "", row, "sk-bar sk-pay");
      el("div", "", row, "sk-bar sk-btn");
    }
  }

  function renderBestOffer(sortedByPayout, meta) {
    var box = $("best-offer");
    if (!box) return;
    box.textContent = "";
    if (!sortedByPayout.length) { box.hidden = true; return; }
    box.hidden = false;

    var top = sortedByPayout[0];
    var worst = sortedByPayout.length > 1 ? sortedByPayout[sortedByPayout.length - 1] : null;
    var diff = worst ? top.recipientGets - worst.recipientGets : 0;

    var totalCost = typeof top.totalCost === "number" ? top.totalCost : meta.amt;
    var amtConverted = typeof top.amountConverted === "number" ? top.amountConverted : Math.max(0, meta.amt - top.transferFee);
    var topBadge = dataStatusMeta(top);

    var secHead = el("div", "", box, "best-section-head");
    var secLeft = el("div", "", secHead, "best-section-left");
    el("span", "Featured Best Deal", secLeft, "best-section-eyebrow");
    el("span", flag(meta.sc) + " " + names.of(meta.sc) + " → " + flag(meta.tc) + " " + names.of(meta.tc) + " · " + num(meta.amt) + " " + meta.s, secHead, "best-section-corridor");

    var banner = el("div", "", box, "summary-strip best-rate-featured");
    var svgNS = "http://www.w3.org/2000/svg";
    var waveWrap = el("div", "", banner, "best-wave-wrap");
    waveWrap.setAttribute("aria-hidden", "true");
    var waveSvg = document.createElementNS(svgNS, "svg");
    waveSvg.setAttribute("class", "best-wave-svg");
    waveSvg.setAttribute("viewBox", "0 0 1200 180");
    waveSvg.setAttribute("preserveAspectRatio", "none");
    waveSvg.setAttribute("aria-hidden", "true");
    waveSvg.setAttribute("focusable", "false");
    var waveBack = document.createElementNS(svgNS, "path");
    waveBack.setAttribute("class", "best-wave-path best-wave-back");
    waveBack.setAttribute("d", "M0,96 C180,152 360,40 580,94 C780,144 980,58 1200,104 L1200,180 L0,180 Z");
    var waveFront = document.createElementNS(svgNS, "path");
    waveFront.setAttribute("class", "best-wave-path best-wave-front");
    waveFront.setAttribute("d", "M0,126 C220,76 420,162 660,116 C880,74 1040,146 1200,112 L1200,180 L0,180 Z");
    var waveGlow = document.createElementNS(svgNS, "path");
    waveGlow.setAttribute("class", "best-wave-line");
    waveGlow.setAttribute("d", "M0,126 C220,76 420,162 660,116 C880,74 1040,146 1200,112");
    waveSvg.appendChild(waveBack);
    waveSvg.appendChild(waveFront);
    waveSvg.appendChild(waveGlow);
    waveWrap.appendChild(waveSvg);

    // Top row: Golden BEST RATE badge on left, glowing live status pill on right
    var headerRow = el("div", "", banner, "best-header");
    el("span", "★ BEST RATE", headerRow, "badge-best-rate");
    var statusPill = el("span", "", headerRow, "best-status-pill");
    el("span", "", statusPill, "live-dot");
    el("span", topBadge.label, statusPill);

    // Main 4-part horizontal centerpiece matching Option 2
    var bodyRow = el("div", "", banner, "best-body");

    // 1. Provider branding (left)
    var provCol = el("div", "", bodyRow, "best-provider");
    provCol.appendChild(makeAvatar(top.name, top.logos, top.alias));
    var provTitles = el("div", "", provCol, "best-provider-titles");
    el("h2", top.name, provTitles, "summary-title");
    el("p", isBankItem(top) ? "Bank transfer · Verified quote" : "Highest verified payout", provTitles, "best-provider-sub");

    // 2. Large recipient payout (center)
    var payoutCol = el("div", "", bodyRow, "best-payout-col");
    el("div", num(top.recipientGets) + " " + meta.t, payoutCol, "summary-payout");
    el("div", "Recipient gets", payoutCol, "summary-payout-label");
    if (worst && diff > 0.01) {
      el("div", "Saves " + num(diff) + " " + meta.t + " vs " + worst.name, payoutCol, "summary-diff");
    }

    // 3. Exchange rate, fee & delivery time (mid-right)
    var metaCol = el("div", "", bodyRow, "best-meta-col");
    el("div", "1 " + meta.s + " = " + num(top.exchangeRate) + " " + meta.t, metaCol, "best-meta-rate");
    el("div", "Fee: " + num(top.transferFee) + " " + top.feeCurrency, metaCol, "best-meta-line");
    var bestSpeed = (top.deliveryEstimate && top.deliveryEstimate.label) || "Check provider speed";
    el("div", "⏱ " + bestSpeed, metaCol, "best-meta-line");

    // 4. Prominent golden Send Money CTA (far right)
    var ctaCol = el("div", "", bodyRow, "best-cta-col");
    if (top.officialUrl) {
      var link = el("a", "", ctaCol, "btn-gold-cta");
      el("span", "Send Money", link);
      el("span", "→", link, "cta-arrow");
      link.href = top.officialUrl;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.setAttribute("aria-label", "Send money with " + top.name);
    }
    el("div", top.source + " · " + formatTimestamp(top.quoteTimestamp), ctaCol, "summary-sub");

    // Compact 4-metric calculator breakdown strip
    var breakdown = el("div", "", banner, "calc-breakdown");
    var items = [
      { label: "You send", val: num(meta.amt) + " " + meta.s, sub: names.of(meta.sc) + " → " + names.of(meta.tc) },
      { label: "Transfer fee", val: num(top.transferFee) + " " + top.feeCurrency, sub: "Converted: " + num(amtConverted) + " " + meta.s },
      { label: "Total cost", val: num(totalCost) + " " + meta.s, sub: "Fee deducted from send amount" },
      { label: "Exchange rate", val: "1 " + meta.s + " = " + num(top.exchangeRate) + " " + meta.t, sub: "Delivery: " + bestSpeed }
    ];
    items.forEach(function (it) {
      var cell = el("div", "", breakdown, "breakdown-item");
      el("span", it.label, cell, "breakdown-label");
      el("strong", it.val, cell, "breakdown-val");
      el("span", it.sub, cell, "breakdown-sub");
    });
  }
  function renderTable() {
    var box = $("results");
    box.textContent = "";
    if (!currentList.length || !currentMeta) return;

    var meta = currentMeta;
    var filtered = filterItems(currentList, currentFilter);
    var sorted = sortItems(filtered, currentSort);
    var bestOverall = sortItems(currentList, "payout")[0];

    // Sync filter button active state
    Array.prototype.forEach.call(document.querySelectorAll("#filter-bar .filter-btn"), function (btn) {
      var active = btn.getAttribute("data-filter") === currentFilter;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });

    if (!sorted.length) {
      var empty = el("p", "No live quotes match this filter for " + names.of(meta.sc) + " → " + names.of(meta.tc) + ". Switch back to All to see every available option.", box, "fine");
      empty.style.padding = "12px 0";
      return;
    }

    var table = el("table", "", box, "cmp-table");
    var thead = el("thead", "", table);
    var hr = el("tr", "", thead);
    ["Provider", "Exchange rate", "Transfer fee", "Recipient payout", "Delivery", "Status", "Action"].forEach(function (label) {
      var th = el("th", label, hr);
      th.scope = "col";
    });

    var tbody = el("tbody", "", table);
    sorted.forEach(function (item, idx) {
      var isBest = bestOverall && item.id === bestOverall.id;
      var tr = el("tr", "", tbody, "cmp-row cmp-row-interactive" + (isBest ? " cmp-row-best" : ""));

      // 1. Provider / Bank + Rank badge
      var tdProv = el("td", "", tr, "cmp-cell-provider");
      tdProv.setAttribute("data-label", "Provider");
      var pWrap = el("div", "", tdProv, "provider-cell");
      el("span", isBest ? "#1" : "#" + (idx + 1), pWrap, "rank-pill" + (isBest ? " rank-pill-best" : ""));
      pWrap.appendChild(makeAvatar(item.name, item.logos, item.alias));
      var pInfo = el("div", "", pWrap, "provider-meta");
      el("span", item.name, pInfo, "provider-name");
      if (isBankItem(item)) {
        el("span", "Bank", pInfo, "type-pill type-bank");
      }

      // 2. Exchange Rate + effective all-in rate after fees
      var tdRate = el("td", "", tr, "cmp-num cmp-cell-rate");
      tdRate.setAttribute("data-label", "Exchange rate");
      el("span", "1 " + meta.s + " = " + num(item.exchangeRate) + " " + meta.t, tdRate, "rate-main");
      var effRate = meta.amt > 0 ? (item.recipientGets / meta.amt) : item.exchangeRate;
      if (item.transferFee > 0 && effRate > 0) {
        el("span", "All-in: 1 " + meta.s + " = " + num(effRate) + " " + meta.t, tdRate, "rate-sub");
      }

      // 3. Transfer Fee / Service charge
      var tdFee = el("td", "", tr, "cmp-num cmp-cell-fee");
      tdFee.setAttribute("data-label", "Transfer fee");
      if (item.transferFee <= 0) {
        el("span", "0 " + item.feeCurrency, tdFee, "fee-main fee-free");
        el("span", "No upfront fee", tdFee, "fee-sub");
      } else {
        el("span", num(item.transferFee) + " " + item.feeCurrency, tdFee, "fee-main");
        el("span", "Service charge", tdFee, "fee-sub");
      }

      // 4. Recipient payout + savings delta vs best
      var tdGets = el("td", "", tr, "cmp-cell-payout");
      tdGets.setAttribute("data-label", "Recipient payout");
      el("strong", num(item.recipientGets) + " " + meta.t, tdGets, "payout-amount");
      if (isBest) {
        el("span", "★ Highest payout", tdGets, "best-tag");
      } else if (bestOverall && bestOverall.recipientGets > item.recipientGets + 0.01) {
        var gap = bestOverall.recipientGets - item.recipientGets;
        el("span", "−" + num(gap) + " " + meta.t + " vs best", tdGets, "payout-delta-diff");
      }

      // 5. Delivery Time
      var speedText = (item.deliveryEstimate && item.deliveryEstimate.label) || "Not disclosed";
      var tdSpeed = el("td", speedText, tr, "cmp-speed");
      tdSpeed.setAttribute("data-label", "Delivery Time");

      // 6. Data Status
      var tdStatus = el("td", "", tr, "cmp-status");
      tdStatus.setAttribute("data-label", "Data Status");
      var stMeta = dataStatusMeta(item);
      el("span", stMeta.label, tdStatus, stMeta.cls);

      // 7. Action + subtle Details toggle
      var tdUpd = el("td", "", tr, "cmp-updated");
      tdUpd.setAttribute("data-label", "Action");
      var updWrap = el("div", "", tdUpd, "updated-cell");
      var rowActs = el("div", "", updWrap, "row-actions");
      if (item.officialUrl) {
        var sendPill = el("a", "Send Money", rowActs, "btn-row-send");
        sendPill.href = item.officialUrl;
        sendPill.target = "_blank";
        sendPill.rel = "noopener noreferrer";
        sendPill.setAttribute("aria-label", "Send money with " + item.name);
      }
      var toggle = el("button", "Details", rowActs, "btn-expand");
      toggle.type = "button";
      toggle.setAttribute("aria-expanded", "false");
      el("span", formatTimestamp(item.quoteTimestamp), updWrap, "updated-time");

      // Expandable detail row
      var detailTr = el("tr", "", tbody, "cmp-detail-row");
      detailTr.hidden = true;
      var detailTd = el("td", "", detailTr);
      detailTd.colSpan = 7;

      var dCard = el("div", "", detailTd, "detail-card");
      var dGrid = el("div", "", dCard, "detail-grid");
      var rowTotal = typeof item.totalCost === "number" ? item.totalCost : meta.amt;

      function addTile(label, val, sub, extraCls) {
        var tile = el("div", "", dGrid, "detail-tile" + (extraCls ? " " + extraCls : ""));
        el("span", label, tile, "detail-tile-label");
        el("strong", val, tile, "detail-tile-val");
        if (sub) el("span", sub, tile, "detail-tile-sub");
      }

      addTile(
        "Transfer fee / charge",
        item.transferFee <= 0 ? "0 " + item.feeCurrency + " (Free)" : num(item.transferFee) + " " + item.feeCurrency,
        "Total cost: " + num(rowTotal) + " " + meta.s,
        item.transferFee <= 0 ? "detail-tile-good" : ""
      );

      addTile(
        "Effective all-in rate",
        "1 " + meta.s + " = " + num(effRate) + " " + meta.t,
        "Quoted rate: 1 " + meta.s + " = " + num(item.exchangeRate) + " " + meta.t
      );

      if (currentRefRate && currentRefRate > 0) {
        var markupPct = ((currentRefRate - item.exchangeRate) / currentRefRate) * 100;
        if (markupPct <= 0.01) {
          addTile("Est. FX markup", "At or better than mid-market", "vs indicative mid-market (" + num(currentRefRate) + ")", "detail-tile-good");
        } else {
          var estMarkupCost = (markupPct / 100) * Math.max(0, meta.amt - item.transferFee);
          addTile("Est. FX markup", markupPct.toFixed(2) + "% (~" + num(estMarkupCost) + " " + meta.s + ")", "vs indicative mid-market (" + num(currentRefRate) + ")");
        }
      } else {
        addTile("Est. FX markup", "Not available", "Indicative mid-market reference unavailable");
      }

      addTile(
        "Recalculated net payout",
        num(item.recalculatedRecipientGets) + " " + meta.t,
        "(" + num(meta.amt) + " − " + num(item.transferFee) + ") × " + num(item.exchangeRate)
      );

      addTile(
        "Delivery & source",
        speedText,
        "Source: " + item.source
      );

      addTile(
        "Quote timestamp",
        formatTimestamp(item.quoteTimestamp),
        "Retrieved: " + formatFullTimestamp(item.retrievedAt)
      );

      if (item.notes) {
        el("div", item.notes, dCard, "detail-note");
      }

      var actionRow = el("div", "", dCard, "detail-actions");
      if (item.officialUrl) {
        var visit = el("a", "Visit " + item.name + " ↗", actionRow, "btn-primary");
        visit.href = item.officialUrl;
        visit.target = "_blank";
        visit.rel = "noopener noreferrer";
      }

      function toggleDetail() {
        var open = detailTr.hidden;
        detailTr.hidden = !open;
        tr.classList.toggle("cmp-row-open", open);
        toggle.setAttribute("aria-expanded", open ? "true" : "false");
        toggle.textContent = open ? "Hide ▴" : "Details ▾";
      }
      toggle.textContent = "Details ▾";
      toggle.addEventListener("click", function (ev) {
        ev.stopPropagation();
        toggleDetail();
      });
      tr.addEventListener("click", function (ev) {
        if (ev.target && ev.target.closest && ev.target.closest("a, button")) return;
        toggleDetail();
      });
    });
  }

  function renderDirectoryFallback(liveAliases, sc, tc, t, hasLiveQuotes) {
    var box = $("directory-providers");
    if (!box) return;
    box.textContent = "";

    var liveSet = {};
    (liveAliases || []).forEach(function (a) { liveSet[String(a).toLowerCase()] = true; });
    var excluded = (CFG.excludedAliases || ["instarem"]).map(function (x) { return x.toLowerCase(); });

    // Corridor-eligible transfer services without a live quote in this feed
    var dirProviders = (CFG.providers || []).filter(function (p) {
      var alias = String(p.alias || "").toLowerCase();
      if (!alias || excluded.indexOf(alias) !== -1 || liveSet[alias]) return false;
      var sList = p.supportedSendCountries || p.sendCountries;
      var rList = p.supportedReceiveCountries || p.receiveCountries;
      if (sList && rList) {
        return sList.indexOf(sc) !== -1 && rList.indexOf(tc) !== -1;
      }
      if (p.destinations && p.destinations.indexOf(t) === -1) return false;
      if (sList && sList.indexOf(sc) === -1) return false;
      if (rList && rList.indexOf(tc) === -1) return false;
      return true;
    }).sort(function (a, b) {
      if (a.alias === "taptap-send") return -1;
      if (b.alias === "taptap-send") return 1;
      return 0;
    }).map(function (p) {
      var payoutList = (p.payouts && p.payouts[t]) ? p.payouts[t].join(", ") : "Bank deposit / local payout (confirm on provider site)";
      return {
        alias: p.alias,
        name: p.name,
        type: "moneyTransferProvider",
        url: p.url,
        detailsUrl: p.detailsUrl || "",
        summary: "Payout methods: " + payoutList,
        note: p.note || "Direct API not connected — check live exchange rate and fee directly on the official website."
      };
    });

    // Corridor-eligible banks without a live quote in this feed
    var dirBanks = (CFG.banks || []).filter(function (b) {
      var alias = String(b.alias || "").toLowerCase();
      if (!alias || liveSet[alias]) return false;
      if (b.countries && b.countries.length) {
        var inCorridor = b.countries.indexOf(sc) !== -1 || b.countries.indexOf(tc) !== -1;
        var destOk = !b.destinations || !b.destinations.length || b.destinations.indexOf(t) !== -1;
        return inCorridor && destOk;
      }
      var sendMatch = b.sendCountries && b.sendCountries.indexOf(sc) !== -1;
      var recvMatch = b.receiveCountries && b.receiveCountries.indexOf(tc) !== -1;
      var sendToTarget = sendMatch && (!b.receiveCountries || recvMatch);
      var localReceiveBank = b.receiveOnlyCountries && b.receiveOnlyCountries.indexOf(tc) !== -1;
      return sendToTarget || localReceiveBank;
    }).map(function (b) {
      var ch = b.channels || b.payouts;
      return {
        alias: b.alias,
        name: b.name,
        type: "bank",
        url: b.url,
        detailsUrl: "",
        summary: (ch ? ch.join(", ") : "International wire") + (b.speed ? " · " + b.speed : ""),
        note: b.note || "Bank transfer rates are account-specific and not published via a public quote API."
      };
    });

    var combined = dirProviders.concat(dirBanks);
    if (!combined.length) { box.hidden = true; return; }
    box.hidden = false;

    // Prominent TapTap Send callout whenever it genuinely supports this corridor without a public API
    var taptapItem = dirProviders.filter(function (x) { return String(x.alias || "").toLowerCase() === "taptap-send"; })[0];
    if (taptapItem && hasLiveQuotes) {
      var ttCard = el("div", "", box, "taptap-featured-card");
      var ttLeft = el("div", "", ttCard, "taptap-left");
      ttLeft.appendChild(makeAvatar(taptapItem.name, null, taptapItem.alias));
      var ttInfo = el("div", "", ttLeft, "taptap-info");
      var ttHead = el("div", "", ttInfo, "taptap-head");
      el("strong", taptapItem.name, ttHead, "taptap-name");
      el("span", "Corridor supported · Official site rate", ttHead, "qbadge qbadge-dir");
      el("p", taptapItem.summary + " — Live rate is shown directly on TapTap Send (no public API).", ttInfo, "taptap-desc");
      if (taptapItem.url) {
        var ttBtn = el("a", "Check TapTap Send Rate ↗", ttCard, "btn-taptap-cta");
        ttBtn.href = taptapItem.url;
        ttBtn.target = "_blank";
        ttBtn.rel = "noopener noreferrer";
      }
    }

    var container = box;
    if (hasLiveQuotes) {
      // Compact collapsible drawer when live quotes ARE already populated — no scary "Live quotes unavailable" banner.
      var details = el("details", "", box, "dir-details");
      var highlighted = combined.slice(0, 3).map(function (x) { return x.name; }).join(", ");
      el(
        "summary",
        "Also serving this corridor: " + highlighted + (combined.length > 3 ? " + " + (combined.length - 3) + " more" : "") + " (direct API not connected — check official sites)",
        details,
        "dir-summary"
      );
      el("p", "These institutions serve this corridor but require partner API credentials or customer login for live transfer quotes. No rates or fees are estimated.", details, "fine");
      container = details;
    } else {
      el("h3", "Eligible providers & banks on this corridor (direct API not connected)", box);
      el("p", "No configured live feed returned a country-verified quote for this corridor. Check official rates directly below instead of relying on estimates.", box, "fine");
    }

    var grid = el("div", "", container, "dir-grid");
    combined.forEach(function (item) {
      var card = el("article", "", grid, "dir-card");
      var head = el("div", "", card, "quote-head");
      var hLeft = el("div", "", head, "dir-title-wrap");
      hLeft.appendChild(makeAvatar(item.name, null, item.alias));
      el("h4", item.name, hLeft);
      el("span", item.type === "bank" ? "Bank · Official site" : "Transfer service · Official site", head, "qbadge qbadge-dir");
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

  function scheduleAutoRefresh() {
    if (autoRefreshTimer) {
      clearInterval(autoRefreshTimer);
      autoRefreshTimer = null;
    }
    var ms = Number(CFG.autoRefreshMs) || 120000;
    if (!autoRefreshEnabled || ms < 60000) return;
    autoRefreshTimer = setInterval(function () {
      if (!document.hidden) compare(true);
    }, ms);
  }

  function updateHeroMap(sc, tc) {
    var box = $("hero-world-map");
    if (!box || !window.SENDRATE_MAP || typeof window.SENDRATE_MAP.render !== "function") return;
    window.SENDRATE_MAP.render(box, sc, tc, names.of(sc), names.of(tc));
  }

  function compare(bypassCache) {
    reset();
    var s = $("fromCur").value, t = $("toCur").value;
    var sc = $("fromCountry").value, tc = $("toCountry").value;
    updateHeroMap(sc, tc);
    var amt = parseAmt($("amount").value), id = seq;
    if (!(amt > 0 && amt <= MAX_AMOUNT)) {
      $("status").textContent = "Enter an amount above zero and no more than 1,000,000,000.";
      return;
    }
    try { history.replaceState(null, "", "?send=" + sc + "&receive=" + tc + "&amount=" + amt + "&sc=" + s + "&tc=" + t); } catch (e) {}
    $("status").textContent = "Checking live provider and bank rates…";

    var req = {
      sendCountry: sc,
      receiveCountry: tc,
      sourceCurrency: s,
      targetCurrency: t,
      sendAmount: amt,
      paymentMethod: "bank"
    };

    var instant = (!bypassCache && ENGINE && typeof ENGINE.getCached === "function") ? ENGINE.getCached(req) : null;
    if (instant && instant.quotes.length) {
      currentList = instant.quotes;
      currentMeta = { s: s, t: t, sc: sc, tc: tc, amt: amt, generatedAt: instant.generatedAt };
      renderReferenceRates(instant.referenceRates, amt, s, t);
      renderStatusChips(instant.quotes, sc, tc, s, t, instant.generatedAt, instant.quotes.length);
      if ($("receive-preview")) $("receive-preview").textContent = formatCurAmount(instant.quotes[0].recipientGets, t);
      renderBestOffer(sortItems(instant.quotes, "payout"), currentMeta);
      if ($("calc-toolbar")) $("calc-toolbar").hidden = false;
      renderTable();
    } else {
      renderLoadingSkeleton();
    }

    ENGINE.compare(req, { bypassCache: !!bypassCache }).then(function (payload) {
      if (id !== seq) return;
      var list = payload.quotes || [];
      var refs = payload.referenceRates || [];
      var statuses = payload.sourceStatuses || [];
      var liveAliases = list.map(function (q) { return q.alias; });

      renderSourceStatuses(statuses);
      renderReferenceRates(refs, amt, s, t);

      currentList = list;
      currentMeta = { s: s, t: t, sc: sc, tc: tc, amt: amt, generatedAt: payload.generatedAt };

      var bankCount = list.filter(isBankItem).length;
      var trCount = list.length - bankCount;
      var cachedCount = list.filter(function (x) { return x.freshness === "cached"; }).length;
      var failedQuoteSources = statuses.filter(function (st) {
        return (st.category === "provider_aggregator" || st.category === "direct_provider")
          && (st.status === "error" || st.status === "rate_limited");
      });

      if (list.length) {
        renderStatusChips(list, sc, tc, s, t, payload.generatedAt, cachedCount);
        var byPayout = sortItems(list, "payout");
        if ($("receive-preview")) {
          $("receive-preview").textContent = formatCurAmount(byPayout[0].recipientGets, t);
          $("receive-preview").title = "Best verified payout (" + byPayout[0].name + ")";
        }
        renderBestOffer(byPayout, currentMeta);
        if ($("calc-toolbar")) $("calc-toolbar").hidden = false;
        renderTable();
      } else {
        if ($("receive-preview")) {
          if (refs.length && typeof refs[0].recipientGets === "number") {
            $("receive-preview").textContent = "≈ " + formatCurAmount(refs[0].recipientGets, t);
            $("receive-preview").title = "Indicative market reference (not a provider quote)";
          } else {
            $("receive-preview").textContent = "—";
          }
        }
        if (failedQuoteSources.length) {
          $("status").textContent = "Live quote service could not be reached right now ("
            + failedQuoteSources.map(function (f) { return f.label + ": " + f.detail; }).join("; ")
            + "). See official reference rates above and check providers directly below.";
        } else {
          $("status").textContent = "No verified quotes available for " + names.of(sc) + " (" + s + ") → " + names.of(tc) + " (" + t + ") from configured live feeds. See reference rates above and eligible corridor providers/banks below.";
        }
      }

      renderDirectoryFallback(liveAliases, sc, tc, t, list.length > 0);
      scheduleAutoRefresh();
    }).catch(function () {
      if (id === seq) {
        $("status").textContent = "Live quote service could not be reached right now. Please try again shortly.";
        renderDirectoryFallback([], sc, tc, t, false);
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

  if ($("refresh-quotes")) {
    $("refresh-quotes").addEventListener("click", function () {
      compare(true);
    });
  }

  if ($("toggle-autorefresh")) {
    $("toggle-autorefresh").addEventListener("click", function () {
      autoRefreshEnabled = !autoRefreshEnabled;
      var btn = $("toggle-autorefresh");
      btn.setAttribute("aria-pressed", autoRefreshEnabled ? "true" : "false");
      btn.textContent = autoRefreshEnabled ? "Auto-refresh: 2m" : "Auto-refresh: Paused";
      scheduleAutoRefresh();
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
        bestRecv: top.recipientGets,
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

  function syncCountryForCurrency(curSelectId, countrySelectId) {
    var code = $(curSelectId).value;
    var curCountry = $(countrySelectId).value;
    if (C[curCountry] === code) return;
    if (CUR_TO_COUNTRY[code]) {
      $(countrySelectId).value = CUR_TO_COUNTRY[code];
    }
  }

  $("fromCountry").onchange = function () {
    $("fromCur").value = C[$("fromCountry").value];
    updatePresetChips($("fromCur").value, parseAmt($("amount").value));
    compare(false);
  };
  $("toCountry").onchange = function () {
    $("toCur").value = C[$("toCountry").value];
    compare(false);
  };
  $("fromCur").onchange = function () {
    syncCountryForCurrency("fromCur", "fromCountry");
    updatePresetChips($("fromCur").value, parseAmt($("amount").value));
    compare(false);
  };
  $("toCur").onchange = function () {
    syncCountryForCurrency("toCur", "toCountry");
    compare(false);
  };
  if ($("amount-presets")) {
    Array.prototype.forEach.call($("amount-presets").querySelectorAll(".preset-chip"), function (btn) {
      btn.addEventListener("click", function () {
        var val = btn.getAttribute("data-amount");
        $("amount").value = val;
        updatePresetChips($("fromCur").value, Number(val));
        compare(false);
      });
    });
  }
  $("amount").addEventListener("input", function () {
    updatePresetChips($("fromCur").value, parseAmt($("amount").value));
  });
  $("amount").onkeydown = function (e) { if (e.key === "Enter") compare(false); };
  $("go").onclick = function () { compare(false); };
  updatePresetChips($("fromCur").value, parseAmt($("amount").value));
  compare(false);
})();
