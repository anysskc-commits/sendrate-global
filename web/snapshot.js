/* Homepage market snapshot: real reference rates against USD, or an honest unavailable state. */
(function () {
  "use strict";
  var box = document.getElementById("snapshot");
  if (!box || window.top !== window.self) return;
  var codes = ["EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "CNY", "INR", "SGD", "MXN"];
  var now = Date.now(), iso = function (ms) { return new Date(ms).toISOString().slice(0, 10); };
  var status = document.getElementById("snapshot-status");
  function el(tag, text, parent, cls) { var n = document.createElement(tag); if (text) n.textContent = text; if (cls) n.className = cls; parent.appendChild(n); return n; }
  fetch("https://api.frankfurter.dev/v2/rates?base=USD&quotes=" + codes.join(",") + "&from=" + iso(now - 14 * 86400000) + "&to=" + iso(now))
    .then(function (r) { if (!r.ok) throw new Error("HTTP"); return r.json(); })
    .then(function (data) {
      var moves = [];
      codes.forEach(function (c) {
        var pts = data.filter(function (p) {
          return p && p.base === "USD" && p.quote === c && typeof p.rate === "number" && p.rate > 0 && p.rate <= 1000000 &&
            /^\d{4}-\d{2}-\d{2}$/.test(p.date) && Date.parse(p.date) <= now + 86400000;
        }).sort(function (a, b) { return a.date < b.date ? -1 : 1; });
        var last = pts[pts.length - 1], prev = pts[pts.length - 2];
        /* A currency gains when one USD buys fewer units of it. */
        if (last && prev && now - Date.parse(last.date) <= 10 * 86400000) moves.push({ c: c, rate: last.rate, date: last.date, pct: (prev.rate / last.rate - 1) * 100 });
      });
      if (!moves.length) throw new Error("empty");
      moves.sort(function (a, b) { return b.pct - a.pct; });
      [["Top gainers against USD", moves.filter(function (m) { return m.pct > 0; }).slice(0, 3)],
       ["Top decliners against USD", moves.filter(function (m) { return m.pct < 0; }).reverse().slice(0, 3)]].forEach(function (g) {
        var col = el("div", "", box);
        el("h3", g[0], col);
        var ul = el("ul", "", col);
        if (!g[1].length) el("li", "None in the latest observation", ul);
        g[1].forEach(function (m) {
          var li = el("li", "", ul);
          el("span", m.c + " · 1 USD = " + m.rate.toLocaleString("en-US", { maximumFractionDigits: 4 }), li);
          el("strong", (m.pct > 0 ? "▲ +" : "▼ ") + m.pct.toFixed(2) + "%", li, m.pct > 0 ? "gain" : "loss");
        });
      });
      status.textContent = "Change between the two latest observations. Latest date: " + moves.map(function (m) { return m.date; }).sort().pop() + ". Source: Frankfurter.";
    })
    .catch(function () { status.textContent = "Market data is unavailable right now. Please reload later."; });
})();
