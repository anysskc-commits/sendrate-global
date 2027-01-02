/* Browser-only alerts on the market reference rate, and the sign-up form for email alerts when a backend is connected. */
(function () {
  "use strict";
  var $ = function (i) { return document.getElementById(i); }, CFG = window.SENDRATE_CONFIG || {};
  var INTERVAL = CFG.autoRefreshMs || 1800000, CODE = /^[A-Z]{3}$/;
  function parseAmt(v) {
    var clean = String(v || "").replace(/[\u0966-\u096F]/g, function (d) { return String(d.charCodeAt(0) - 0x0966); }).replace(/[,\s]/g, "");
    return /^\d*\.?\d+$/.test(clean) ? parseFloat(clean) : NaN;
  }
  function list() { return SR.store("sr-alerts") || []; }
  function reached(x, rate) { return x.dir === "below" ? rate <= x.target : rate >= x.target; }
  function canNotify() { return "Notification" in window && Notification.permission === "granted" && SR.store("sr-notify") === true; }

  function notify(x, rate) {
    if (!canNotify()) return;
    try { new Notification("SendRate: " + x.a + " to " + x.b, { body: "Target " + x.target + " reached. Latest market reference rate " + rate + ".", tag: "sr-" + x.a + x.b }); } catch (e) { /* not supported on this device */ }
  }
  function draw() {
    var box = $("alerts"), all = list();
    box.textContent = all.length ? "" : "No alerts saved.";
    all.forEach(function (x, i) {
      var p = document.createElement("p"), t = document.createElement("span"), del = document.createElement("button");
      var goal = x.a + " to " + x.b + ": target " + x.target + " or " + (x.dir === "below" ? "lower" : "higher");
      p.className = "alert-item";
      t.textContent = goal + ". Checking… ";
      del.textContent = "Remove"; del.type = "button"; del.className = "alert-remove";
      del.setAttribute("aria-label", "Remove " + x.a + " to " + x.b + " alert");
      del.onclick = function () { var l = list(); l.splice(i, 1); SR.store("sr-alerts", l); draw(); };
      p.append(t, del); box.appendChild(p);
      SR.get(CFG.ratesApi + "?base=" + x.a + "&quotes=" + x.b, INTERVAL - 60000).then(function (e) {
        var r = e.data && e.data[0];
        if (!r || !(r.rate > 0)) { t.textContent = goal + ". Rate unavailable. "; return; }
        var hit = reached(x, r.rate);
        t.textContent = goal + ". Latest " + r.rate + " (" + r.date + "). " + (hit ? "Target reached. " : "Not reached. ");
        p.classList.toggle("is-reached", hit);
        var l = list(), me = l.filter(function (y) { return y.a === x.a && y.b === x.b && y.target === x.target && y.dir === x.dir; })[0];
        if (me && !!me.told !== hit) { me.told = hit; SR.store("sr-alerts", l); if (hit) notify(x, r.rate); }
      }).catch(function () { t.textContent = goal + ". Rate unavailable. "; });
    });
  }
  function notifyState() {
    if (!("Notification" in window)) { $("notify-note").textContent = "This browser does not support notifications."; return; }
    $("notify").hidden = canNotify() || Notification.permission === "denied";
    $("notify-note").textContent = canNotify() ? "Notifications are on. They only work while this page is open."
      : Notification.permission === "denied" ? "Notifications are blocked for this site in your browser settings." : "";
  }
  $("notify").onclick = function () {
    Notification.requestPermission().then(function (p) { SR.store("sr-notify", p === "granted"); notifyState(); });
  };
  $("add").onclick = function () {
    var a = $("a").value.trim().toUpperCase(), b = $("b").value.trim().toUpperCase(), v = parseAmt($("target").value), l = list();
    if (!CODE.test(a) || !CODE.test(b) || a === b || !(v > 0)) { $("msg").textContent = "Enter two different 3-letter codes and a target above zero."; return; }
    if (l.length >= 3) { $("msg").textContent = "The free limit is 3 alerts. Remove one first."; return; }
    l.push({ a: a, b: b, target: v, dir: $("dir").value }); SR.store("sr-alerts", l); $("msg").textContent = ""; draw();
  };
  setInterval(draw, INTERVAL);
  notifyState();
  draw();

  /* Email alerts need the optional backend. The form only appears when that server says it can send mail. */
  var api = /^https:\/\/[^\s@]+$/.test(CFG.quoteApi || "") ? CFG.quoteApi.replace(/\/$/, "") : "";
  if (!api) return;
  fetch(api + "/api/v1/alerts/status", { cache: "no-store" }).then(function (r) { return r.json(); }).then(function (s) {
    if (!s.emailAlerts) return;
    $("email-off").hidden = true; $("email-form").hidden = false; $("email-terms").hidden = false;
  }).catch(function () { /* stays marked as unavailable */ });
  window.SRData.json("coverage.json").then(function (c) {
    var seen = {};
    c.corridors.forEach(function (r) { if (r.published.length) seen[r.from] = 1; });
    Object.keys(seen).sort().forEach(function (cc) { window.SRUi.option($("em-country"), cc, window.SRUi.country(cc)); });
  }).catch(function () { $("em-kind").options[1].disabled = true; });
  $("em-kind").onchange = function () { $("em-country-row").hidden = this.value !== "provider"; };
  $("email-form").onsubmit = function (ev) {
    ev.preventDefault();
    var out = $("email-msg"), body = {
      email: $("em-address").value.trim(), kind: $("em-kind").value, sendCountry: $("em-country").value, direction: $("em-dir").value,
      base: $("em-base").value.trim().toUpperCase(), quote: $("em-quote").value.trim().toUpperCase(), target: parseAmt($("em-target").value)
    };
    if (!CODE.test(body.base) || !CODE.test(body.quote) || body.base === body.quote || !(body.target > 0)) { out.textContent = "Enter two different 3-letter codes and a target above zero."; return; }
    out.textContent = "Sending…";
    fetch(api + "/api/v1/alerts", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .then(function (r) { return r.json(); })
      .then(function (d) { out.textContent = d.message || d.error || "Something went wrong. Please try again."; })
      .catch(function () { out.textContent = "The alert service could not be reached. Please try again later."; });
  };
})();
