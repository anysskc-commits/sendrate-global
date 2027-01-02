/* Corridor coverage matrix. Reads data/coverage.json and data/source-health.json. */
(function () {
  "use strict";
  var U = window.SRUi, $ = function (i) { return document.getElementById(i); }, rows = [], known = {}, PAGE = 40, shown = PAGE;

  function dest(r) { return r.to ? U.country(r.to) + " (" + r.toCurrency + ")" : "Any " + r.toCurrency + " country"; }

  function render() {
    var from = $("cov-from").value, to = $("cov-to").value, min = Number($("cov-min").value) || 1;
    var list = rows.filter(function (r) { return (!from || r.from === from) && (!to || (r.to || r.toCurrency) === to) && r.providers >= min; });
    var body = $("cov-rows");
    body.textContent = "";
    list.slice(0, shown).forEach(function (r) {
      var tr = U.el("tr", "", body), th = U.el("th", "", tr);
      th.scope = "row";
      var a = U.el("a", U.country(r.from) + " → " + dest(r), th);
      a.href = "index.html?send=" + r.from + (r.to ? "&receive=" + r.to : "") + "&to=" + r.toCurrency;
      U.el("td", String(r.providers), tr, "num");
      U.el("td", String(r.withFee), tr, "num");
      U.el("td", r.published.concat(r.liveSeen).join(", "), tr, "cov-names");
      U.el("td", r.payouts.length ? r.payouts.join(", ").replace(/_/g, " ") : "Not disclosed", tr);
      U.el("td", r.lastUpdated ? U.when(r.lastUpdated) : "At comparison time", tr);
    });
    $("cov-count").textContent = list.length + (list.length === 1 ? " route" : " routes");
    $("cov-more").hidden = list.length <= shown;
    var miss = $("cov-missing");
    miss.textContent = from && known[from]
      ? "Known in " + U.country(from) + " but without usable rate data: " + known[from].join(", ") + "." : from
      ? "No other providers are recorded for " + U.country(from) + " yet." : "Choose a sending country to see which providers are known there but have no usable rate data.";
  }
  function fill(sel, pairs) {
    pairs.sort(function (a, b) { return a[1].localeCompare(b[1]); }).forEach(function (p) { U.option(sel, p[0], p[1]); });
  }

  window.SRData.json("coverage.json").then(function (d) {
    rows = d.corridors; known = d.knownWithoutRates;
    var f = {}, t = {};
    rows.forEach(function (r) { f[r.from] = U.country(r.from); t[r.to || r.toCurrency] = dest(r); });
    Object.keys(known).forEach(function (c) { f[c] = U.country(c); });
    fill($("cov-from"), Object.keys(f).map(function (k) { return [k, f[k]]; }));
    fill($("cov-to"), Object.keys(t).map(function (k) { return [k, t[k]]; }));
    var s = d.summary;
    [[s.corridors, "routes with at least one rate"], [s.withThreeOrMore, "routes with three or more providers"], [s.singleProvider, "routes with one provider only"], [s.sendingCountries, "sending countries"]]
      .forEach(function (x) { var c = U.el("div", "", $("cov-kpis"), "metric-cell"); U.el("span", String(x[0]), c, "metric-val"); U.el("span", x[1], c, "metric-label"); });
    ["cov-from", "cov-to", "cov-min"].forEach(function (id) { $(id).addEventListener("change", function () { shown = PAGE; render(); }); });
    $("cov-more").addEventListener("click", function () { shown += PAGE; render(); });
    render();
  }).catch(function () { $("cov-count").textContent = "Coverage data could not be loaded. Please reload the page."; });

  window.SRData.json("source-health.json").then(function (h) {
    $("health-line").textContent = h.counts.ok + " of " + (h.counts.ok + h.counts.failing) + " sources answered in the last refresh, " + U.when(h.refreshAt).toLowerCase() + ".";
    var body = $("health-rows");
    Object.keys(h.sources).sort(function (a, b) { return h.sources[b].consecutiveFailures - h.sources[a].consecutiveFailures || h.sources[a].provider.localeCompare(h.sources[b].provider); }).forEach(function (k) {
      var s = h.sources[k], tr = U.el("tr", "", body);
      U.el("th", s.provider, tr).scope = "row";
      U.el("td", s.state === "ok" ? "Working" : s.state === "disabled" ? (s.approval === "pending" ? "Waiting for approval" : "Switched off") : "Failing (" + s.consecutiveFailures + " in a row)", tr);
      U.el("td", String(s.rates), tr, "num");
      U.el("td", U.when(s.lastSuccess), tr);
    });
  }).catch(function () { $("health-line").textContent = "Source status could not be loaded."; });
})();
