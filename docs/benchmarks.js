/* Past prices from the World Bank survey for one route. Dated, never ranked, never mixed with current quotes. */
window.SRBenchmarks = (function () {
  "use strict";
  var U = window.SRUi, D = window.SRData;
  var PAYOUT = { bank_deposit: "Bank deposit", cash_pickup: "Cash pickup", mobile_wallet: "Mobile wallet", card: "Card" };
  var LIMIT = 12, route = "";

  function cell(tr, v, cls) { U.el("td", v === null || v === undefined || v === "" ? "Not recorded" : v, tr, cls); }
  function draw(box, d, to, all) {
    var rows = d.services.filter(function (r) { return r.to === to; });
    box.textContent = "";
    box.hidden = !rows.length;
    if (!rows.length) return;
    var days = rows.map(function (r) { return r.date; }).sort(), cur = rows[0].currency;
    var month = new Date(days[days.length - 1] + "T00:00:00Z").toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });
    var det = U.el("details", "", box), sum = U.el("summary", "", det);
    U.el("h2", "Past prices on this route, " + month, sum);
    U.el("p", "These are not current quotes. The World Bank checked " + rows.length + " services from " + U.country(d.country) + " to " + U.country(to) + " in its " + d.survey +
      " survey. Use them to see who serves the route and what they used to charge.", det);
    var table = U.el("table", "", U.el("div", "", det, "dash-scroll"), "dash rv-table"), head = U.el("tr", "", U.el("thead", "", table));
    U.el("caption", "Past total cost, with the exchange-rate margin included", table, "sr-only");
    ["Provider", "Total cost", "Fee", "Paid by", "Received as", "Speed"].forEach(function (t, i) { U.el("th", t, head, i === 1 || i === 2 ? "num" : "").scope = "col"; });
    var body = U.el("tbody", "", table);
    rows.slice(0, all ? rows.length : LIMIT).forEach(function (r) {
      var tr = U.el("tr", "", body), s = r.small;
      U.el("th", r.provider, tr).scope = "row";
      cell(tr, s[3].toFixed(2) + "%", "num");
      cell(tr, s[1] === null ? null : U.amount(s[1], r.currency), "num");
      cell(tr, r.payIn);
      cell(tr, PAYOUT[r.payOut]);
      cell(tr, r.speed);
    });
    if (!all && rows.length > LIMIT) {
      var b = U.el("button", "Show all " + rows.length, det, "btn-secondary");
      b.type = "button";
      b.addEventListener("click", function () { draw(box, d, to, true); box.querySelector("details").open = true; });
    }
    var p = U.el("p", "For sending " + U.amount(rows[0].small[0], cur) + ". Source: ", det, "fine");
    U.link(p, d.sourceUrl, d.attribution);
    p.appendChild(document.createTextNode(" (" + d.licence + "). The World Bank does not endorse SendRate."));
  }
  function show(from, to) {
    var box = document.getElementById("past-prices");
    if (!box || !D) return;
    var key = from + to;
    if (key === route) return;
    route = key;
    box.hidden = true;
    D.json("benchmarks.json").then(function (i) {
      return i.countries.indexOf(from) === -1 ? null : D.json("benchmark-" + from + ".json");
    }).then(function (d) { if (route === key && d) draw(box, d, to, false); }).catch(function () { if (route === key) route = ""; });
  }
  var page = document.getElementById("rates-view");
  if (page && page.hasAttribute("data-from")) show(page.getAttribute("data-from"), page.getAttribute("data-to"));
  return { show: show };
})();
