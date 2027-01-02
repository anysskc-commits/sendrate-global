/* Small line chart for provider rates: one axis, legend, crosshair, keyboard support. Gaps stay gaps. */
window.SRLineChart = function (box, opts) {
  "use strict";
  var NS = "http://www.w3.org/2000/svg", U = window.SRUi;
  var W = Math.max(300, Math.min(960, box.clientWidth || 640)), H = 260, L = 58, R = 12, T = 12, B = 30;
  var dates = opts.dates, series = opts.series;
  box.textContent = "";
  function s(tag, attrs, parent) {
    var n = document.createElementNS(NS, tag);
    Object.keys(attrs).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    if (parent) parent.appendChild(n);
    return n;
  }
  var legend = U.el("ul", "", box, "lc-legend");
  series.forEach(function (x) {
    var li = U.el("li", "", legend);
    U.el("span", "", li, "lc-key " + x.cls).setAttribute("aria-hidden", "true");
    U.el("span", x.name, li);
  });
  var vals = [];
  series.forEach(function (x) { x.values.forEach(function (v) { if (v !== null) vals.push(v); }); });
  var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals);
  var pad = (hi - lo) * 0.12 || hi * 0.002;
  lo -= pad; hi += pad;
  function X(i) { return dates.length < 2 ? (L + W - R) / 2 : L + i / (dates.length - 1) * (W - L - R); }
  function Y(v) { return H - B - (v - lo) / (hi - lo) * (H - T - B); }
  function day(d) { return new Date(d + "T00:00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }); }

  var svg = s("svg", { viewBox: "0 0 " + W + " " + H, role: "img", tabindex: "0", "aria-label": opts.label, "class": "lc-svg" }, box);
  var raw = (hi - lo) / 4, mag = Math.pow(10, Math.floor(Math.log10(raw)));
  var gap = [1, 2, 5, 10].map(function (k) { return k * mag; }).filter(function (k) { return k >= raw; })[0];
  for (var v = Math.ceil(lo / gap) * gap; v <= hi; v += gap) {
    s("line", { x1: L, x2: W - R, y1: Y(v), y2: Y(v), "class": "lc-grid" }, svg);
    s("text", { x: L - 8, y: Y(v) + 4, "text-anchor": "end", "class": "lc-tick" }, svg).textContent = U.rate(v);
  }
  var step = Math.max(1, Math.ceil(dates.length / (W < 480 ? 4 : 8)));
  dates.forEach(function (d, i) {
    if (i % step) return;
    s("text", { x: X(i), y: H - 8, "text-anchor": dates.length < 2 ? "middle" : i === 0 ? "start" : i === dates.length - 1 ? "end" : "middle", "class": "lc-tick" }, svg).textContent = day(d);
  });
  series.forEach(function (x) {
    var run = [];
    function flush() {
      if (run.length > 1) s("polyline", { points: run.map(function (p) { return p.join(","); }).join(" "), "class": "lc-line " + x.cls }, svg);
      if (run.length === 1 || dates.length <= 10) run.forEach(function (p) { s("circle", { cx: p[0], cy: p[1], r: 4, "class": "lc-dot " + x.cls }, svg); });
      run = [];
    }
    x.values.forEach(function (val, i) { if (val === null) flush(); else run.push([X(i), Y(val)]); });
    flush();
  });
  var cross = s("line", { x1: 0, x2: 0, y1: T, y2: H - B, "class": "lc-cross", visibility: "hidden" }, svg);
  var tip = U.el("p", "", box, "lc-tip");
  tip.setAttribute("aria-live", "polite");
  var at = dates.length - 1;
  function show(i) {
    at = Math.max(0, Math.min(dates.length - 1, i));
    cross.setAttribute("x1", X(at)); cross.setAttribute("x2", X(at)); cross.setAttribute("visibility", "visible");
    tip.textContent = "";
    U.el("strong", day(dates[at]) + ": ", tip);
    tip.appendChild(document.createTextNode(series.map(function (x) {
      return x.name + " " + (x.values[at] === null ? "no rate" : U.rate(x.values[at]));
    }).join(", ")));
  }
  svg.addEventListener("pointermove", function (ev) {
    var r = svg.getBoundingClientRect();
    show(Math.round(((ev.clientX - r.left) / r.width * W - L) / (W - L - R) * (dates.length - 1)));
  });
  svg.addEventListener("keydown", function (ev) {
    if (ev.key === "ArrowLeft") { show(at - 1); ev.preventDefault(); }
    if (ev.key === "ArrowRight") { show(at + 1); ev.preventDefault(); }
  });
  show(at);
  cross.setAttribute("visibility", "hidden");
};
