(function () {
  "use strict";

  const toggle = document.getElementById("jobs-auto-refresh");
  if (!toggle) return;

  let timer = null;
  function syncTimer() {
    if (timer) {
      clearInterval(timer);
      timer = null;
    }
    if (toggle.checked) {
      timer = setInterval(function () {
        window.location.reload();
      }, 10000);
    }
  }

  try {
    toggle.checked = localStorage.getItem("admin_jobs_autorefresh") === "1";
  } catch (_) {}

  syncTimer();
  toggle.addEventListener("change", function () {
    try {
      localStorage.setItem("admin_jobs_autorefresh", toggle.checked ? "1" : "0");
    } catch (_) {}
    syncTimer();
  });
})();
