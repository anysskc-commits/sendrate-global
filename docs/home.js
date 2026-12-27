(function () {
  "use strict";
  var $ = function (i) { return document.getElementById(i); }, CFG = window.SENDRATE_CONFIG, seq = 0;
  var C = {US:"USD",GB:"GBP",CA:"CAD",AU:"AUD",NZ:"NZD",DE:"EUR",FR:"EUR",ES:"EUR",IT:"EUR",NL:"EUR",IE:"EUR",PT:"EUR",AT:"EUR",BE:"EUR",CH:"CHF",SE:"SEK",NO:"NOK",DK:"DKK",PL:"PLN",AE:"AED",SA:"SAR",QA:"QAR",KW:"KWD",OM:"OMR",BH:"BHD",JP:"JPY",KR:"KRW",CN:"CNY",HK:"HKD",SG:"SGD",MY:"MYR",TH:"THB",ID:"IDR",PH:"PHP",VN:"VND",IN:"INR",NP:"NPR",PK:"PKR",BD:"BDT",LK:"LKR",TR:"TRY",EG:"EGP",MA:"MAD",NG:"NGN",GH:"GHS",KE:"KES",ZA:"ZAR",BR:"BRL",MX:"MXN",CO:"COP",PE:"PEN",AR:"ARS",CL:"CLP"};
  var QUICK = [["US", "IN"], ["GB", "PH"], ["US", "NP"], ["DE", "US"], ["US", "MX"]];
  var names = new Intl.DisplayNames(["en"], { type: "region" }), cur = new Intl.DisplayNames(["en"], { type: "currency" });
  function flag(c) { return String.fromCodePoint(127397 + c.charCodeAt(0), 127397 + c.charCodeAt(1)); }
  function num(n) { return n.toLocaleString("en-US", { maximumFractionDigits: n < 1 ? 6 : 2 }); }
  function parseAmt(v) {
    var clean = String(v || "").replace(/[\u0966-\u096F]/g, function (d) { return String(d.charCodeAt(0) - 0x0966); }).replace(/[,\s]/g, "");
    return parseFloat(clean);
  }
  function opt(sel, value, text) { var o = document.createElement("option"); o.value = value; o.textContent = text; sel.appendChild(o); }
  function el(tag, text, parent, cls) {
    var e = document.createElement(tag);
    if (text) e.textContent = text;
    if (cls) e.className = cls;
    if (parent) parent.appendChild(e);
    return e;
  }
  function time(v) {
    var m = /^PT(?:(\d+)H)?(?:(\d+)M)?(?:[\d.]+S)?$/.exec(v || "");
    if (!m) return "";
    var h = +(m[1] || 0), min = +(m[2] || 0);
    return h >= 48 ? Math.round(h / 24) + " days" : h ? h + " h" : min + " min";
  }
  Object.keys(C).sort(function (a, b) { return names.of(a).localeCompare(names.of(b)); }).forEach(function (k) {
    opt($("fromCountry"), k, flag(k) + " " + names.of(k)); opt($("toCountry"), k, flag(k) + " " + names.of(k));
  });
  Array.from(new Set(Object.values(C))).sort().forEach(function (k) {
    opt($("fromCur"), k, k + ", " + cur.of(k)); opt($("toCur"), k, k + ", " + cur.of(k));
  });
  var q = new URLSearchParams(location.search), home = (navigator.language || "").split("-")[1];
  var qsSend = (q.get("send") || "").toUpperCase(), qsRecv = (q.get("receive") || "").toUpperCase();
  var a = C[qsSend] ? qsSend : C[home] ? home : "US";
  var b = C[qsRecv] ? qsRecv : a === "IN" ? "US" : "IN";
  $("fromCountry").value = a; $("toCountry").value = b; $("fromCur").value = C[a]; $("toCur").value = C[b];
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

  function reset() { seq++; $("results").textContent = ""; $("status").textContent = "Press Compare to see quotes."; $("ref").textContent = ""; }
  function compare() {
    reset();
    var s = $("fromCur").value, t = $("toCur").value, sc = $("fromCountry").value, tc = $("toCountry").value, amt = parseAmt($("amount").value), id = seq;
    if (!(amt > 0 && amt <= MAX_AMOUNT)) { $("status").textContent = "Enter an amount above zero and no more than 1,000,000,000."; return; }
    try { history.replaceState(null, "", "?send=" + sc + "&receive=" + tc + "&amount=" + amt + "&sc=" + s + "&tc=" + t); } catch (e) {}
    $("status").textContent = "Checking live quotes…";
    var mid = null;
    var ref = s === t ? Promise.resolve() : SR.get(CFG.ratesApi + "?base=" + s + "&quotes=" + t, 3600000).then(function (e) {
      var r = e.data && e.data[0];
      if (id !== seq || !r || !(r.rate > 0)) return;
      mid = r.rate;
      $("ref").textContent = "Reference rate: 1 " + s + " = " + r.rate + " " + t + " (Frankfurter, dated " + r.date + (e.stale ? ", saved copy" : "") + ").";
    }).catch(function () {});
    var url = CFG.comparisonApi + "?sourceCurrency=" + s + "&targetCurrency=" + t + "&sendAmount=" + amt + "&sourceCountry=" + sc + "&targetCountry=" + tc;
    Promise.all([SR.get(url, 300000), ref]).then(function (res) {
      if (id !== seq) return;
      var e = res[0], list = [];
      (e.data && e.data.providers || []).forEach(function (p) {
        if (!p || String(p.alias).toLowerCase() === "instarem") return;
        var ok = (p.quotes || []).filter(function (x) {
          return x.receivedAmount > 0 && x.rate > 0 && x.fee >= 0 && x.sourceCountry === sc && x.targetCountry === tc;
        }).sort(function (x, y) { return y.receivedAmount - x.receivedAmount; });
        if (ok.length) list.push({ name: p.name || p.alias, q: ok[0] });
      });
      list.sort(function (x, y) { return y.q.receivedAmount - x.q.receivedAmount; });
      $("status").textContent = list.length ? list.length + " verified quotes for " + names.of(sc) + " to " + names.of(tc) + ", highest amount received first. Retrieved " + new Date(e.at).toLocaleString() + (e.stale ? " (saved copy, the service could not be reached)" : "") + "."
        : "No verified quotes for this route. This does not mean no company serves it.";
      var topRecv = list.length ? list[0].q.receivedAmount : 0;
      list.forEach(function (i, idx) {
        var x = i.q, card = el("article", "", $("results"), idx === 0 ? "quote quote-best" : "quote"), d = (x.deliveryEstimation || {}).duration || {};
        var head = el("div", "", card, "quote-head");
        el("h3", i.name, head);
        el("span", idx === 0 ? "#1 Highest payout" : "#" + (idx + 1), head, idx === 0 ? "quote-badge quote-badge-best" : "quote-badge");
        var payoutRow = el("div", "", card, "quote-payout-row");
        el("strong", "Receives " + num(x.receivedAmount) + " " + t, payoutRow);
        if (idx > 0 && topRecv > x.receivedAmount) {
          el("span", "−" + num(topRecv - x.receivedAmount) + " " + t + " vs #1", payoutRow, "quote-diff");
        }
        el("p", "Fee " + num(x.fee) + " " + s + " · Rate " + x.rate + " · Effective rate after fee " + (x.receivedAmount / amt).toPrecision(6) + (mid ? " · " + ((x.rate / mid - 1) * 100).toFixed(2) + "% vs reference" : "") + ".", card);
        el("p", "Speed: " + (time(d.max) ? "up to " + time(d.max) : "not supplied") + " · Payout method: not supplied, check with provider.", card);
        if (Math.abs((amt - x.fee) * x.rate - x.receivedAmount) > x.receivedAmount * 0.01) el("p", "Check this quote: the amount received does not match the rate and fee shown. Confirm with the provider.", card, "quote-warning");
        el("small", "Source: Wise comparison data. Collected " + (x.dateCollected ? new Date(x.dateCollected).toLocaleString() : "date not supplied") + ".", card);
      });
    }).catch(function () { if (id === seq) $("status").textContent = "Quotes could not be loaded for this route. Try again later."; });
  }
  ["from", "to"].forEach(function (p) { $(p + "Country").onchange = function () { $(p + "Cur").value = C[this.value]; reset(); }; $(p + "Cur").onchange = reset; });
  $("amount").oninput = reset;
  $("amount").onkeydown = function (ev) { if (ev.key === "Enter") { ev.preventDefault(); compare(); } };
  $("go").onclick = compare;
  compare();
})();
