(function () {
  "use strict";

  const input = document.getElementById("settings-search-input");
  if (!input) return;

  input.addEventListener("input", function () {
    const q = input.value.trim().toLowerCase();
    document.querySelectorAll(".setting-row, .setting-item, tr[data-setting-key]").forEach(function (el) {
      const txt = (el.textContent || "").toLowerCase();
      el.style.display = !q || txt.includes(q) ? "" : "none";
    });
  });
})();
