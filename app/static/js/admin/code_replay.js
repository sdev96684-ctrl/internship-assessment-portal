/**
 * Admin Code Tab: Color-coded unified diff highlighting + Play/Pause/Step revision replay.
 * CSP-safe (no inline event handlers, reads JSON from <script type="application/json">).
 */
(function () {
  "use strict";

  function highlightDiffPre(pre) {
    const raw = pre.textContent || "";
    const lines = raw.split(/\r?\n/);
    pre.textContent = "";
    const frag = document.createDocumentFragment();
    lines.forEach(function (line, idx) {
      const span = document.createElement("span");
      span.style.display = "block";
      span.style.padding = "0 6px";
      if (line.startsWith("+") && !line.startsWith("+++")) {
        span.style.backgroundColor = "rgba(34, 197, 94, 0.18)";
        span.style.color = "#86efac";
      } else if (line.startsWith("-") && !line.startsWith("---")) {
        span.style.backgroundColor = "rgba(239, 68, 68, 0.18)";
        span.style.color = "#fca5a5";
      } else if (line.startsWith("@@")) {
        span.style.backgroundColor = "rgba(59, 130, 246, 0.18)";
        span.style.color = "#93c5fd";
      }
      span.textContent = line;
      frag.appendChild(span);
      if (idx < lines.length - 1) frag.appendChild(document.createTextNode("\n"));
    });
    pre.appendChild(frag);
  }

  function initReplayWidget(root) {
    const dataId = root.getAttribute("data-replay-id");
    const dataEl = dataId ? document.getElementById(dataId) : null;
    if (!dataEl) return;
    let versions = [];
    try {
      versions = JSON.parse(dataEl.textContent || "[]");
    } catch (_e) {
      return;
    }
    if (!Array.isArray(versions) || !versions.length) return;

    const slider = root.querySelector(".replay-slider");
    const playBtn = root.querySelector(".replay-play-btn");
    const prevBtn = root.querySelector(".replay-prev-btn");
    const nextBtn = root.querySelector(".replay-next-btn");
    const labelEl = root.querySelector(".replay-meta");
    const codePre = root.querySelector(".replay-code");
    const diffPre = root.querySelector(".replay-diff");
    let idx = versions.length - 1;
    let timer = null;

    function render(i) {
      idx = Math.max(0, Math.min(versions.length - 1, i));
      const v = versions[idx];
      if (slider) slider.value = String(idx);
      if (labelEl) {
        labelEl.textContent =
          "v" + v.version + " / " + versions.length + " · " + (v.trigger || "").replace(/_/g, " ") + " · " + (v.timestamp || "-");
      }
      if (codePre) codePre.textContent = v.code || "(Empty editor)";
      if (diffPre) {
        diffPre.textContent = v.diff_from_prev || "(Initial snapshot)";
        highlightDiffPre(diffPre);
      }
    }

    function stop() {
      if (timer) {
        clearInterval(timer);
        timer = null;
      }
      if (playBtn) playBtn.textContent = "Play";
    }

    if (slider) {
      slider.max = String(versions.length - 1);
      slider.addEventListener("input", function () {
        stop();
        render(parseInt(slider.value, 10) || 0);
      });
    }
    if (prevBtn) prevBtn.addEventListener("click", function () { stop(); render(idx - 1); });
    if (nextBtn) nextBtn.addEventListener("click", function () { stop(); render(idx + 1); });
    if (playBtn) {
      playBtn.addEventListener("click", function () {
        if (timer) { stop(); return; }
        if (idx >= versions.length - 1) idx = -1;
        playBtn.textContent = "Pause";
        timer = setInterval(function () {
          if (idx >= versions.length - 1) { stop(); return; }
          render(idx + 1);
        }, 1200);
      });
    }
    render(idx);
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("pre.diff-highlight").forEach(highlightDiffPre);
    document.querySelectorAll("[data-replay-id]").forEach(initReplayWidget);
  });
})();
