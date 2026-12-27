(function () {
  "use strict";
  if (window.top !== window.self) { document.body.textContent = "Open SendRate in its own tab."; return; }
  var $ = function (i) { return document.getElementById(i); }, seq = 0;
  var COLORS = ["#1677ff", "#d9480f", "#8b5cf6"];
  function iso(ms) { return new Date(ms).toISOString().slice(0, 10); }
  function num(n) { return n.toLocaleString("en-US", { maximumFractionDigits: 4 }); }
  function draw() {
    var id = ++seq, base = $("base").value, now = Date.now();
    var picks = Array.prototype.filter.call(document.querySelectorAll('input[name="q"]:checked'), function (c) { return c.value !== base; }).map(function (c) { return c.value; });
    $("an-chart").textContent = ""; $("an-rows").textContent = "";
    if (!picks.length) { $("an-status").textContent = "Pick at least one currency other than the base."; return; }
    $("an-status").textContent = "Loading…";
    fetch("https://api.frankfurter.dev/v2/rates?base=" + base + "&quotes=" + picks.join(",") + "&from=" + iso(now - Number($("days").value) * 86400000) + "&to=" + iso(now))
      .then(function (r) { if (!r.ok) throw new Error("HTTP"); return r.json(); })
      .then(function (data) {
        if (id !== seq) return;
        var series = picks.map(function (c) {
          var pts = data.filter(function (p) {
            return p && p.base === base && p.quote === c && typeof p.rate === "number" && p.rate > 0 && p.rate <= 1000000 &&
              /^\d{4}-\d{2}-\d{2}$/.test(p.date) && Date.parse(p.date) <= now + 86400000;
          }).sort(function (a, b) { return a.date < b.date ? -1 : 1; });
          return { code: c, pts: pts, idx: pts.map(function (p) { return p.rate / pts[0].rate * 100; }) };
        }).filter(function (s) { return s.pts.length > 1; });
        if (!series.length) throw new Error("empty");
        var all = [].concat.apply([], series.map(function (s) { return s.idx; }));
        var lo = Math.min.apply(null, all), hi = Math.max.apply(null, all);
        var t0 = Math.min.apply(null, series.map(function (s) { return Date.parse(s.pts[0].date); }));
        var t1 = Math.max.apply(null, series.map(function (s) { return Date.parse(s.pts[s.pts.length - 1].date); }));
        series.forEach(function (s, n) {
          var line = document.createElementNS("http://www.w3.org/2000/svg", "polyline");
          line.setAttribute("points", s.pts.map(function (p, i) {
            return ((Date.parse(p.date) - t0) / (t1 - t0 || 1) * 590 + 5).toFixed(1) + "," + (230 - (s.idx[i] - lo) / (hi - lo || 1) * 220).toFixed(1);
          }).join(" "));
          line.setAttribute("fill", "none"); line.setAttribute("stroke", COLORS[n]); line.setAttribute("stroke-width", "2");
          $("an-chart").appendChild(line);
          var rates = s.pts.map(function (p) { return p.rate; }), last = rates[rates.length - 1], change = (last / rates[0] - 1) * 100;
          var tr = document.createElement("tr");
          [s.code, num(last), (change > 0 ? "+" : "") + change.toFixed(2) + "%", num(Math.max.apply(null, rates)), num(Math.min.apply(null, rates)),
            num(rates.reduce(function (a, b) { return a + b; }, 0) / rates.length), s.pts[0].date + " – " + s.pts[s.pts.length - 1].date].forEach(function (v) {
            var td = document.createElement("td"); td.textContent = v; tr.appendChild(td);
          });
          tr.firstChild.style.borderLeft = "6px solid " + COLORS[n];
          $("an-rows").appendChild(tr);
        });
        $("an-status").textContent = series.length + " of " + picks.length + " currencies shown.";
      })
      .catch(function () { if (id === seq) $("an-status").textContent = "History is unavailable right now. Please try again later."; });
  }
  Array.prototype.forEach.call(document.querySelectorAll('input[name="q"]'), function (c) {
    c.addEventListener("change", function () {
      if (document.querySelectorAll('input[name="q"]:checked').length > 3) c.checked = false;
      draw();
    });
  });
  $("base").addEventListener("change", draw); $("days").addEventListener("change", draw);
  draw();
})();
