/* Side-by-side comparison of up to four providers, across live quotes and published rates. */
window.SRTray = (function () {
  "use strict";
  var MAX = 4, items = {}, picked = [], route = "";

  function el(tag, text, parent, cls) {
    var n = document.createElement(tag);
    if (text) n.textContent = text;
    if (cls) n.className = cls;
    if (parent) parent.appendChild(n);
    return n;
  }
  function box() { return document.getElementById("compare-tray"); }

  function syncButtons() {
    Array.prototype.forEach.call(document.querySelectorAll("[data-tray-key]"), function (b) {
      var on = picked.indexOf(b.getAttribute("data-tray-key")) !== -1;
      b.setAttribute("aria-pressed", on ? "true" : "false");
      b.textContent = on ? "Added ✓" : "Add to compare";
      b.disabled = !on && picked.length >= MAX;
    });
  }

  function draw() {
    syncButtons();
    var b = box();
    if (!b) return;
    var rows = picked.map(function (k) { return items[k]; }).filter(Boolean);
    b.textContent = "";
    b.hidden = !rows.length;
    if (!rows.length) return;
    var head = el("div", "", b, "section-head");
    el("h2", "Side by side", head);
    var clear = el("button", "Clear", head, "btn-secondary btn-xs");
    clear.type = "button";
    clear.addEventListener("click", function () { picked = []; draw(); });
    if (rows.length === 1) el("p", "Add at least one more provider to compare.", b, "fine");
    var wrap = el("div", "", b, "dash-scroll");
    wrap.tabIndex = 0;
    wrap.setAttribute("role", "region");
    wrap.setAttribute("aria-label", "Side-by-side comparison table");
    var table = el("table", "", wrap, "tray-table");
    var hr = el("tr", "", el("thead", "", table));
    el("th", "", hr).scope = "col";
    rows.forEach(function (r) {
      var th = el("th", "", hr);
      th.scope = "col";
      el("span", r.name, th);
      var x = el("button", "Remove", th, "tray-remove");
      x.type = "button";
      x.setAttribute("aria-label", "Remove " + r.name);
      x.addEventListener("click", function () { toggle(r.key); });
    });
    var best = null, priced = rows.filter(function (r) { return r.payout !== null; }).length;
    rows.forEach(function (r) { if (r.payout !== null && (best === null || r.payout > best)) best = r.payout; });
    var body = el("tbody", "", table);
    [["Recipient gets", "payoutText"], ["Fee", "feeText"], ["Exchange rate", "rateText"], ["Against market rate", "marginText"],
      ["Payout method", "methodText"], ["Delivery", "deliveryText"], ["Type of rate", "typeText"], ["Updated", "timeText"]].forEach(function (f) {
      var tr = el("tr", "", body);
      el("th", f[0], tr).scope = "row";
      rows.forEach(function (r) {
        var top = f[1] === "payoutText" && priced > 1 && r.payout !== null && r.payout === best;
        el("td", r[f[1]] || "Not disclosed", tr, top ? "tray-best" : "");
      });
    });
    if (rows.some(function (r) { return r.payout === null; })) {
      el("p", "Providers that do not publish a fee show the amount before fees. They cannot be ranked against the others.", b, "fine");
    }
  }

  function toggle(key) {
    var i = picked.indexOf(key);
    if (i !== -1) picked.splice(i, 1);
    else if (picked.length < MAX) picked.push(key);
    draw();
  }

  /* Adds a Compare button for one provider row and keeps its latest figures. */
  function button(parent, item) {
    items[item.key] = item;
    var b = el("button", "Add to compare", parent, "btn-tray");
    b.type = "button";
    b.setAttribute("data-tray-key", item.key);
    b.setAttribute("aria-label", "Add to compare: " + item.name);
    b.addEventListener("click", function (ev) { ev.stopPropagation(); toggle(item.key); });
    if (picked.indexOf(item.key) !== -1) draw(); else syncButtons();
    return b;
  }

  /* A new route clears the selection; a new amount keeps it and waits for new figures. */
  function begin(routeKey) {
    items = {};
    if (routeKey !== route) { route = routeKey; picked = []; }
    draw();
  }
  return { begin: begin, button: button };
})();
