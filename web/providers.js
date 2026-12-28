/* Structured provider directory with honest live-quote vs directory-only disclosures. */
(function () {
  "use strict";
  var CFG = window.SENDRATE_CONFIG;
  var box = document.getElementById("provider-list");
  var pick = document.getElementById("dest-pick");
  var LIVE_FEED_ALIASES = ["wise", "remitly", "world-remit", "western-union"];

  function el(t, text, parent, cls) {
    var e = document.createElement(t);
    if (text) e.textContent = text;
    if (cls) e.className = cls;
    if (parent) parent.appendChild(e);
    return e;
  }

  function render() {
    box.textContent = "";
    var dest = pick.value;
    var excluded = (CFG.excludedAliases || []).map(function (x) { return x.toLowerCase(); });
    (CFG.providers || []).forEach(function (p) {
      var alias = String(p.alias || "").toLowerCase();
      if (excluded.indexOf(alias) !== -1) return;
      if (dest && p.destinations.indexOf(dest) === -1) return;

      var card = el("article", "", box, "card");
      var head = el("div", "", card, "quote-head");
      el("h2", p.name, head);
      var hasFeed = LIVE_FEED_ALIASES.indexOf(alias) !== -1;
      el("span", hasFeed ? "Live quotes on supported corridors" : "Directory only · Check official site", head, hasFeed ? "qbadge qbadge-live" : "qbadge qbadge-dir");

      el("p", "Covered destinations: " + p.destinations.join(", "), card);
      p.destinations.forEach(function (d) {
        if (dest && d !== dest) return;
        if (p.payouts && p.payouts[d]) {
          el("p", d + " payout methods: " + p.payouts[d].join(", ") + ".", card);
        }
        if (p.speed && p.speed[d]) {
          el("p", d + " delivery note: " + p.speed[d], card, "fine");
        }
      });

      var links = el("p", "", card);
      var a = el("a", "Visit " + p.name + " official site ↗", links, "quote-cta");
      a.href = p.url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";

      if (p.detailsUrl) {
        var sp = el("p", "", card);
        var dLink = el("a", "Official Nepal corridor guide ↗", sp);
        dLink.href = p.detailsUrl;
        dLink.target = "_blank";
        dLink.rel = "noopener noreferrer";
      }
    });
  }

  pick.addEventListener("change", render);
  render();
})();
