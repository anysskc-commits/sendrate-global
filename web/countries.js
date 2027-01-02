/* Filters the country table by name or currency code. The table itself is plain HTML. */
(function () {
  "use strict";
  var box = document.getElementById("country-search"), out = document.getElementById("country-count");
  var rows = Array.prototype.slice.call(document.querySelectorAll("#country-rows tr"));
  box.addEventListener("input", function () {
    var term = box.value.trim().toLowerCase(), n = 0;
    rows.forEach(function (r) {
      var hit = (r.cells[0].textContent + " " + r.cells[1].textContent).toLowerCase().indexOf(term) !== -1;
      r.hidden = !hit;
      if (hit) n++;
    });
    out.textContent = n ? n + (n === 1 ? " country" : " countries") : "No match.";
  });
})();
