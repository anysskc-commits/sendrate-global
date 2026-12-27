(function () {
  "use strict";
  if (window.top !== window.self) { document.body.textContent = "Open SendRate in its own tab."; return; }
  var list = document.getElementById("provider-list"), pick = document.getElementById("dest-pick");
  function el(tag, text, cls) { var n = document.createElement(tag); if (text) n.textContent = text; if (cls) n.className = cls; return n; }
  function render() {
    list.textContent = "";
    window.SENDRATE_CONFIG.providers.forEach(function (p) {
      var dests = p.destinations.filter(function (d) { return !pick.value || d === pick.value; });
      if (!dests.length) return;
      var card = el("article", "", "card");
      card.appendChild(el("h2", p.name));
      dests.forEach(function (d) {
        card.appendChild(el("h3", d === "NPR" ? "To Nepal (NPR)" : "To India (INR)"));
        card.appendChild(el("p", "Payout methods: " + ((p.payouts && p.payouts[d]) || ["Check official site"]).join(", ")));
        card.appendChild(el("p", "Delivery: " + ((p.speed && p.speed[d]) || "Check official site")));
      });
      card.appendChild(el("p", "Sending countries, fees, limits and eligibility: check the official site.", "fine"));
      var a = el("a", "Official website of " + p.name, "btn btn-outline");
      a.href = p.url; a.target = "_blank"; a.rel = "noopener noreferrer";
      card.appendChild(a);
      list.appendChild(card);
    });
  }
  pick.addEventListener("change", render);
  render();
})();
