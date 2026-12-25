/**
 * Shared privacy-respecting focus, copy, and screenshot proctoring tracker.
 *
 * NOTE: A web page cannot fully block operating-system screenshots, snipping tools,
 * or an external phone camera. This module provides best-effort prevention in the
 * browser, warns the candidate immediately, and logs every attempt to the server
 * (with an offline retry queue). Client-side logging can be blocked by a technical
 * user, so missing events are never proof of good behaviour.
 */
(function (global) {
  const QUEUE_KEY = "exam_proctor_offline_queue";

  function createProctor(options) {
    if (global.__examProctorInitialized) {
      return global.__examProctorInstance;
    }
    global.__examProctorInitialized = true;

    const cfg = (global.PORTAL_CONFIG && global.PORTAL_CONFIG.proctoring) || {};
    const roundName = options.roundName || "mcq";
    const getSection = options.getSection || function () { return roundName; };
    const isClockRunning = options.isClockRunning || function () { return true; };
    const graceMs = options.graceMs || cfg.focusGraceMs || 2000;
    const screenshotGraceMs = options.screenshotFocusGraceMs || cfg.screenshotFocusGraceMs || 1500;
    const blurVerifyMs = options.blurVerifyMs || cfg.blurVerifyMs || 150;
    const warningCooldownMs = options.warningCooldownMs || cfg.warningCooldownMs || 3000;
    const repeatThreshold = options.repeatThreshold || cfg.repeatThreshold || 5;
    const hideContentOnBlur =
      typeof options.hideContentOnBlur === "boolean"
        ? options.hideContentOnBlur
        : cfg.hideContentOnBlur !== false;
    const warningText =
      cfg.warningText ||
      "Notice: Copying and screenshots are not permitted during this assessment. This attempt has been recorded and will be reviewed by the evaluation team.";
    const repeatWarningText = cfg.repeatWarningText || "Repeated attempts have been recorded.";
    const onBlurClearClipboard = options.onBlurClearClipboard || null;

    let graceUntil = Date.now() + graceMs;
    let recentUiAction = "page_load";
    let isNavigating = false;
    let lossStartedAt = null;
    let blurVerifyTimer = null;
    let lastPopupAt = 0;
    let totalAttempts = 0;

    function activeElementDesc() {
      const el = document.activeElement;
      if (!el) return "none";
      const tag = (el.tagName || "").toLowerCase();
      const id = el.id ? "#" + el.id : "";
      return tag + id;
    }

    function markUiAction(label, customGraceMs) {
      recentUiAction = label || "ui_action";
      graceUntil = Date.now() + (customGraceMs || graceMs);
    }

    function markNavigating() {
      isNavigating = true;
      lossStartedAt = null;
      if (blurVerifyTimer) {
        clearTimeout(blurVerifyTimer);
        blurVerifyTimer = null;
      }
      hideBlurOverlay();
    }

    function readQueue() {
      try {
        return JSON.parse(global.localStorage.getItem(QUEUE_KEY) || "[]");
      } catch (_err) {
        return [];
      }
    }

    function writeQueue(items) {
      try {
        global.localStorage.setItem(QUEUE_KEY, JSON.stringify(items.slice(-50)));
      } catch (_err) {}
    }

    function postPayload(payload, allowQueue) {
      return fetch("/api/exam/proctor-event", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify(payload),
        keepalive: true,
      }).then(function (res) {
        if (!res.ok && allowQueue && res.status >= 500) {
          const q = readQueue();
          q.push(payload);
          writeQueue(q);
        }
      }).catch(function () {
        if (allowQueue) {
          const q = readQueue();
          q.push(payload);
          writeQueue(q);
        }
      });
    }

    function flushQueue() {
      const q = readQueue();
      if (!q.length) return;
      writeQueue([]);
      q.forEach(function (item) {
        postPayload(item, false);
      });
    }

    global.addEventListener("online", flushQueue);
    setTimeout(flushQueue, 1500);

    function sendEvent(eventType, durationMs, isSuppressed, extra) {
      const opts = extra || {};
      const payload = {
        round_name: roundName,
        event_type: eventType,
        duration_ms: typeof durationMs === "number" ? Math.max(0, Math.round(durationMs)) : null,
        visibility_state: document.visibilityState || "unknown",
        has_focus: typeof document.hasFocus === "function" ? document.hasFocus() : null,
        page_path: global.location ? global.location.pathname : "",
        section: String(getSection() || roundName).slice(0, 60),
        focused_element: activeElementDesc().slice(0, 120),
        recent_ui_action: String(recentUiAction || "").slice(0, 120),
        key_combo: opts.keyCombo ? String(opts.keyCombo).slice(0, 80) : null,
        popup_shown: Boolean(opts.popupShown),
        attempt_total: typeof opts.attemptTotal === "number" ? opts.attemptTotal : null,
        is_suppressed: Boolean(isSuppressed),
      };
      postPayload(payload, true);
    }

    // In-page warning modal (never uses alert() and never triggers blur)
    let warningBackdrop = null;
    let warningBodyEl = null;
    let warningFirmEl = null;

    function ensureWarningModal() {
      if (warningBackdrop) return;
      warningBackdrop = document.createElement("div");
      warningBackdrop.id = "integrity-warning-modal";
      warningBackdrop.className = "modal-backdrop hidden";
      warningBackdrop.setAttribute("role", "dialog");
      warningBackdrop.setAttribute("aria-modal", "true");
      warningBackdrop.style.zIndex = "80";

      const card = document.createElement("div");
      card.className = "modal-card";

      const title = document.createElement("h3");
      title.className = "card-title";
      title.textContent = "Assessment Policy Notice";

      warningBodyEl = document.createElement("p");
      warningBodyEl.className = "card-subtitle";
      warningBodyEl.id = "integrity-warning-text";
      warningBodyEl.textContent = warningText;

      warningFirmEl = document.createElement("p");
      warningFirmEl.id = "integrity-warning-firm";
      warningFirmEl.style.cssText = "color:#991B1B;font-weight:600;font-size:13px;margin:8px 0 0;";
      warningFirmEl.classList.add("hidden");
      warningFirmEl.textContent = repeatWarningText;

      const actions = document.createElement("div");
      actions.className = "form-actions";
      actions.style.marginTop = "16px";

      const okBtn = document.createElement("button");
      okBtn.type = "button";
      okBtn.id = "integrity-warning-ack-btn";
      okBtn.className = "btn btn-primary";
      okBtn.textContent = "I understand";
      okBtn.addEventListener("click", function () {
        markUiAction("integrity_warning_ack");
        warningBackdrop.classList.add("hidden");
      });

      actions.appendChild(okBtn);
      card.appendChild(title);
      card.appendChild(warningBodyEl);
      card.appendChild(warningFirmEl);
      card.appendChild(actions);
      warningBackdrop.appendChild(card);
      document.body.appendChild(warningBackdrop);
    }

    function showWarningPopup() {
      const now = Date.now();
      if (now - lastPopupAt < warningCooldownMs) {
        return false;
      }
      lastPopupAt = now;
      markUiAction("integrity_warning_modal");
      ensureWarningModal();
      if (totalAttempts >= repeatThreshold) {
        warningFirmEl.classList.remove("hidden");
      } else {
        warningFirmEl.classList.add("hidden");
      }
      warningBackdrop.classList.remove("hidden");
      return true;
    }

    function recordViolation(eventType, keyCombo) {
      if (isNavigating || !isClockRunning()) {
        return;
      }
      totalAttempts += 1;
      const popupShown = showWarningPopup();
      sendEvent(eventType, null, false, {
        keyCombo: keyCombo || eventType,
        popupShown: popupShown,
        attemptTotal: totalAttempts,
      });
    }

    // HIDE_CONTENT_ON_BLUR overlay
    let blurOverlay = null;

    function showBlurOverlay() {
      if (!hideContentOnBlur || isNavigating || !isClockRunning()) return;
      if (!blurOverlay) {
        blurOverlay = document.createElement("div");
        blurOverlay.id = "blur-hide-overlay";
        blurOverlay.className = "blur-hide-overlay hidden";
        blurOverlay.innerHTML =
          "<div><h2 style='margin:0 0 8px;'>Assessment Content Hidden</h2><p style='margin:0;opacity:0.9;'>Return focus to this window to continue your assessment.</p></div>";
        document.body.appendChild(blurOverlay);
      }
      blurOverlay.classList.remove("hidden");
    }

    function hideBlurOverlay() {
      if (blurOverlay) {
        blurOverlay.classList.add("hidden");
      }
    }

    function beginFocusLoss(source) {
      if (onBlurClearClipboard) {
        onBlurClearClipboard();
      }
      if (isNavigating || !isClockRunning()) {
        return;
      }
      if (Date.now() < graceUntil) {
        return;
      }
      showBlurOverlay();
      if (lossStartedAt !== null) {
        return;
      }
      lossStartedAt = Date.now();
      recentUiAction = source || "focus_loss";
    }

    function endFocusLoss() {
      hideBlurOverlay();
      if (blurVerifyTimer) {
        clearTimeout(blurVerifyTimer);
        blurVerifyTimer = null;
      }
      if (lossStartedAt === null) {
        return;
      }
      const durationMs = Date.now() - lossStartedAt;
      lossStartedAt = null;
      if (isNavigating || !isClockRunning()) {
        return;
      }
      sendEvent("focus_lost", durationMs, false);
    }

    document.addEventListener("visibilitychange", function () {
      if (document.hidden) {
        beginFocusLoss("visibility_hidden");
      } else {
        endFocusLoss();
      }
    });

    global.addEventListener("blur", function () {
      if (onBlurClearClipboard) {
        onBlurClearClipboard();
      }
      if (isNavigating || !isClockRunning() || Date.now() < graceUntil) {
        return;
      }
      if (blurVerifyTimer) {
        clearTimeout(blurVerifyTimer);
      }
      blurVerifyTimer = setTimeout(function () {
        blurVerifyTimer = null;
        if (!isNavigating && isClockRunning() && Date.now() >= graceUntil) {
          if (document.hidden || !document.hasFocus()) {
            beginFocusLoss("window_blur");
          }
        }
      }, blurVerifyMs);
    });

    global.addEventListener("focus", function () {
      if (!document.hidden) {
        endFocusLoss();
      }
    });

    document.addEventListener("fullscreenchange", function () {
      if (!document.fullscreenElement && !isNavigating && isClockRunning() && Date.now() >= graceUntil) {
        sendEvent("fullscreen_exit", null, false);
      }
    });

    // Global keyboard shortcut protection (screenshots, print, devtools, save/source)
    document.addEventListener("keyup", function (event) {
      if (event.key === "PrintScreen") {
        graceUntil = Math.max(graceUntil, Date.now() + screenshotGraceMs);
        if (blurVerifyTimer) {
          clearTimeout(blurVerifyTimer);
          blurVerifyTimer = null;
        }
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText("").catch(function () {});
        }
        recordViolation("screenshot_attempt", "PrintScreen");
      }
    });

    document.addEventListener("keydown", function (event) {
      const k = (event.key || "").toLowerCase();
      const mod = event.ctrlKey || event.metaKey;

      // Win+Shift+S or Cmd+Shift+3/4/5
      if (event.metaKey && event.shiftKey && ["s", "3", "4", "5"].includes(k)) {
        event.preventDefault();
        graceUntil = Math.max(graceUntil, Date.now() + screenshotGraceMs);
        if (blurVerifyTimer) {
          clearTimeout(blurVerifyTimer);
          blurVerifyTimer = null;
        }
        recordViolation("screenshot_attempt", "Meta+Shift+" + k.toUpperCase());
        return;
      }
      // Print
      if (mod && k === "p") {
        event.preventDefault();
        recordViolation("print_attempt", (event.ctrlKey ? "Ctrl" : "Cmd") + "+P");
        return;
      }
      // Save / View Source
      if (mod && (k === "s" || k === "u")) {
        event.preventDefault();
        recordViolation("devtools_shortcut", (event.ctrlKey ? "Ctrl" : "Cmd") + "+" + k.toUpperCase());
        return;
      }
      // DevTools: F12, Ctrl+Shift+I/J/C, Cmd+Alt+I/J/C
      if (
        event.key === "F12" ||
        (event.ctrlKey && event.shiftKey && ["i", "j", "c"].includes(k)) ||
        (event.metaKey && event.altKey && ["i", "j", "c"].includes(k))
      ) {
        event.preventDefault();
        recordViolation("devtools_shortcut", event.key === "F12" ? "F12" : "DevTools+" + k.toUpperCase());
      }
    });

    global.addEventListener("beforeprint", function () {
      recordViolation("print_attempt", "beforeprint");
    });

    function protectReadOnlyZone(el) {
      if (!el) return;
      el.classList.add("no-copy-zone");
      el.addEventListener("copy", function (e) {
        e.preventDefault();
        recordViolation("copy_attempt", "copy");
      });
      el.addEventListener("cut", function (e) {
        e.preventDefault();
        recordViolation("cut_attempt", "cut");
      });
      el.addEventListener("dragstart", function (e) {
        e.preventDefault();
      });
      el.addEventListener("contextmenu", function (e) {
        e.preventDefault();
        recordViolation("contextmenu_attempt", "contextmenu");
      });
    }

    global.addEventListener("beforeunload", markNavigating);
    global.addEventListener("pagehide", markNavigating);

    const instance = {
      markUiAction: markUiAction,
      markNavigating: markNavigating,
      protectReadOnlyZone: protectReadOnlyZone,
      recordViolation: recordViolation,
      sendEvent: function (eventType, durationMs) {
        sendEvent(eventType, durationMs, false);
      },
      getAttemptTotal: function () {
        return totalAttempts;
      },
    };
    global.__examProctorInstance = instance;
    return instance;
  }

  global.ExamProctor = { create: createProctor };
})(window);
