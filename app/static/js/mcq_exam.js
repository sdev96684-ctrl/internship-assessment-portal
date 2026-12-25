/**
 * Round 1 MCQ Exam Controller:
 * - Supports multistage_adaptive (default), fixed_all_visible, and fully_adaptive
 * - Loads candidate-safe questions and server-computed remaining_seconds
 * - Tracks focused active view time per question and mark-for-review flags
 * - Enforces single shared countdown timer and auto-submits at 00:00
 */

(function () {
  "use strict";

  const mcqRootEl = document.getElementById("mcq-exam-root");
  const apiPrefix = (mcqRootEl && mcqRootEl.dataset.apiPrefix) || "/api/mcq";

  let questions = [];
  let totalTargetQuestions = 0;
  let examMode = "multistage_adaptive";
  let currentStage = 1;
  let totalStages = 1;
  let currentIdx = 0;
  let remainingSeconds = 0;
  let timerHandle = null;
  let isSubmitting = false;

  // Per-question focused view-time tracking (admin-only telemetry)
  let activeAssignmentId = null;
  let activeFocusStart = null;

  const timerEl = document.getElementById("mcq-timer");
  const stageBadgeEl = document.getElementById("stage-status-badge");
  const progressEl = document.getElementById("exam-progress-text");
  const navGridEl = document.getElementById("question-nav-grid");
  const qBadgeEl = document.getElementById("q-number-badge");
  const qStemEl = document.getElementById("question-stem");
  const optionsListEl = document.getElementById("options-list");
  const saveStatusEl = document.getElementById("save-status-indicator");
  const prevBtn = document.getElementById("prev-btn");
  const nextBtn = document.getElementById("next-btn");
  const openReviewBtn = document.getElementById("open-review-btn");
  const openOverviewBtn = document.getElementById("open-overview-btn");
  const markReviewBtn = document.getElementById("mark-review-btn");
  const startStageBtn = document.getElementById("start-stage-btn");
  const stageOverviewViewEl = document.getElementById("stage-overview-view");
  const stageOverviewBadgeEl = document.getElementById("stage-overview-badge");
  const stageOverviewListEl = document.getElementById("stage-overview-list");
  const allQuestionsViewEl = document.getElementById("all-questions-view");
  const allQuestionsBadgeEl = document.getElementById("all-questions-badge");
  const allQuestionsListEl = document.getElementById("all-questions-list");
  const allSaveStatusEl = document.getElementById("all-save-status");
  const allReviewSubmitBtn = document.getElementById("all-review-submit-btn");
  const questionViewEl = document.getElementById("question-view");
  const reviewViewEl = document.getElementById("review-view");
  const reviewSummaryEl = document.getElementById("review-summary-text");
  const reviewListEl = document.getElementById("review-list");
  const backToExamBtn = document.getElementById("back-to-exam-btn");
  const confirmSubmitBtn = document.getElementById("confirm-submit-btn");
  const submitModalEl = document.getElementById("submit-modal");
  const modalCancelBtn = document.getElementById("modal-cancel-btn");
  const modalConfirmBtn = document.getElementById("modal-confirm-btn");
  const modalTitleEl = document.getElementById("modal-title");
  const modalBodyEl = document.getElementById("modal-body-text");
  const questionAreaEl = document.getElementById("question-area");

  function isFixedAllVisibleMode() {
    return examMode === "fixed_all_visible";
  }

  function isStageOverviewMode() {
    return examMode === "multistage_adaptive";
  }

  function flushViewTime() {
    if (activeAssignmentId !== null && activeFocusStart !== null) {
      const deltaMs = Math.max(0, Math.round(Date.now() - activeFocusStart));
      activeFocusStart = document.hasFocus() && !document.hidden ? Date.now() : null;
      if (deltaMs >= 200) {
        fetch(`${apiPrefix}/view-time`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          credentials: "same-origin",
          keepalive: true,
          body: JSON.stringify({
            assignment_id: activeAssignmentId,
            view_delta_ms: Math.min(deltaMs, 300000),
          }),
        }).catch(function () {});
      }
    }
  }

  function startViewingQuestion(assignmentId) {
    if (activeAssignmentId !== assignmentId) {
      flushViewTime();
      activeAssignmentId = assignmentId;
    }
    if (document.hasFocus() && !document.hidden && !questionViewEl.classList.contains("hidden")) {
      activeFocusStart = Date.now();
    } else {
      activeFocusStart = null;
    }
  }

  function formatTime(totalSec) {
    const mins = Math.floor(totalSec / 60);
    const secs = totalSec % 60;
    return String(mins).padStart(2, "0") + ":" + String(secs).padStart(2, "0");
  }

  function updateHeaderStats() {
    const answeredCount = questions.filter((q) => q.selected_index !== null).length;
    const unansweredCount = questions.length - answeredCount;
    const denom = isStageOverviewMode() || isFixedAllVisibleMode() ? questions.length : (totalTargetQuestions || questions.length);
    if (stageBadgeEl) {
      if (examMode === "multistage_adaptive") {
        stageBadgeEl.textContent = "Stage " + currentStage + " of " + totalStages;
      } else if (examMode === "fixed_all_visible") {
        stageBadgeEl.textContent = "All " + denom + " Questions";
      } else {
        stageBadgeEl.textContent = "Adaptive Mode";
      }
    }
    progressEl.textContent = answeredCount + " of " + denom + " answered (" + unansweredCount + " unanswered)";
    const isIntermediateStage = examMode === "multistage_adaptive" && currentStage < totalStages;
    openReviewBtn.textContent = isIntermediateStage ? "Review & Lock Stage " + currentStage : "Review and Submit";
    confirmSubmitBtn.textContent = isIntermediateStage ? "Lock Stage " + currentStage + " & Continue" : "Submit Round 1";
  }

  function renderNavigator() {
    navGridEl.innerHTML = "";
    questions.forEach((q, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "nav-btn";
      if (idx === currentIdx && !questionViewEl.classList.contains("hidden")) {
        btn.classList.add("is-current");
      } else if (q.selected_index !== null) {
        btn.classList.add("is-answered");
      }
      btn.textContent = q.marked_for_review ? String(q.order_index) + "*" : String(q.order_index);
      btn.setAttribute("aria-label", "Go to question " + q.order_index);
      btn.addEventListener("click", function () {
        currentIdx = idx;
        if (isFixedAllVisibleMode()) {
          showAllQuestionsView();
          const target = document.getElementById("mcq-card-" + q.assignment_id);
          if (target) {
            target.scrollIntoView({ behavior: "smooth", block: "start" });
          }
          renderNavigator();
          return;
        }
        showQuestionView();
        renderQuestion();
      });
      navGridEl.appendChild(btn);
    });
    updateHeaderStats();
  }

  function renderStageOverview() {
    if (!stageOverviewViewEl || !stageOverviewListEl) return;
    flushViewTime();
    activeAssignmentId = null;
    activeFocusStart = null;

    questionViewEl.classList.add("hidden");
    reviewViewEl.classList.add("hidden");
    stageOverviewViewEl.classList.remove("hidden");

    if (stageOverviewBadgeEl) {
      stageOverviewBadgeEl.textContent =
        examMode === "multistage_adaptive"
          ? "Stage " + currentStage + " of " + totalStages + " Overview (" + questions.length + " questions)"
          : "All Questions Overview (" + questions.length + " questions)";
    }

    stageOverviewListEl.innerHTML = "";
    questions.forEach((q, idx) => {
      const card = document.createElement("div");
      card.style.cssText =
        "border: 1px solid var(--color-border); border-radius: 8px; padding: 12px; display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; background: #fff;";

      const left = document.createElement("div");
      const titleRow = document.createElement("div");
      titleRow.style.cssText = "font-size: 13px; font-weight: 600; margin-bottom: 4px;";
      titleRow.textContent = "Question " + q.order_index;

      const stemP = document.createElement("div");
      stemP.style.cssText = "font-size: 14px; color: var(--color-text);";
      stemP.textContent = q.question_text;

      left.appendChild(titleRow);
      left.appendChild(stemP);

      const right = document.createElement("div");
      right.style.cssText = "display: flex; flex-direction: column; align-items: flex-end; gap: 6px; flex-shrink: 0;";

      const statusPill = document.createElement("span");
      statusPill.className = q.selected_index !== null ? "status-pill status-shortlisted" : "status-pill";
      statusPill.textContent = q.selected_index !== null ? "Answered" : "Unanswered";
      right.appendChild(statusPill);

      if (q.marked_for_review) {
        const revPill = document.createElement("span");
        revPill.className = "status-pill";
        revPill.style.cssText = "background: #FEF3C7; color: #92400E;";
        revPill.textContent = "Marked for Review";
        right.appendChild(revPill);
      }

      const openBtn = document.createElement("button");
      openBtn.type = "button";
      openBtn.className = "btn btn-secondary";
      openBtn.style.cssText = "height: 30px; font-size: 12px;";
      openBtn.textContent = q.selected_index !== null ? "Edit" : "Answer";
      openBtn.addEventListener("click", function () {
        currentIdx = idx;
        showQuestionView();
        renderQuestion();
      });
      right.appendChild(openBtn);

      card.appendChild(left);
      card.appendChild(right);
      stageOverviewListEl.appendChild(card);
    });
    renderNavigator();
  }

  const _pendingSaves = new Map();
  const _queueKey = `portal_unsaved_${apiPrefix}`;
  let _saveSeq = 0;

  function _nextIdempotencyKey(assignmentId) {
    _saveSeq += 1;
    return `${apiPrefix}:${assignmentId}:${_saveSeq}:${Date.now()}`;
  }

  function _persistQueue() {
    try {
      const obj = {};
      _pendingSaves.forEach((v, k) => { obj[String(k)] = v; });
      if (Object.keys(obj).length) localStorage.setItem(_queueKey, JSON.stringify(obj));
      else localStorage.removeItem(_queueKey);
    } catch (_e) {}
  }

  window.addEventListener("beforeunload", function (ev) {
    if (_pendingSaves.size > 0 && !isSubmitting) {
      ev.preventDefault();
      ev.returnValue = "You have unsaved answers that are still retrying.";
    }
  });

  async function _postAnswerWithRetry(assignmentId, selectedIndex, statusEl) {
    const idempotencyKey = _nextIdempotencyKey(assignmentId);
    const seq = _saveSeq;
    _pendingSaves.set(assignmentId, { selected_index: selectedIndex, idempotency_key: idempotencyKey, seq: seq });
    _persistQueue();
    const delays = [0, 400, 1200, 2500];
    for (let attempt = 0; attempt < delays.length; attempt++) {
      if (delays[attempt] > 0) {
        if (statusEl) statusEl.textContent = "Retrying...";
        await new Promise((r) => setTimeout(r, delays[attempt]));
      }
      try {
        const res = await fetch(`${apiPrefix}/answer`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          credentials: "same-origin",
          body: JSON.stringify({
            assignment_id: assignmentId,
            selected_index: selectedIndex,
            idempotency_key: idempotencyKey,
            seq: seq,
          }),
        });
        if (res.status === 409) {
          _pendingSaves.delete(assignmentId);
          _persistQueue();
          let nextUrl = apiPrefix === "/api/aptitude" ? "/exam/theory" : "/exam/coding";
          try {
            const errData = await res.json();
            if (errData && errData.code === "section_expired" && errData.next_url) nextUrl = errData.next_url;
          } catch (_e) {}
          if (proctor) proctor.markNavigating();
          window.location.href = nextUrl;
          return { ok: false, expired: true };
        }
        if (res.status === 403) {
          let errCode = "";
          try {
            const errData = await res.json();
            errCode = (errData && errData.code) || "";
          } catch (_e) {}
          if (errCode === "csrf_expired") {
            if (statusEl) statusEl.textContent = "Session security token refreshed — retrying...";
            continue;
          }
          _pendingSaves.delete(assignmentId);
          _persistQueue();
          let nextUrl = apiPrefix === "/api/aptitude" ? "/exam/theory" : "/exam/coding";
          if (proctor) proctor.markNavigating();
          window.location.href = nextUrl;
          return { ok: false, expired: true };
        }
        if (res.status === 429) {
          const retryAfterSec = parseInt(res.headers.get("Retry-After") || "1", 10);
          if (statusEl) statusEl.textContent = `Rate limited — retrying in ${Math.max(1, retryAfterSec)}s...`;
          await new Promise((r) => setTimeout(r, Math.min(5000, Math.max(1, retryAfterSec) * 1000)));
          continue;
        }
        if (res.ok) {
          _pendingSaves.delete(assignmentId);
          _persistQueue();
          return { ok: true, expired: false };
        }
        if (res.status >= 400 && res.status < 500) {
          if (statusEl) statusEl.textContent = "Not saved: validation error";
          return { ok: false, expired: false, fatal: true };
        }
      } catch (_err) {
        // Retry transient network error
      }
    }
    return { ok: false, expired: false };
  }

  async function saveAnswer(assignmentId, selectedIndex) {
    saveStatusEl.textContent = "Saving...";
    const result = await _postAnswerWithRetry(assignmentId, selectedIndex, saveStatusEl);
    if (result.expired) return;
    if (!result.ok) {
      saveStatusEl.textContent = "Not saved — retrying soon";
      return;
    }
    saveStatusEl.textContent = "Saved";
    try {
      if (examMode === "fully_adaptive" && questions.length < totalTargetQuestions) {
        const prevLen = questions.length;
        const stateRes = await fetch(`${apiPrefix}/state`, { credentials: "same-origin" });
        if (stateRes.ok) {
          const stateData = await stateRes.json();
          questions = stateData.questions || questions;
          totalTargetQuestions = stateData.total_questions || totalTargetQuestions;
          if (questions.length > prevLen) {
            renderNavigator();
            renderQuestion();
          }
        }
      }
    } catch (_err) {}
  }

  async function toggleMarkForReview() {
    if (!questions.length) return;
    const q = questions[currentIdx];
    const nextFlag = !q.marked_for_review;
    try {
      const res = await fetch(`${apiPrefix}/mark-review`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({
          assignment_id: q.assignment_id,
          marked_for_review: nextFlag,
        }),
      });
      if (res.ok) {
        q.marked_for_review = nextFlag;
        renderQuestion();
      }
    } catch (_err) {}
  }

  function renderQuestion() {
    if (!questions.length) {
      return;
    }
    const q = questions[currentIdx];
    const denom = totalTargetQuestions || questions.length;
    qBadgeEl.textContent = "Question " + q.order_index + " of " + denom;
    qStemEl.textContent = q.question_text;
    saveStatusEl.textContent = q.selected_index !== null ? "Saved" : "";
    startViewingQuestion(q.assignment_id);

    if (openOverviewBtn) {
      openOverviewBtn.classList.toggle("hidden", !isStageOverviewMode());
    }
    if (markReviewBtn) {
      markReviewBtn.classList.toggle("hidden", !isStageOverviewMode());
      markReviewBtn.textContent = q.marked_for_review ? "Unmark Review" : "Mark for Review";
    }

    optionsListEl.innerHTML = "";
    const letters = ["A", "B", "C", "D"];
    q.options.forEach((optText, optIdx) => {
      const label = document.createElement("label");
      label.className = "option-card";
      if (q.selected_index === optIdx) {
        label.classList.add("is-selected");
      }

      const radio = document.createElement("input");
      radio.type = "radio";
      radio.name = "mcq_option";
      radio.value = String(optIdx);
      radio.checked = q.selected_index === optIdx;
      radio.addEventListener("change", function () {
        q.selected_index = optIdx;
        renderQuestion();
        renderNavigator();
        saveAnswer(q.assignment_id, optIdx);
      });

      const letterSpan = document.createElement("span");
      letterSpan.className = "option-letter";
      letterSpan.textContent = letters[optIdx];

      const textSpan = document.createElement("span");
      textSpan.className = "option-text";
      textSpan.textContent = optText;

      label.appendChild(radio);
      label.appendChild(letterSpan);
      label.appendChild(textSpan);
      optionsListEl.appendChild(label);
    });

    prevBtn.disabled = currentIdx === 0;
    const allStageUnlocked = isStageOverviewMode() || questions.length >= denom;
    nextBtn.textContent =
      currentIdx === questions.length - 1 && allStageUnlocked ? "Review Answers" : "Next";
    renderNavigator();
  }

  function showAllQuestionsView() {
    if (stageOverviewViewEl) stageOverviewViewEl.classList.add("hidden");
    questionViewEl.classList.add("hidden");
    reviewViewEl.classList.add("hidden");
    if (allQuestionsViewEl) allQuestionsViewEl.classList.remove("hidden");
  }

  function renderAllQuestionsPage() {
    if (!allQuestionsViewEl || !allQuestionsListEl) {
      renderQuestion();
      return;
    }
    flushViewTime();
    activeAssignmentId = null;
    activeFocusStart = null;
    showAllQuestionsView();

    const denom = totalTargetQuestions || questions.length;
    if (allQuestionsBadgeEl) {
      allQuestionsBadgeEl.textContent = "All " + questions.length + " Questions (of " + denom + ")";
    }

    const letters = ["A", "B", "C", "D"];
    allQuestionsListEl.innerHTML = "";
    questions.forEach((q, idx) => {
      const card = document.createElement("div");
      card.id = "mcq-card-" + q.assignment_id;
      card.className = "mcq-all-card";
      card.style.cssText =
        "border: 1px solid var(--color-border); border-radius: 10px; padding: 16px; background: #fff;";

      const meta = document.createElement("div");
      meta.className = "question-meta";
      meta.style.marginBottom = "10px";

      const badge = document.createElement("span");
      badge.className = "question-badge";
      badge.textContent = "Question " + q.order_index + " of " + denom;

      const rightControls = document.createElement("div");
      rightControls.style.cssText = "display: flex; align-items: center; gap: 10px;";

      const qStatusEl = document.createElement("span");
      qStatusEl.className = "save-status";
      qStatusEl.textContent = q.selected_index !== null ? "Saved" : "";

      const markBtn = document.createElement("button");
      markBtn.type = "button";
      markBtn.className = "btn btn-secondary";
      markBtn.style.cssText = "height: 28px; font-size: 12px;";
      markBtn.textContent = q.marked_for_review ? "Unmark Review" : "Mark for Review";
      markBtn.addEventListener("click", async function () {
        const nextFlag = !q.marked_for_review;
        try {
          const res = await fetch(`${apiPrefix}/mark-review`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            credentials: "same-origin",
            body: JSON.stringify({
              assignment_id: q.assignment_id,
              marked_for_review: nextFlag,
            }),
          });
          if (res.ok) {
            q.marked_for_review = nextFlag;
            markBtn.textContent = q.marked_for_review ? "Unmark Review" : "Mark for Review";
            renderNavigator();
          }
        } catch (_err) {}
      });

      rightControls.appendChild(markBtn);
      rightControls.appendChild(qStatusEl);
      meta.appendChild(badge);
      meta.appendChild(rightControls);

      const stem = document.createElement("h3");
      stem.className = "question-stem";
      stem.style.fontSize = "16px";
      stem.style.marginBottom = "12px";
      stem.textContent = q.question_text;

      const optsWrap = document.createElement("div");
      optsWrap.className = "options-list";
      optsWrap.setAttribute("role", "radiogroup");

      (q.options || []).forEach((optText, optIdx) => {
        const label = document.createElement("label");
        label.className = "option-card";
        if (q.selected_index === optIdx) {
          label.classList.add("is-selected");
        }

        const radio = document.createElement("input");
        radio.type = "radio";
        radio.name = "mcq_option_" + q.assignment_id;
        radio.value = String(optIdx);
        radio.checked = q.selected_index === optIdx;
        radio.addEventListener("change", async function () {
          currentIdx = idx;
          q.selected_index = optIdx;
          Array.from(optsWrap.querySelectorAll(".option-card")).forEach((el, i) => {
            el.classList.toggle("is-selected", i === optIdx);
          });
          qStatusEl.textContent = "Saving...";
          if (allSaveStatusEl) allSaveStatusEl.textContent = "Saving...";
          renderNavigator();
          const result = await _postAnswerWithRetry(q.assignment_id, optIdx, qStatusEl);
          if (result.expired) return;
          if (result.ok) {
            qStatusEl.textContent = "Saved";
            if (allSaveStatusEl) allSaveStatusEl.textContent = "Saved";
          } else {
            qStatusEl.textContent = "Not saved — retrying soon";
            if (allSaveStatusEl) allSaveStatusEl.textContent = "Some answers pending retry";
          }
        });

        const letterSpan = document.createElement("span");
        letterSpan.className = "option-letter";
        letterSpan.textContent = letters[optIdx] || String(optIdx + 1);

        const textSpan = document.createElement("span");
        textSpan.className = "option-text";
        textSpan.textContent = optText;

        label.appendChild(radio);
        label.appendChild(letterSpan);
        label.appendChild(textSpan);
        optsWrap.appendChild(label);
      });

      card.appendChild(meta);
      card.appendChild(stem);
      card.appendChild(optsWrap);
      allQuestionsListEl.appendChild(card);
    });

    renderNavigator();
  }

  function showQuestionView() {
    if (stageOverviewViewEl) stageOverviewViewEl.classList.add("hidden");
    if (allQuestionsViewEl) allQuestionsViewEl.classList.add("hidden");
    reviewViewEl.classList.add("hidden");
    questionViewEl.classList.remove("hidden");
  }

  function showReviewView() {
    flushViewTime();
    activeFocusStart = null;
    if (stageOverviewViewEl) stageOverviewViewEl.classList.add("hidden");
    if (allQuestionsViewEl) allQuestionsViewEl.classList.add("hidden");
    questionViewEl.classList.add("hidden");
    reviewViewEl.classList.remove("hidden");

    const answered = questions.filter((q) => q.selected_index !== null).length;
    const unanswered = questions.length - answered;
    const marked = questions.filter((q) => q.marked_for_review).length;
    reviewSummaryEl.textContent =
      "Answered: " + answered + " | Unanswered: " + unanswered + " | Marked for Review: " + marked + " | Stage Total: " + questions.length;

    reviewListEl.innerHTML = "";
    questions.forEach((q, idx) => {
      const row = document.createElement("div");
      row.className = "review-row";

      const label = document.createElement("span");
      label.textContent = "Question " + q.order_index + (q.marked_for_review ? " (Marked for Review)" : "");

      const status = document.createElement("span");
      status.className = q.selected_index !== null ? "review-answered" : "review-unanswered";
      status.textContent = q.selected_index !== null ? "Answered" : "Unanswered";

      const jumpBtn = document.createElement("button");
      jumpBtn.type = "button";
      jumpBtn.className = "btn btn-secondary";
      jumpBtn.style.height = "30px";
      jumpBtn.style.fontSize = "12px";
      jumpBtn.textContent = "Go";
      jumpBtn.addEventListener("click", function () {
        currentIdx = idx;
        if (isFixedAllVisibleMode()) {
          showAllQuestionsView();
          const target = document.getElementById("mcq-card-" + q.assignment_id);
          if (target) {
            target.scrollIntoView({ behavior: "smooth", block: "start" });
          }
          renderNavigator();
          return;
        }
        showQuestionView();
        renderQuestion();
      });

      row.appendChild(label);
      row.appendChild(status);
      row.appendChild(jumpBtn);
      reviewListEl.appendChild(row);
    });
  }

  let proctor = null;

  async function finalizeSubmission() {
    if (isSubmitting) {
      return;
    }
    isSubmitting = true;
    if (modalConfirmBtn) {
      modalConfirmBtn.disabled = true;
      modalConfirmBtn.textContent = "Submitting...";
    }
    // Quick best-effort sync of pending saves (capped at 3s so Confirm never freezes)
    if (_pendingSaves.size > 0) {
      if (saveStatusEl) saveStatusEl.textContent = "Syncing pending answers...";
      const entries = Array.from(_pendingSaves.entries());
      const syncPromise = Promise.all(
        entries.map(function ([aid, meta]) {
          const idxVal = typeof meta === "object" && meta !== null ? meta.selected_index : meta;
          return fetch(`${apiPrefix}/answer`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            credentials: "same-origin",
            body: JSON.stringify({ assignment_id: aid, selected_index: idxVal }),
          }).catch(function () {});
        })
      );
      await Promise.race([syncPromise, new Promise((r) => setTimeout(r, 3000))]);
      _pendingSaves.clear();
      _persistQueue();
    }
    flushViewTime();
    if (proctor) {
      proctor.markNavigating();
    }
    clearInterval(timerHandle);
    try {
      const res = await fetch(`${apiPrefix}/submit`, {
        method: "POST",
        credentials: "same-origin",
      });
      if (res.ok || res.status === 409) {
        const data = await res.json();
        window.location.href = data.next_url || (apiPrefix === "/api/aptitude" ? "/exam/theory" : "/exam/coding");
        return;
      }
    } catch (_err) {
      // Fallback redirect on timeout submission
    }
    window.location.href = apiPrefix === "/api/aptitude" ? "/exam/theory" : "/exam/coding";
  }

  async function lockCurrentStageOrSubmit() {
    if (isSubmitting) return;
    isSubmitting = true;
    flushViewTime();

    if (!isStageOverviewMode()) {
      isSubmitting = false;
      return finalizeSubmission();
    }

    try {
      const res = await fetch(`${apiPrefix}/lock-stage`, {
        method: "POST",
        credentials: "same-origin",
      });
      if (res.status === 403 || res.status === 409) {
        let nextUrl = apiPrefix === "/api/aptitude" ? "/exam/theory" : "/exam/coding";
        try {
          const errData = await res.json();
          if (errData && errData.code === "section_expired" && errData.next_url) nextUrl = errData.next_url;
        } catch (_e) {}
        if (proctor) proctor.markNavigating();
        window.location.href = nextUrl;
        return;
      }
      const data = await res.json();
      if (data.completed) {
        if (proctor) proctor.markNavigating();
        clearInterval(timerHandle);
        window.location.href = data.next_url || "/exam/coding";
        return;
      }
      submitModalEl.classList.add("hidden");
      await loadState(true);
    } catch (_err) {
      saveStatusEl.textContent = "Connection error locking stage";
    } finally {
      isSubmitting = false;
    }
  }

  function startTimer() {
    timerEl.textContent = formatTime(remainingSeconds);
    timerHandle = setInterval(function () {
      remainingSeconds -= 1;
      if (remainingSeconds <= 0) {
        timerEl.textContent = "00:00";
        finalizeSubmission();
        return;
      }
      timerEl.textContent = formatTime(remainingSeconds);
      if (remainingSeconds <= 120) {
        timerEl.classList.add("is-urgent");
      }
    }, 1000);
  }

  function setupProctoring() {
    if (!window.ExamProctor) {
      return;
    }
    const rootEl = document.getElementById("mcq-exam-root");
    const hideOnBlur = rootEl ? rootEl.getAttribute("data-hide-on-blur") !== "false" : true;
    const cooldownMs = rootEl ? parseInt(rootEl.getAttribute("data-warning-cooldown-ms") || "3000", 10) : 3000;
    const repeatThreshold = rootEl ? parseInt(rootEl.getAttribute("data-repeat-threshold") || "5", 10) : 5;

    proctor = window.ExamProctor.create({
      roundName: "mcq",
      getSection: function () {
        const q = questions[currentIdx];
        return q ? "question_" + q.order_index : "mcq";
      },
      isClockRunning: function () {
        return !isSubmitting && remainingSeconds > 0;
      },
      hideContentOnBlur: hideOnBlur,
      warningCooldownMs: cooldownMs,
      repeatThreshold: repeatThreshold,
    });
    if (proctor && questionAreaEl) {
      proctor.protectReadOnlyZone(questionAreaEl);
    }
  }

  window.addEventListener("blur", flushViewTime);
  window.addEventListener("focus", function () {
    if (activeAssignmentId !== null && !questionViewEl.classList.contains("hidden")) {
      activeFocusStart = Date.now();
    }
  });

  prevBtn.addEventListener("click", function () {
    if (currentIdx > 0) {
      currentIdx -= 1;
      renderQuestion();
    }
  });

  nextBtn.addEventListener("click", async function () {
    const denom = totalTargetQuestions || questions.length;
    if (currentIdx < questions.length - 1) {
      currentIdx += 1;
      renderQuestion();
      return;
    }
    if (!isStageOverviewMode() && questions.length < denom) {
      const currentQ = questions[currentIdx];
      if (currentQ && currentQ.selected_index === null) {
        saveStatusEl.textContent = "Select an option to unlock the next question.";
        return;
      }
      try {
        const stateRes = await fetch(`${apiPrefix}/state`, { credentials: "same-origin" });
        if (stateRes.ok) {
          const stateData = await stateRes.json();
          questions = stateData.questions || questions;
          totalTargetQuestions = stateData.total_questions || totalTargetQuestions;
          if (currentIdx < questions.length - 1) {
            currentIdx += 1;
            renderQuestion();
            return;
          }
        }
      } catch (_err) {
        saveStatusEl.textContent = "Connection error";
        return;
      }
      saveStatusEl.textContent = "Preparing next question...";
      return;
    }
    showReviewView();
  });

  if (openOverviewBtn) {
    openOverviewBtn.addEventListener("click", renderStageOverview);
  }
  if (startStageBtn) {
    startStageBtn.addEventListener("click", function () {
      currentIdx = 0;
      showQuestionView();
      renderQuestion();
    });
  }
  if (markReviewBtn) {
    markReviewBtn.addEventListener("click", toggleMarkForReview);
  }

  openReviewBtn.addEventListener("click", showReviewView);
  if (allReviewSubmitBtn) {
    allReviewSubmitBtn.addEventListener("click", showReviewView);
  }
  backToExamBtn.addEventListener("click", function () {
    if (isFixedAllVisibleMode()) {
      showAllQuestionsView();
      return;
    }
    showQuestionView();
  });

  confirmSubmitBtn.addEventListener("click", function () {
    if (proctor) proctor.markUiAction("open_submit_modal");
    const unanswered = questions.filter((q) => q.selected_index === null).length;
    const isIntermediate = examMode === "multistage_adaptive" && currentStage < totalStages;
    if (modalTitleEl) {
      modalTitleEl.textContent = isIntermediate
        ? "Confirm Lock Stage " + currentStage
        : "Confirm Round 1 Submission";
    }
    modalBodyEl.textContent =
      (unanswered > 0 ? "You still have " + unanswered + " unanswered question(s). " : "") +
      (isIntermediate
        ? "Once you lock Stage " + currentStage + ", you cannot return to these questions."
        : "Once submitted, you cannot return to or modify your MCQ answers.");
    submitModalEl.classList.remove("hidden");
  });

  modalCancelBtn.addEventListener("click", function () {
    if (proctor) proctor.markUiAction("cancel_submit_modal");
    submitModalEl.classList.add("hidden");
  });

  modalConfirmBtn.addEventListener("click", function () {
    lockCurrentStageOrSubmit();
  });

  async function loadState(fromStageTransition) {
    const res = await fetch(`${apiPrefix}/state`, { credentials: "same-origin" });
    if (res.status === 403 || res.status === 409) {
      let nextUrl = apiPrefix === "/api/aptitude" ? "/exam/theory" : "/exam/coding";
      try {
        const errData = await res.json();
        if (errData && errData.code === "section_expired" && errData.next_url) nextUrl = errData.next_url;
      } catch (_e) {}
      if (proctor) proctor.markNavigating();
      window.location.href = nextUrl;
      return false;
    }
    if (!res.ok) {
      window.location.href = "/";
      return false;
    }
    const data = await res.json();
    questions = data.questions || [];
    totalTargetQuestions = data.total_questions || questions.length;
    examMode = data.exam_mode || "multistage_adaptive";
    currentStage = data.current_stage || 1;
    totalStages = data.total_stages || 1;
    remainingSeconds = data.remaining_seconds || 0;
    currentIdx = 0;

    if (remainingSeconds <= 0) {
      await finalizeSubmission();
      return false;
    }
    if (isFixedAllVisibleMode()) {
      renderAllQuestionsPage();
    } else if (isStageOverviewMode()) {
      renderStageOverview();
    } else {
      renderQuestion();
    }
    if (!fromStageTransition) {
      startTimer();
      setupProctoring();
    }
    return true;
  }

  async function init() {
    try {
      await loadState(false);
    } catch (_err) {
      qStemEl.textContent = "Unable to load exam questions. Please refresh.";
    }
  }

  init();
})();
