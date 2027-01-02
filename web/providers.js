/* Searchable provider directory. Reads data/providers.json, which is rebuilt with every rate refresh. */
(function () {
  "use strict";
  var U = window.SRUi, $ = function (i) { return document.getElementById(i); };
  var KINDS = { money_transfer: "Transfer service", exchange_house: "Exchange house", bank: "Bank", digital_wallet: "Digital wallet" };
  var PAYOUTS = { bank_deposit: "Bank deposit", cash_pickup: "Cash pickup", mobile_wallet: "Mobile wallet", home_delivery: "Home delivery" };
  var STATUS = {
    live_quotes: ["Quotes", "qbadge qbadge-live"],
    published_rates: ["Published rates", "qbadge qbadge-pub"],
    directory_only: ["No rate data", "qbadge qbadge-dir"]
  };
  var PAGE = 30, shown = PAGE, all = [];
  var pages = (document.body.getAttribute("data-provider-pages") || "").split(" ");

  var surveyed = {};
  function key(n) { return n.toLowerCase().replace(/[^a-z0-9]/g, ""); }

  function names(list) {
    var n = list.map(U.country).sort();
    return n.length > 6 ? n.slice(0, 6).join(", ") + " and " + (n.length - 6) + " more" : n.join(", ");
  }
  function fact(dl, k, v) { if (v) { U.el("dt", k, dl); U.el("dd", v, dl); } }

  var WHY = {
    live_quotes: "Quotes are collected by Wise about once an hour and fetched when you compare.",
    published_rates: "Read from its public rate page about every 30 minutes. Not a checkout quote."
  };
  function card(p, box) {
    var c = U.el("article", "", box, "card dir-entry");
    c.setAttribute("data-integration", p.integration);
    var head = U.el("div", "", c, "dir-entry-head"), t = U.el("div", "", head);
    U.el("h2", p.name, t);
    U.el("span", KINDS[p.category], t, "dir-kind");
    U.el("span", STATUS[p.integration][0], head, STATUS[p.integration][1]);
    var dl = U.el("dl", "", c, "dir-facts");
    fact(dl, "Send from", names(p.sendCountries));
    fact(dl, "Send to", names(p.receiveCountries));
    fact(dl, "Payout", p.payoutMethods.map(function (m) { return PAYOUTS[m] || m; }).join(", "));
    if (p.integration === "directory_only") {
      if (surveyed[key(p.name)]) fact(dl, "Past prices", "In the World Bank survey, from " + names(surveyed[key(p.name)].from));
      U.el("p", p.reason + (p.reviewedOn ? " (checked " + U.when(p.reviewedOn) + ")." : "."), c, "fine");
    } else {
      fact(dl, "Routes with rates", String(p.corridorCount) + (p.integration === "live_quotes" ? " seen in the last survey" : " (" + p.feeCorridorCount + " with a published fee)"));
      fact(dl, p.integration === "live_quotes" ? "Last surveyed" : "Rates updated", U.when(p.lastUpdated));
      U.el("p", p.id === "wise" ? "Wise's own live price, fetched when you compare." : /reuse with a link/.test(p.method) ? p.method + "." : WHY[p.integration], c, "fine");
      if (p.verification === "stale") U.el("p", "No current rate: the last one is more than 48 hours old.", c, "fine");
    }
    var links = U.el("p", "", c, "dir-links");
    if (pages.indexOf(p.id) !== -1) U.el("a", "See current rates", links).href = "provider-" + p.id + ".html";
    U.link(links, p.website, "Official site ↗");
  }

  function render() {
    var q = $("dir-search").value.trim().toLowerCase(), from = $("dir-from").value, to = $("dest-pick").value;
    var type = $("type-pick").value, st = $("dir-status").value, pay = $("dir-payout").value;
    var list = all.filter(function (p) {
      return (!q || p.name.toLowerCase().indexOf(q) !== -1) && (!from || p.sendCountries.indexOf(from) !== -1) &&
        (!to || p.receiveCountries.indexOf(to) !== -1) && (!type || p.category === type) &&
        (!st || (st === "rates" ? p.integration !== "directory_only" : p.integration === st)) && (!pay || p.payoutMethods.indexOf(pay) !== -1);
    });
    var box = $("provider-list");
    box.textContent = "";
    list.slice(0, shown).forEach(function (p) { card(p, box); });
    $("dir-count").textContent = list.length + (list.length === 1 ? " provider" : " providers") + ", " +
      list.filter(function (p) { return p.integration !== "directory_only"; }).length + " with rate data";
    $("dir-more").hidden = list.length <= shown;
    $("dir-note").hidden = !(to || pay);
  }

  function fill(sel, codes) {
    codes.map(function (c) { return [c, U.country(c)]; }).sort(function (a, b) { return a[1].localeCompare(b[1]); })
      .forEach(function (x) { U.option(sel, x[0], x[1]); });
  }
  function uniq(key) {
    var s = {};
    all.forEach(function (p) { p[key].forEach(function (c) { s[c] = 1; }); });
    return Object.keys(s);
  }

  // The survey index is a bonus: the directory works without it.
  Promise.all([window.SRData.json("providers.json"), window.SRData.json("benchmarks.json").catch(function () { return { providers: {} }; })]).then(function (r) {
    var d = r[0];
    surveyed = r[1].providers;
    var order = { live_quotes: 0, published_rates: 0, directory_only: 1 };
    all = d.providers.sort(function (a, b) { return order[a.integration] - order[b.integration] || b.corridorCount - a.corridorCount || a.name.localeCompare(b.name); });
    fill($("dir-from"), uniq("sendCountries"));
    fill($("dest-pick"), uniq("receiveCountries"));
    uniq("payoutMethods").forEach(function (m) { U.option($("dir-payout"), m, PAYOUTS[m] || m); });
    if (!uniq("payoutMethods").length) $("dir-payout").parentNode.hidden = true;
    var asked = new URLSearchParams(location.search);
    if (/^[A-Z]{2}$/.test(asked.get("from") || "")) $("dir-from").value = asked.get("from");
    ["dir-search", "dir-from", "dest-pick", "type-pick", "dir-status", "dir-payout"].forEach(function (id) {
      $(id).addEventListener("input", function () { shown = PAGE; render(); });
    });
    $("dir-more").addEventListener("click", function () { shown += PAGE; render(); });
    render();
  }).catch(function () { $("dir-count").textContent = "The provider directory could not be loaded. Please reload the page."; });
})();
