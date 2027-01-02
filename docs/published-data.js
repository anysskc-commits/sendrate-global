/* Shared access to the published-rate files. Only administrator-approved sources are ever returned. */
window.SRData = (function () {
  "use strict";
  var HIDE_HOURS = 48, cache = {}, pub = null;

  function json(name) {
    if (!cache[name]) {
      cache[name] = fetch("data/" + name, { cache: "no-cache" }).then(function (r) {
        if (!r.ok) throw new Error(name + " " + r.status);
        return r.json();
      });
      cache[name].catch(function () { delete cache[name]; });
    }
    return cache[name];
  }
  function hours(v, now) { return (now - Date.parse(v)) / 3600000; }
  function current(e, now) {
    if (!e.rankable || !(e.rate > 0) || !(hours(e.fetchedAt, now) <= HIDE_HOURS)) return false;
    if (!e.publishedAt) return true;
    var extra = /^\d{4}-\d{2}-\d{2}$/.test(e.publishedAt) ? 24 : 0;
    return !(hours(e.publishedAt, now) > HIDE_HOURS + extra);
  }
  /* Rates from approved sources that are at most 48 hours old. Rejects if the approval list cannot be read. */
  function rates() {
    if (!pub) {
      pub = Promise.all([json("published-rates.json"), json("approved-sources.json")]).then(function (r) {
        var now = Date.now(), ok = r[1].approved || {};
        return { generatedAt: r[0].generatedAt, rows: r[0].providers.filter(function (e) {
          return ok[e.sourceId] && ok[e.sourceId].status === "approved" && current(e, now);
        }) };
      });
      pub.catch(function () { pub = null; });
    }
    return pub;
  }
  /* Published fee for an amount, or null when the provider does not publish one for it. */
  function feeFor(fee, amount) {
    if (!fee || !(hours(fee.fetchedAt, Date.now()) <= HIDE_HOURS)) return null;
    var hit, v;
    if (fee.kind === "bands") {
      hit = (fee.bands || []).filter(function (b) { return amount >= b.min && (b.max === null || amount <= b.max); })[0];
      if (!hit) return null;
      v = hit.fixed + amount * (hit.percent || 0) / 100;
      return Math.round(v * (1 + (fee.vatPercent || 0) / 100) * 100) / 100;
    }
    if (fee.kind === "samples") {
      hit = (fee.samples || []).filter(function (s) { return s.amount === amount; })[0];
      return hit ? hit.fee : null;
    }
    return null;
  }
  return { json: json, rates: rates, feeFor: feeFor };
})();

window.SRUi = (function () {
  "use strict";
  var regions = new Intl.DisplayNames(["en"], { type: "region" });
  function el(tag, text, parent, cls) {
    var n = document.createElement(tag);
    if (text !== undefined && text !== null && text !== "") n.textContent = text;
    if (cls) n.className = cls;
    if (parent) parent.appendChild(n);
    return n;
  }
  function country(cc) {
    if (cc === "EU") return "Europe";
    try { return cc ? regions.of(cc) : ""; } catch (e) { return cc; }
  }
  function when(v) {
    var t = Date.parse(v);
    if (!isFinite(t)) return "Not recorded";
    var m = Math.round((Date.now() - t) / 60000);
    if (m >= 0 && m < 60) return m < 2 ? "Just now" : m + " min ago";
    if (m >= 0 && m < 1440) return Math.round(m / 60) + " h ago";
    return new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
  }
  function rate(n) { return n.toLocaleString("en-US", { maximumFractionDigits: n >= 100 ? 2 : n >= 1 ? 4 : 6 }); }
  function amount(n, cur) { return n.toLocaleString("en-US", { maximumFractionDigits: 2, minimumFractionDigits: n % 1 ? 2 : 0 }) + " " + cur; }
  function link(parent, href, text, cls) {
    if (!/^https:\/\//.test(href || "")) return null;
    var a = el("a", text, parent, cls);
    a.href = href; a.target = "_blank"; a.rel = "noopener noreferrer";
    return a;
  }
  function option(sel, value, text) { var o = el("option", text, sel); o.value = value; return o; }
  return { el: el, country: country, when: when, rate: rate, amount: amount, link: link, option: option };
})();
