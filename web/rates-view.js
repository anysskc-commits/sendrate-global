/* Current published rates and history for one corridor page, one provider page, or the analytics page. */
(function () {
  "use strict";
  var U = window.SRUi, D = window.SRData, $ = function (i) { return document.getElementById(i); };
  var root = $("rates-view");

  function cols(table, labels) {
    var tr = U.el("tr", "", U.el("thead", "", table));
    labels.forEach(function (l) { U.el("th", l, tr, /gets|Rate|market/.test(l) ? "num" : "").scope = "col"; });
    return U.el("tbody", "", table);
  }
  function failed() { root.textContent = "Rates could not be loaded right now. Please reload the page."; }

  /* ---- corridor page ---- */
  function corridor() {
    var from = root.getAttribute("data-from"), cur = root.getAttribute("data-currency"), to = root.getAttribute("data-to"), toCur = root.getAttribute("data-to-currency");
    var input = $("rv-amount");
    D.rates().then(function (d) {
      var mine = d.rows.filter(function (e) { return e.country === from && e.toCurrency === toCur && (!e.toCountry || e.toCountry === to); });
      function draw() {
        root.textContent = "";
        var amt = parseFloat(String(input.value).replace(/[,\s]/g, ""));
        if (!(amt > 0) || amt > 1e9) { U.el("p", "Enter an amount above zero.", root, "fine"); return; }
        if (!mine.length) { U.el("p", "No current published rate for this route.", root); return; }
        var list = window.SRCost.rank(mine.map(function (e) {
          var r = window.SRCost.compute({ amount: amt, rate: e.rate, fee: D.feeFor(e.fee, amt), referenceRate: e.referenceRate });
          r.e = e;
          return r;
        }));
        var wrap = U.el("div", "", root, "dash-scroll"), body = cols(U.el("table", "", wrap, "dash rv-table"), ["Provider", "Recipient gets", "Rate", "Fee", "Updated"]);
        list.forEach(function (r) {
          var tr = U.el("tr", "", body), th = U.el("th", "", tr), e = r.e;
          th.scope = "row";
          U.link(th, e.sourceUrl, e.provider);
          var td = U.el("td", r.complete ? U.amount(r.payout, toCur) : U.amount(r.payoutBeforeFees, toCur), tr, "num");
          if (!r.complete) U.el("span", "before fees", td, "rv-sub");
          U.el("td", U.rate(e.rate), tr, "num");
          U.el("td", !r.complete ? "Not published" : r.fee === 0 ? "No fee" : (e.fee.maximum ? "Up to " : "") + U.amount(r.fee, cur), tr);
          U.el("td", U.when(e.publishedAt || e.fetchedAt), tr);
        });
        U.el("p", "Rates last collected " + U.when(d.generatedAt).toLowerCase() + ". Providers with a published fee come first, by amount received. The rest are ordered by rate only, because their fee is not known.", root, "fine");
      }
      input.addEventListener("input", draw);
      draw();
    }).catch(failed);
    history(from, toCur, to, $("rv-chart"));
  }

  /* ---- provider page ---- */
  function provider() {
    var ids = root.getAttribute("data-sources").split(" "), name = root.getAttribute("data-provider");
    D.rates().then(function (d) {
      var mine = d.rows.filter(function (e) { return ids.indexOf(e.sourceId) !== -1; });
      root.textContent = "";
      if (!mine.length) { U.el("p", name + " has no current rate. Its last one is more than 48 hours old, or the source is switched off.", root); return; }
      mine.sort(function (a, b) { return a.country.localeCompare(b.country) || a.toCurrency.localeCompare(b.toCurrency); });
      var body = cols(U.el("table", "", U.el("div", "", root, "dash-scroll"), "dash rv-table"), ["Route", "Rate", "Against market rate", "Fee", "Updated"]);
      mine.forEach(function (e) {
        var tr = U.el("tr", "", body), th = U.el("th", "", tr), where = e.toCountry ? U.country(e.toCountry) + " (" + e.toCurrency + ")" : e.toCurrency;
        th.scope = "row";
        U.el("a", U.country(e.country) + " → " + where, th).href = "index.html?send=" + e.country + (e.toCountry ? "&receive=" + e.toCountry : "") + "&from=" + e.currency + "&to=" + e.toCurrency;
        U.el("td", "1 " + e.currency + " = " + U.rate(e.rate), tr, "num");
        var gap = e.referenceRate > 0 ? (e.rate / e.referenceRate - 1) * 100 : null;
        U.el("td", gap === null ? "Unavailable" : (gap > 0 ? "+" : gap < 0 ? "−" : "") + Math.abs(gap).toFixed(2) + "%", tr, "num");
        U.el("td", !e.fee ? "Not published" : e.fee.kind === "info" ? e.fee.text : "Published, depends on amount", tr);
        U.el("td", U.when(e.publishedAt || e.fetchedAt), tr);
      });
      U.el("p", "Rates last collected " + U.when(d.generatedAt).toLowerCase() + ".", root, "fine");
    }).catch(failed);
  }

  /* ---- history chart ---- */
  var SLOTS = 5;
  function history(from, toCur, to, box) {
    if (!box) return;
    box.textContent = "Loading history…";
    D.json("history-" + from + ".json").then(function (h) {
      var keys = Object.keys(h.series).filter(function (k) {
        var l = h.labels[k];
        return k.indexOf("ref:") !== 0 && l[1] === toCur && (!l[2] || !to || l[2] === to);
      });
      function last(k) { var v = h.series[k].filter(function (x) { return x !== null; }); return v[v.length - 1]; }
      keys.sort(function (a, b) { return last(b) - last(a); });
      if (!keys.length) { box.textContent = "No history is stored for this route yet."; return; }
      var extra = keys.length - SLOTS;
      var series = keys.slice(0, SLOTS).map(function (k, i) { return { name: h.labels[k][0], values: h.series[k], cls: "s" + (i + 1) }; });
      if (h.series["ref:" + toCur]) series.push({ name: "Market reference", values: h.series["ref:" + toCur], cls: "sref" });
      window.SRLineChart(box, { dates: h.dates, series: series, label: "Daily " + h.currency + " to " + toCur + " rate by provider. Use the left and right arrow keys to read each day." });
      var first = new Date(h.dates[0] + "T00:00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
      U.el("p", toCur + " per 1 " + h.currency + ", last rate collected each day. SendRate began recording on " + first + "." + (extra > 0 ? " Showing the " + SLOTS + " highest of " + keys.length + " providers." : ""), box, "fine");
      var det = U.el("details", "", box), body;
      U.el("summary", "Show as a table", det);
      body = cols(U.el("table", "", U.el("div", "", det, "dash-scroll"), "dash rv-table"), ["Date"].concat(series.map(function (s) { return s.name; })));
      h.dates.slice().reverse().forEach(function (d, r) {
        var tr = U.el("tr", "", body), i = h.dates.length - 1 - r;
        U.el("th", d, tr).scope = "row";
        series.forEach(function (s) { U.el("td", s.values[i] === null ? "No rate" : U.rate(s.values[i]), tr, "num"); });
      });
    }).catch(function () { box.textContent = "History could not be loaded right now."; });
  }

  /* ---- analytics page ---- */
  function analytics() {
    var pick = $("ph-route"), box = $("ph-chart");
    D.json("coverage.json").then(function (c) {
      var list = c.corridors.filter(function (r) { return r.published.length > 1; });
      list.forEach(function (r) { U.option(pick, [r.from, r.toCurrency, r.to || ""].join(":"), U.country(r.from) + " → " + (r.to ? U.country(r.to) : r.toCurrency) + " (" + r.published.length + " providers)"); });
      function go() { var v = pick.value.split(":"); history(v[0], v[1], v[2], box); }
      pick.addEventListener("change", go);
      go();
    }).catch(function () { box.textContent = "History could not be loaded right now."; });
  }

  if (root && root.hasAttribute("data-from")) corridor();
  else if (root && root.hasAttribute("data-sources")) provider();
  if ($("ph-route")) analytics();
})();
