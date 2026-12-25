/**
 * Theory Written Assessment Controller:
 * - Renders all theory questions on one page with live char/word counters
 * - Autosaves drafts to /api/theory/draft
 * - Enforces single countdown timer and auto-submits at 00:00
 * - Integrates shared proctoring (paste/copy/blur protection)
 */
(function () {
  "use strict";

  const rootEl = document.getElementById("theory-exam-root");
  const minChars = parseInt((rootEl && rootEl.dataset.minChars) || "30", 10);
  const maxChars = parseInt((rootEl && rootEl.dataset.maxChars) || "800", 10);

  let questions = [];
  let remainingSeconds = 0;
  let timerHandle = null;
  let isSubmitting = false;
  let proctor = null;
  const draftTimers = {};

  const timerEl = document.getElementById("theory-timer");
  const progressEl = document.getElementById("theory-progress-text");
  const navGridEl = document.getElementById("theory-nav-grid");
  const listEl = document.getElementById("theory-questions-list");
  const saveStatusEl = document.getElementById("theory-save-status");
  const areaEl = document.getElementById("theory-area");
  const openSubmitBtn = document.getElementById("theory-open-submit-btn");
  const bottomSubmitBtn = document.getElementById("theory-bottom-submit-btn");
  const modalEl = document.getElementById("theory-submit-modal");
  const modalBodyEl = document.getElementById("theory-modal-body");
  const modalCancelBtn = document.getElementById("theory-modal-cancel-btn");
  const modalConfirmBtn = document.getElementById("theory-modal-confirm-btn");

  function formatTime(sec) {
    const s = Math.max(0, Math.floor(sec));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return String(m).padStart(2, "0") + ":" + String(r).padStart(2, "0");
  }

  function countWords(text) {
    const trimmed = (text || "").trim();
    if (!trimmed) return 0;
    return trimmed.split(/\s+/).length;
  }

  function getCsrfHeaders() {
    if (window.getCsrfHeaders) return window.getCsrfHeaders();
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? { "X-CSRF-Token": meta.content } : {};
  }

  function updateHeaderAndNav() {
    const drafted = questions.filter((q) => (q.answer_text || "").trim().length >= minChars).length;
    if (progressEl) {
      progressEl.textContent = drafted + " of " + questions.length + " drafted (>= " + minChars + " chars)";
    }
    if (!navGridEl) return;
    navGridEl.innerHTML = "";
    questions.forEach((q, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "nav-btn" + ((q.answer_text || "").trim().length > 0 ? " is-answered" : "");
      btn.textContent = String(idx + 1);
      btn.addEventListener("click", function () {
        const card = document.getElementById("theory-card-" + q.answer_id);
        if (card) card.scrollIntoView({ behavior: "smooth", block: "start" });
      });
      navGridEl.appendChild(btn);
    });
  }

  const _pendingDrafts = new Map();
  const _draftQueueKey = "portal_theory_unsaved";
  let _draftSeq = 0;

  function _persistDraftQueue() {
    try {
      const obj = {};
      _pendingDrafts.forEach((v, k) => { obj[String(k)] = v; });
      if (Object.keys(obj).length) localStorage.setItem(_draftQueueKey, JSON.stringify(obj));
      else localStorage.removeItem(_draftQueueKey);
    } catch (_e) {}
  }

  window.addEventListener("beforeunload", function (ev) {
    if (_pendingDrafts.size > 0 && !isSubmitting) {
      ev.preventDefault();
      ev.returnValue = "You have unsaved theory answers that are still retrying.";
    }
  });

  async function saveDraft(answerId, text) {
    if (isSubmitting) return;
    _draftSeq += 1;
    const seq = _draftSeq;
    const idempotencyKey = `theory:${answerId}:${seq}:${Date.now()}`;
    _pendingDrafts.set(answerId, { answer_text: text, seq: seq, idempotency_key: idempotencyKey });
    _persistDraftQueue();
    if (saveStatusEl) saveStatusEl.textContent = "Saving...";

    const delays = [0, 400, 1200, 2500];
    for (let attempt = 0; attempt < delays.length; attempt++) {
      if (delays[attempt] > 0) {
        if (saveStatusEl) saveStatusEl.textContent = navigator.onLine ? "Retrying..." : "Offline — kept locally, retrying when reconnected...";
        await new Promise((r) => setTimeout(r, delays[attempt]));
      }
      try {
        const res = await fetch("/api/theory/draft", {
          method: "POST",
          credentials: "same-origin",
          headers: Object.assign({ "Content-Type": "application/json" }, getCsrfHeaders()),
          body: JSON.stringify({
            answer_id: answerId,
            answer_text: text,
            seq: seq,
            idempotency_key: idempotencyKey,
          }),
        });
        if (res.status === 409) {
          _pendingDrafts.delete(answerId);
          _persistDraftQueue();
          let nextUrl = "/exam/mcq/start";
          try {
            const errData = await res.json();
            if (errData && errData.code === "section_expired" && errData.next_url) nextUrl = errData.next_url;
          } catch (_e) {}
          if (proctor && proctor.markNavigating) proctor.markNavigating();
          window.location.href = nextUrl;
          return;
        }
        if (res.status === 403) {
          let errCode = "";
          try {
            const errData = await res.json();
            errCode = (errData && errData.code) || "";
          } catch (_e) {}
          if (errCode === "csrf_expired") {
            if (saveStatusEl) saveStatusEl.textContent = "Security token refreshed — retrying...";
            continue;
          }
          _pendingDrafts.delete(answerId);
          _persistDraftQueue();
          if (proctor && proctor.markNavigating) proctor.markNavigating();
          window.location.href = "/exam/mcq/start";
          return;
        }
        if (res.status === 429) {
          const retryAfterSec = parseInt(res.headers.get("Retry-After") || "1", 10);
          if (saveStatusEl) saveStatusEl.textContent = `Busy — retrying in ${Math.max(1, retryAfterSec)}s...`;
          await new Promise((r) => setTimeout(r, Math.min(5000, Math.max(1, retryAfterSec) * 1000)));
          continue;
        }
        if (res.ok) {
          _pendingDrafts.delete(answerId);
          _persistDraftQueue();
          if (saveStatusEl) saveStatusEl.textContent = "Saved";
          return;
        }
      } catch (_e) {
        // Retry transient network error
      }
    }
    if (saveStatusEl) {
      saveStatusEl.textContent = navigator.onLine
        ? "Not saved — kept locally, will retry on next edit"
        : "You're offline — we kept your answers locally";
    }
  }

  function renderQuestions() {
    if (!listEl) return;
    listEl.innerHTML = "";
    questions.forEach((q, idx) => {
      const card = document.createElement("div");
      card.id = "theory-card-" + q.answer_id;
      card.className = "all-question-block";
      card.style.cssText = "border: 1px solid #e2e8f0; border-radius: 8px; padding: 16px; background: #fff;";

      const header = document.createElement("div");
      header.style.cssText = "display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;";
      const badge = document.createElement("span");
      badge.className = "question-badge";
      badge.textContent = "Question " + (idx + 1) + " of " + questions.length;
      header.appendChild(badge);
      card.appendChild(header);

      const stem = document.createElement("p");
      stem.style.cssText = "font-weight: 600; margin: 0 0 10px 0; color: #0f172a;";
      stem.textContent = q.question_text;
      card.appendChild(stem);

      const qMax = q.max_chars || maxChars;
      const ta = document.createElement("textarea");
      ta.rows = q.answer_type === "code" ? 8 : 5;
      ta.maxLength = qMax;
      ta.value = q.answer_text || "";
      ta.placeholder = "Write your answer here (" + minChars + " to " + qMax + " characters)...";
      ta.style.cssText = q.answer_type === "code"
        ? "width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:6px; font-family:'JetBrains Mono', ui-monospace, monospace; font-size:13px; resize:vertical;"
        : "width:100%; padding:10px; border:1px solid #cbd5e1; border-radius:6px; font-family:inherit; font-size:14px; resize:vertical;";
      if (q.answer_type === "code") {
        ta.classList.add("mono");
      }
      ta.addEventListener("paste", function (ev) {
        ev.preventDefault();
      });

      const counter = document.createElement("div");
      counter.style.cssText = "display:flex; justify-content:space-between; font-size:12px; color:#64748b; margin-top:6px;";
      const updateCounter = function () {
        const val = ta.value || "";
        const wc = countWords(val);
        counter.textContent = val.length + " / " + qMax + " chars | " + wc + " words (min " + minChars + " chars)";
        counter.style.color = val.trim().length > 0 && val.trim().length < minChars ? "#b45309" : "#64748b";
      };
      updateCounter();

      ta.addEventListener("input", function () {
        q.answer_text = ta.value;
        updateCounter();
        updateHeaderAndNav();
        if (draftTimers[q.answer_id]) clearTimeout(draftTimers[q.answer_id]);
        draftTimers[q.answer_id] = setTimeout(function () {
          saveDraft(q.answer_id, ta.value);
        }, 450);
      });
      ta.addEventListener("blur", function () {
        saveDraft(q.answer_id, ta.value);
      });

      card.appendChild(ta);
      card.appendChild(counter);
      listEl.appendChild(card);
    });
    updateHeaderAndNav();
  }

  async function submitTheorySection() {
    if (isSubmitting) return;
    isSubmitting = true;
    try {
      const drafts = questions.map((q) => ({ answer_id: q.answer_id, answer_text: q.answer_text || "" }));
      const res = await fetch("/api/theory/submit", {
        method: "POST",
        credentials: "same-origin",
        headers: Object.assign({ "Content-Type": "application/json" }, getCsrfHeaders()),
        body: JSON.stringify({ answers: drafts }),
      });
      const data = await res.json();
      if (proctor && proctor.markNavigating) proctor.markNavigating();
      window.location.href = (data && data.next_url) || "/exam/mcq/start";
    } catch (_e) {
      isSubmitting = false;
      if (saveStatusEl) saveStatusEl.textContent = "Submission failed, please retry.";
    }
  }

  function openConfirmModal() {
    const shortCount = questions.filter((q) => (q.answer_text || "").trim().length < minChars).length;
    if (modalBodyEl) {
      modalBodyEl.textContent =
        (shortCount > 0 ? shortCount + " answer(s) are empty or below " + minChars + " characters. " : "") +
        "Once submitted, you cannot return to or edit your theory answers.";
    }
    if (modalEl) modalEl.classList.remove("hidden");
  }

  function startTimer() {
    if (timerEl) timerEl.textContent = formatTime(remainingSeconds);
    timerHandle = setInterval(function () {
      remainingSeconds -= 1;
      if (timerEl) timerEl.textContent = formatTime(remainingSeconds);
      if (remainingSeconds <= 0) {
        clearInterval(timerHandle);
        submitTheorySection();
      }
    }, 1000);
  }

  function initProctor() {
    if (!window.ExamProctor || !window.ExamProctor.create || !rootEl) return;
    proctor = window.ExamProctor.create({
      roundName: "theory",
      getSection: function () { return "theory"; },
      isClockRunning: function () { return !isSubmitting && remainingSeconds > 0; },
      hideContentOnBlur: rootEl.dataset.hideOnBlur !== "false",
      warningCooldownMs: parseInt(rootEl.dataset.warningCooldownMs || "3000", 10),
      repeatThreshold: parseInt(rootEl.dataset.repeatThreshold || "5", 10),
    });
  }

  if (openSubmitBtn) openSubmitBtn.addEventListener("click", openConfirmModal);
  if (bottomSubmitBtn) bottomSubmitBtn.addEventListener("click", openConfirmModal);
  if (modalCancelBtn) {
    modalCancelBtn.addEventListener("click", function () {
      if (modalEl) modalEl.classList.add("hidden");
    });
  }
  if (modalConfirmBtn) modalConfirmBtn.addEventListener("click", submitTheorySection);

  (async function init() {
    initProctor();
    const res = await fetch("/api/theory/state", { credentials: "same-origin" });
    if (res.status === 403 || res.status === 409) {
      let nextUrl = "/exam/mcq/start";
      try {
        const errData = await res.json();
        if (errData && errData.code === "section_expired" && errData.next_url) nextUrl = errData.next_url;
      } catch (_e) {}
      if (proctor && proctor.markNavigating) proctor.markNavigating();
      window.location.href = nextUrl;
      return;
    }
    if (!res.ok) {
      window.location.href = "/instructions";
      return;
    }
    const data = await res.json();
    questions = data.questions || [];
    remainingSeconds = data.remaining_seconds || 0;
    renderQuestions();
    startTimer();
  })();
})();
