(function () {
  "use strict";

  const toggleBtn = document.getElementById("toggle-all-skills-btn");
  const skillsList = document.getElementById("resume-skills-list");
  if (toggleBtn && skillsList) {
    toggleBtn.addEventListener("click", function () {
      const expanded = toggleBtn.getAttribute("aria-expanded") === "true";
      const extras = skillsList.querySelectorAll(".is-extra-skill");
      extras.forEach((el) => {
        el.hidden = expanded;
      });
      toggleBtn.setAttribute("aria-expanded", expanded ? "false" : "true");
      toggleBtn.textContent = expanded
        ? "Show all (" + skillsList.querySelectorAll(".tag-chip").length + ")"
        : "Show fewer";
    });
  }

  // If URL hash points to #generation-diagnostics, ensure the <details> block is open
  if (window.location.hash === "#generation-diagnostics") {
    const diag = document.getElementById("generation-diagnostics");
    if (diag && diag.tagName === "DETAILS") {
      diag.open = true;
    }
  }
})();
