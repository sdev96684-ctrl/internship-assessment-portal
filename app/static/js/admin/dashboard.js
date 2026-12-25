/* Dynamic period & track dropdown updates for /admin dashboard */
(function () {
  "use strict";

  document.addEventListener("DOMContentLoaded", function () {
    const periodSel = document.getElementById("dash-period-select");
    const trackSel = document.getElementById("dash-track-select");
    const errBox = document.getElementById("dash-trend-error");
    const retryBtn = document.getElementById("dash-retry-btn");
    if (!periodSel || !trackSel) return;

    async function refreshDashboard() {
      const period = periodSel.value;
      const track = trackSel.value;
      const params = new URLSearchParams();
      if (period) params.set("period", period);
      if (track) params.set("track", track);

      try {
        if (errBox) errBox.classList.add("hidden");
        const res = await fetch("/admin/api/dashboard?" + params.toString(), { credentials: "same-origin" });
        if (!res.ok) throw new Error("HTTP " + res.status);
        const data = await res.json();
        window.history.replaceState({}, "", "/admin?" + params.toString());

        const canvas = document.getElementById("dash-trend-canvas");
        if (canvas && canvas._chartInstance && data.trend_points) {
          const chart = canvas._chartInstance;
          chart.data.labels = data.trend_points.map(function (pt) { return pt.date_label; });
          chart.data.datasets[0].data = data.trend_points.map(function (pt) { return pt.avg_score; });
          chart.data.datasets[0].pointBackgroundColor = data.trend_points.map(function (pt) {
            return pt.low_sample ? "#FFFFFF" : "#2F6BFF";
          });
          chart.update();
        }
      } catch (_err) {
        if (errBox) errBox.classList.remove("hidden");
      }
    }

    periodSel.addEventListener("change", refreshDashboard);
    trackSel.addEventListener("change", refreshDashboard);
    if (retryBtn) retryBtn.addEventListener("click", refreshDashboard);
  });
})();
