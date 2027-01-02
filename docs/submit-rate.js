/* "Tell us a rate you were shown". Needs the optional backend: without it the form stays hidden. */
(function () {
  "use strict";
  var base = ((window.SENDRATE_CONFIG || {}).quoteApi || "").replace(/\/$/, ""), box = document.getElementById("suggest-rate");
  if (!box || !/^https:\/\//.test(base)) return;
  box.hidden = false;
  var form = box.querySelector("form"), msg = document.getElementById("suggest-msg");
  form.addEventListener("submit", function (ev) {
    ev.preventDefault();
    var d = {};
    Array.prototype.forEach.call(form.elements, function (i) { if (i.name && i.value.trim()) d[i.name] = i.value.trim(); });
    msg.textContent = "Sending…";
    fetch(base + "/api/v1/submissions", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(d) })
      .then(function (r) { return r.json().then(function (j) { msg.textContent = j.message || j.error || "That did not work."; if (r.ok) form.reset(); }); })
      .catch(function () { msg.textContent = "The rate could not be sent. Please try again later."; });
  });
})();
