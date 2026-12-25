/* Admin Shell Interactions: CSRF, sidebar rail/drawer, dropdowns, search, modals, toasts */
(function () {
  "use strict";

  function injectCsrfTokens() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    const token = meta ? meta.getAttribute("content") : "";
    if (!token) return;
    document.querySelectorAll('form[method="post"], form[method="POST"]').forEach(function (form) {
      if (!form.querySelector('input[name="csrf_token"]')) {
        const input = document.createElement("input");
        input.type = "hidden";
        input.name = "csrf_token";
        input.value = token;
        form.appendChild(input);
      }
    });
  }

  function initSidebar() {
    const shell = document.getElementById("admin-shell");
    const collapseBtn = document.getElementById("sidebar-collapse-btn");
    const mobileBtn = document.getElementById("mobile-menu-btn");
    if (!shell) return;

    try {
      if (window.localStorage.getItem("admin_sidebar_collapsed") === "1") {
        shell.classList.add("is-collapsed");
      }
    } catch (_err) {
      // ignore storage errors
    }

    if (collapseBtn) {
      collapseBtn.addEventListener("click", function () {
        const collapsed = shell.classList.toggle("is-collapsed");
        collapseBtn.setAttribute("aria-expanded", collapsed ? "false" : "true");
        try {
          window.localStorage.setItem("admin_sidebar_collapsed", collapsed ? "1" : "0");
        } catch (_err) {
          // ignore
        }
      });
    }

    if (mobileBtn) {
      mobileBtn.addEventListener("click", function () {
        const open = shell.classList.toggle("is-drawer-open");
        mobileBtn.setAttribute("aria-expanded", open ? "true" : "false");
      });
    }

    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && shell.classList.contains("is-drawer-open")) {
        shell.classList.remove("is-drawer-open");
        if (mobileBtn) mobileBtn.setAttribute("aria-expanded", "false");
      }
    });
  }

  function initDropdowns() {
    const triggers = document.querySelectorAll("[data-dropdown-target]");
    function closeAll() {
      triggers.forEach(function (btn) {
        btn.setAttribute("aria-expanded", "false");
        const menu = document.getElementById(btn.getAttribute("data-dropdown-target"));
        if (menu) menu.classList.add("hidden");
      });
    }

    triggers.forEach(function (btn) {
      btn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        const targetId = btn.getAttribute("data-dropdown-target");
        const menu = document.getElementById(targetId);
        if (!menu) return;
        const wasOpen = !menu.classList.contains("hidden");
        closeAll();
        if (!wasOpen) {
          menu.classList.remove("hidden");
          btn.setAttribute("aria-expanded", "true");
        }
      });
    });

    document.addEventListener("click", closeAll);
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") closeAll();
    });
  }

  function initGlobalSearch() {
    const input = document.getElementById("admin-global-search");
    const box = document.getElementById("admin-search-results");
    if (!input || !box) return;

    let timer = null;
    let activeIdx = -1;

    function hideResults() {
      box.classList.add("hidden");
      box.innerHTML = "";
      activeIdx = -1;
    }

    input.addEventListener("input", function () {
      const q = input.value.trim();
      clearTimeout(timer);
      if (q.length < 2) {
        hideResults();
        return;
      }
      timer = setTimeout(async function () {
        try {
          const res = await fetch("/admin/api/search?q=" + encodeURIComponent(q), { credentials: "same-origin" });
          if (!res.ok) return;
          const data = await res.json();
          const items = data.results || [];
          box.innerHTML = "";
          if (!items.length) {
            const empty = document.createElement("div");
            empty.className = "field-hint";
            empty.style.padding = "8px 12px";
            empty.textContent = "No matching candidates.";
            box.appendChild(empty);
          } else {
            items.forEach(function (item, idx) {
              const a = document.createElement("a");
              a.className = "search-result-item" + (idx === 0 ? " is-active" : "");
              a.href = item.url;
              const title = document.createElement("strong");
              title.textContent = item.full_name;
              const sub = document.createElement("span");
              sub.className = "field-hint";
              sub.textContent = item.email + " | " + item.track_label;
              a.appendChild(title);
              a.appendChild(sub);
              box.appendChild(a);
            });
            activeIdx = 0;
          }
          box.classList.remove("hidden");
        } catch (_err) {
          hideResults();
        }
      }, 180);
    });

    input.addEventListener("keydown", function (ev) {
      const links = box.querySelectorAll("a.search-result-item");
      if (ev.key === "Escape") {
        hideResults();
      } else if (ev.key === "Enter" && links.length) {
        ev.preventDefault();
        const target = links[Math.max(0, activeIdx)] || links[0];
        window.location.href = target.href;
      } else if ((ev.key === "ArrowDown" || ev.key === "ArrowUp") && links.length) {
        ev.preventDefault();
        activeIdx = ev.key === "ArrowDown" ? (activeIdx + 1) % links.length : (activeIdx - 1 + links.length) % links.length;
        links.forEach(function (el, i) { el.classList.toggle("is-active", i === activeIdx); });
      }
    });
  }

  function showToast(message) {
    const region = document.getElementById("admin-toast-region");
    if (!region) return;
    const toast = document.createElement("div");
    toast.className = "ui-toast";
    toast.textContent = message;
    region.appendChild(toast);
    setTimeout(function () { toast.remove(); }, 3500);
  }

  function initModals() {
    let lastTrigger = null;
    document.querySelectorAll("[data-modal-open]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const modal = document.getElementById(btn.getAttribute("data-modal-open"));
        if (!modal) return;
        lastTrigger = btn;
        modal.classList.remove("hidden");
        const focusable = modal.querySelector("button, [href], input, select, textarea");
        if (focusable) focusable.focus();
      });
    });

    document.querySelectorAll("[data-modal-close]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const modal = btn.closest(".ui-modal-backdrop");
        if (modal) modal.classList.add("hidden");
        if (lastTrigger) lastTrigger.focus();
      });
    });

    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") {
        document.querySelectorAll(".ui-modal-backdrop:not(.hidden)").forEach(function (m) {
          m.classList.add("hidden");
          if (lastTrigger) lastTrigger.focus();
        });
      }
    });
  }

  window.AdminUI = { showToast: showToast };

  document.addEventListener("DOMContentLoaded", function () {
    injectCsrfTokens();
    initSidebar();
    initDropdowns();
    initGlobalSearch();
    initModals();
    document.querySelectorAll("[data-toast-demo]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        showToast(btn.getAttribute("data-toast-demo") || "Done");
      });
    });
  });
})();
