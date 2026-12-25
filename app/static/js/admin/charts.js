/* Shared Chart.js 4 wrapper for Codetrade Admin UI */
(function () {
  "use strict";

  const centerLabelPlugin = {
    id: "centerLabel",
    afterDraw: function (chart) {
      const cfg = chart.config.options && chart.config.options.plugins && chart.config.options.plugins.centerLabel;
      if (!cfg || !cfg.text) return;
      const meta = chart.getDatasetMeta(0);
      if (!meta || !meta.data || !meta.data.length) return;
      const ctx = chart.ctx;
      const x = meta.data[0].x;
      const y = meta.data[0].y;
      ctx.save();
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillStyle = "#0F172A";
      ctx.font = "700 22px Inter, sans-serif";
      ctx.fillText(String(cfg.text), x, y - 6);
      if (cfg.subtext) {
        ctx.fillStyle = "#475569";
        ctx.font = "500 12px Inter, sans-serif";
        ctx.fillText(String(cfg.subtext), x, y + 14);
      }
      ctx.restore();
    },
  };

  function initAllCharts() {
    if (typeof window.Chart === "undefined") return;
    const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.Chart.register(centerLabelPlugin);

    document.querySelectorAll("canvas[data-chart-id]").forEach(function (canvas) {
      const scriptId = canvas.getAttribute("data-chart-id");
      const dataEl = document.getElementById(scriptId);
      if (!dataEl) return;
      let spec = null;
      try {
        spec = JSON.parse(dataEl.textContent || "{}");
      } catch (_err) {
        return;
      }
      if (!spec || !spec.type) return;
      if (canvas._chartInstance) {
        canvas._chartInstance.destroy();
      }
      const options = Object.assign(
        {
          responsive: true,
          maintainAspectRatio: false,
          animation: reduced ? false : { duration: 260 },
          plugins: {
            legend: { display: Boolean(spec.showLegend) },
            tooltip: {
              backgroundColor: "#0F172A",
              titleColor: "#FFFFFF",
              bodyColor: "#F8FAFF",
              padding: 10,
              cornerRadius: 10,
            },
          },
        },
        spec.options || {}
      );
      canvas._chartInstance = new window.Chart(canvas.getContext("2d"), {
        type: spec.type,
        data: spec.data,
        options: options,
      });
    });
  }

  window.AdminCharts = { initAllCharts: initAllCharts };
  document.addEventListener("DOMContentLoaded", initAllCharts);
})();
