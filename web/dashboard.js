(function () {
  "use strict";
  if (window.top !== window.self) { document.body.textContent = "Open SendRate in its own tab."; return; }
  var API = "https://api.frankfurter.dev/v2/rates", KEY = "sendrate:watch";
  var rows = [], saved = [];
  try { saved = JSON.parse(localStorage.getItem(KEY)) || []; } catch (e) { saved = []; }
  if (!Array.isArray(saved)) saved = [];
  function $(id) { return document.getElementById(id); }
  function el(tag, text) { var n = document.createElement(tag); n.textContent = text; return n; }
  function shortDate(d) {
    var m = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    return window.innerWidth <= 719 && /^\d{4}-\d{2}-\d{2}$/.test(d) ? Number(d.slice(8)) + " " + m[Number(d.slice(5, 7)) - 1] : d;
  }
  function num(n) { return n.toLocaleString("en-US", { maximumFractionDigits: 4 }); }
  function iso(ms) { return new Date(ms).toISOString().slice(0, 10); }

  function load(base, dest) {
    var now = Date.now();
    var ctrl = new AbortController(), timer = setTimeout(function () { ctrl.abort(); }, 12000);
    return fetch(API + "?base=" + base + "&quotes=" + dest + "&from=" + iso(now - 30 * 86400000) + "&to=" + iso(now), { signal: ctrl.signal })
      .then(function (r) { if (!r.ok) throw new Error("HTTP"); return r.json(); })
      .then(function (data) {
        var pts = data.filter(function (p) {
          return p && p.base === base && p.quote === dest && typeof p.rate === "number" && p.rate > 0 && p.rate <= 1000000 &&
            /^\d{4}-\d{2}-\d{2}$/.test(p.date) && Date.parse(p.date) <= now + 86400000;
        }).sort(function (a, b) { return a.date < b.date ? -1 : 1; });
        var last = pts[pts.length - 1];
        if (!last || now - Date.parse(last.date) > 15 * 86400000) throw new Error("stale");
        var rates = pts.map(function (p) { return p.rate; });
        return { id: base + "/" + dest, base: base, dest: dest, rate: last.rate, date: last.date,
          prev: pts.length > 1 ? pts[pts.length - 2].rate : null,
          low: Math.min.apply(null, rates), high: Math.max.apply(null, rates) };
      })
      .catch(function () { return { id: base + "/" + dest, base: base, dest: dest, rate: null }; })
      .finally(function () { clearTimeout(timer); });
  }

  function render() {
    var body = $("dash-rows");
    body.textContent = "";
    rows.slice().sort(function (a, b) { return (saved.indexOf(b.id) > -1) - (saved.indexOf(a.id) > -1); }).forEach(function (r) {
      var tr = el("tr", ""), on = saved.indexOf(r.id) > -1, btn = el("button", on ? "★" : "☆");
      btn.type = "button";
      btn.setAttribute("aria-label", "Save " + r.id);
      btn.setAttribute("aria-pressed", String(on));
      btn.addEventListener("click", function () {
        saved = on ? saved.filter(function (x) { return x !== r.id; }) : saved.concat(r.id);
        try { localStorage.setItem(KEY, JSON.stringify(saved)); } catch (e) { /* storage unavailable */ }
        render();
      });
      var first = el("td", "");
      first.appendChild(btn);
      tr.appendChild(first);
      var change = r.prev ? (r.rate / r.prev - 1) * 100 : null;
      [r.id, r.rate ? num(r.rate) : "Unavailable",
        change === null ? "—" : (change > 0 ? "▲ +" : change < 0 ? "▼ " : "") + change.toFixed(2) + "%",
        r.rate ? num(r.low) + " – " + num(r.high) : "—", r.date ? shortDate(r.date) : "—"].forEach(function (t, i) {
        var td = el("td", t);
        if (i === 3 && r.rate) { td.textContent = ""; var sp = el("span", t); sp.className = "rng"; td.appendChild(sp); }
        if (i === 4 && r.date) td.setAttribute("data-date", r.date);
        tr.appendChild(td);
      });
      body.appendChild(tr);
    });
  }

  function calc() {
    var r = rows.filter(function (x) { return x.id === $("pair").value; })[0];
    var amt = Number($("conv-amount").value), old = Number($("old-rate").value);
    $("conv-out").textContent = r && amt > 0 ? num(amt) + " " + r.base + " = " + num(amt * r.rate) + " " + r.dest + " at the " + r.date + " reference rate, before fees." : "";
    var diff = r && amt > 0 && old > 0 ? amt * (r.rate - old) : null;
    $("gain-out").textContent = diff === null ? "" : "Compared with your rate, that is " + num(Math.abs(diff)) + " " + r.dest + (diff >= 0 ? " more." : " less.");
  }

  var wide = window.innerWidth > 719;
  window.addEventListener("resize", function () {
    if ((window.innerWidth > 719) === wide || !rows.length) return;
    wide = window.innerWidth > 719;
    render();
  });
  var jobs = [];
  ["USD", "GBP", "EUR", "AUD", "CAD", "AED"].forEach(function (b) { ["NPR", "INR"].forEach(function (d) { jobs.push(load(b, d)); }); });
  Promise.all(jobs).then(function (result) {
    rows = result;
    var ok = rows.filter(function (r) { return r.rate; });
    $("dash-status").textContent = ok.length ? ok.length + " of " + rows.length + " pairs loaded at " + new Date().toLocaleTimeString() + "." : "Rates are unavailable right now. Please reload later.";
    ok.forEach(function (r) { var o = el("option", r.id); o.value = r.id; $("pair").appendChild(o); });
    render();
    ["pair", "conv-amount", "old-rate"].forEach(function (id) { $(id).addEventListener("input", calc); });
    calc();
  });
})();
