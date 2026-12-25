/**
 * Round 2 Coding Assessment Controller:
 * - Loads CodeMirror 6 (dark theme) with graceful textarea fallback
 * - Enforces server-synced 40-minute countdown timer
 * - Run button executes visible sample cases only
 * - Submit button evaluates hidden cases on server and shows only "Submitted"
 * - Logs tab-switch / window-blur proctoring events
 */

let problems = [];
let currentIdx = 0;
let remainingSeconds = 0;
let timerHandle = null;
let editorView = null;
let isFinishing = false;
let proctor = null;
let internalClipboard = "";
let internalCopyValid = false;
const problemOpenedAt = {};
let idleSnapshotTimer = null;
let lastEditAt = 0;
let lastDocLen = 0;
let suppressDocChange = false;
const codingRootEl = document.getElementById("coding-exam-root");
const snapshotIdleMs = (codingRootEl ? Number(codingRootEl.dataset.idleSeconds || 10) : 10) * 1000;
const largeInsertThreshold = codingRootEl ? Number(codingRootEl.dataset.largeInsertChars || 150) : 150;

const _pendingCodeSaves = new Map();
const _codeQueueKey = "portal_coding_unsaved";
let _codeSeq = 0;

function _persistCodeQueue() {
  try {
    const obj = {};
    _pendingCodeSaves.forEach((v, k) => { obj[String(k)] = v; });
    if (Object.keys(obj).length) localStorage.setItem(_codeQueueKey, JSON.stringify(obj));
    else localStorage.removeItem(_codeQueueKey);
  } catch (_e) {}
}

window.addEventListener("beforeunload", function (ev) {
  if (_pendingCodeSaves.size > 0 && !isFinishing) {
    ev.preventDefault();
    ev.returnValue = "You have unsaved code snapshots that are still retrying.";
  }
});

async function sendCodeSnapshot(trigger, isLargeInsert) {
  const prob = problems[currentIdx];
  if (!prob || isFinishing) return;
  const code = getEditorCode();
  const openedAt = problemOpenedAt[prob.assignment_id] || Date.now();
  const secondsSinceOpen = Math.max(0, Math.round((Date.now() - openedAt) / 1000));
  _codeSeq += 1;
  const payload = {
    assignment_id: prob.assignment_id,
    code: code,
    trigger: trigger,
    seconds_since_open: secondsSinceOpen,
    large_insert: Boolean(isLargeInsert),
  };
  _pendingCodeSaves.set(prob.assignment_id, { code: code, seq: _codeSeq, trigger: trigger });
  _persistCodeQueue();
  const delays = [0, 400, 1200, 2500];
  for (let attempt = 0; attempt < delays.length; attempt++) {
    if (delays[attempt] > 0) {
      await new Promise((r) => setTimeout(r, delays[attempt]));
    }
    try {
      const res = await fetch("/api/coding/snapshot", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify(payload),
        keepalive: true,
      });
      if (res.status === 409) {
        _pendingCodeSaves.delete(prob.assignment_id);
        _persistCodeQueue();
        return;
      }
      if (res.status === 429) {
        const ra = parseInt(res.headers.get("Retry-After") || "1", 10);
        await new Promise((r) => setTimeout(r, Math.min(4000, Math.max(1, ra) * 1000)));
        continue;
      }
      if (res.ok) {
        _pendingCodeSaves.delete(prob.assignment_id);
        _persistCodeQueue();
        return;
      }
    } catch (_err) {
      // Retry transient network error
    }
  }
}

function onEditorDocChanged(newLen) {
  if (suppressDocChange) return;
  const now = Date.now();
  const delta = newLen - lastDocLen;
  const withinOneSec = lastEditAt > 0 && (now - lastEditAt) <= 1000;
  lastEditAt = now;
  lastDocLen = newLen;

  if (delta > largeInsertThreshold && (withinOneSec || delta > largeInsertThreshold)) {
    if (idleSnapshotTimer) {
      clearTimeout(idleSnapshotTimer);
      idleSnapshotTimer = null;
    }
    sendCodeSnapshot("large_insert", true);
    return;
  }

  if (idleSnapshotTimer) {
    clearTimeout(idleSnapshotTimer);
  }
  idleSnapshotTimer = setTimeout(function () {
    idleSnapshotTimer = null;
    sendCodeSnapshot("idle", false);
  }, snapshotIdleMs);
}

const tabsEl = document.getElementById("problem-tabs");
const progressEl = document.getElementById("coding-progress-text");
const timerEl = document.getElementById("coding-timer");
const titleEl = document.getElementById("prob-title");
const stmtEl = document.getElementById("prob-statement");
const inFmtEl = document.getElementById("prob-input-format");
const outFmtEl = document.getElementById("prob-output-format");
const constraintsEl = document.getElementById("prob-constraints");
const samplesEl = document.getElementById("prob-samples");
const limitsBadgeEl = document.getElementById("prob-limits-badge");
const submitStatusEl = document.getElementById("submit-status-text");
const editorMountEl = document.getElementById("code-editor-mount");
const editorFallbackEl = document.getElementById("code-editor-fallback");
const runBtn = document.getElementById("run-code-btn");
const submitBtn = document.getElementById("submit-code-btn");
const prevProbBtn = document.getElementById("prev-prob-btn");
const nextProbBtn = document.getElementById("next-prob-btn");
const outputBodyEl = document.getElementById("output-body");
const finishBtn = document.getElementById("finish-coding-btn");
const finishModalEl = document.getElementById("finish-modal");
const finishCancelBtn = document.getElementById("finish-cancel-btn");
const finishConfirmBtn = document.getElementById("finish-confirm-btn");
const statementPanelEl = document.getElementById("problem-statement-panel");
const overviewPanelEl = document.getElementById("coding-overview-panel");
const overviewListEl = document.getElementById("coding-overview-list");
const workspacePanelEl = document.getElementById("coding-workspace-panel");
const backToListBtn = document.getElementById("back-to-list-btn");

function formatTime(totalSec) {
  const mins = Math.floor(totalSec / 60);
  const secs = totalSec % 60;
  return String(mins).padStart(2, "0") + ":" + String(secs).padStart(2, "0");
}

function getEditorCode() {
  if (editorView) {
    return editorView.state.doc.toString();
  }
  return editorFallbackEl.value;
}

function setEditorCode(code) {
  suppressDocChange = true;
  if (editorView) {
    editorView.dispatch({
      changes: { from: 0, to: editorView.state.doc.length, insert: code },
    });
  } else {
    editorFallbackEl.value = code;
  }
  lastDocLen = (code || "").length;
  lastEditAt = 0;
  suppressDocChange = false;
}

async function initCodeEditor(initialCode) {
  function attachFallbackClipboardHandlers() {
    editorFallbackEl.addEventListener("copy", function (event) {
      event.preventDefault();
      const start = editorFallbackEl.selectionStart || 0;
      const end = editorFallbackEl.selectionEnd || 0;
      const selected = editorFallbackEl.value.slice(start, end);
      if (selected) {
        internalClipboard = selected;
        internalCopyValid = true;
      }
    });
    editorFallbackEl.addEventListener("cut", function (event) {
      event.preventDefault();
      const start = editorFallbackEl.selectionStart || 0;
      const end = editorFallbackEl.selectionEnd || 0;
      const val = editorFallbackEl.value;
      const selected = val.slice(start, end);
      if (selected) {
        internalClipboard = selected;
        internalCopyValid = true;
        editorFallbackEl.value = val.slice(0, start) + val.slice(end);
        editorFallbackEl.selectionStart = start;
        editorFallbackEl.selectionEnd = start;
      }
    });
    editorFallbackEl.addEventListener("paste", function (event) {
      event.preventDefault();
      if (internalCopyValid && internalClipboard !== "") {
        const start = editorFallbackEl.selectionStart || 0;
        const end = editorFallbackEl.selectionEnd || 0;
        const val = editorFallbackEl.value;
        editorFallbackEl.value = val.slice(0, start) + internalClipboard + val.slice(end);
        const pos = start + internalClipboard.length;
        editorFallbackEl.selectionStart = pos;
        editorFallbackEl.selectionEnd = pos;
      } else if (proctor) {
        proctor.recordViolation("paste_blocked", "Paste");
      }
    });
    editorFallbackEl.addEventListener("input", function () {
      onEditorDocChanged(editorFallbackEl.value.length);
    });
  }

  try {
    const [{ EditorView, basicSetup }, { python }, { oneDark }] = await Promise.all([
      import("https://esm.sh/codemirror@6.0.1"),
      import("https://esm.sh/@codemirror/lang-python@6.1.6"),
      import("https://esm.sh/@codemirror/theme-one-dark@6.1.2"),
    ]);

    const cmSnapshotListener = EditorView.updateListener.of(function (update) {
      if (update.docChanged) {
        onEditorDocChanged(update.state.doc.length);
      }
    });

    const cmClipboardHandlers = EditorView.domEventHandlers({
      copy(event, view) {
        event.preventDefault();
        const sel = view.state.selection.main;
        const text = view.state.sliceDoc(sel.from, sel.to);
        if (text) {
          internalClipboard = text;
          internalCopyValid = true;
        }
        return true;
      },
      cut(event, view) {
        event.preventDefault();
        const sel = view.state.selection.main;
        const text = view.state.sliceDoc(sel.from, sel.to);
        if (text) {
          internalClipboard = text;
          internalCopyValid = true;
          view.dispatch({ changes: { from: sel.from, to: sel.to, insert: "" } });
        }
        return true;
      },
      paste(event, view) {
        event.preventDefault();
        if (internalCopyValid && internalClipboard !== "") {
          const sel = view.state.selection.main;
          view.dispatch({ changes: { from: sel.from, to: sel.to, insert: internalClipboard } });
        } else if (proctor) {
          proctor.recordViolation("paste_blocked", "Paste");
        }
        return true;
      },
    });

    editorView = new EditorView({
      doc: initialCode,
      extensions: [basicSetup, python(), oneDark, cmClipboardHandlers, cmSnapshotListener],
      parent: editorMountEl,
    });
  } catch (_err) {
    editorMountEl.classList.add("hidden");
    editorFallbackEl.classList.remove("hidden");
    editorFallbackEl.value = initialCode;
  }
  attachFallbackClipboardHandlers();
}

function computeProblemStatus(prob) {
  if (prob.is_submitted) {
    return "submitted";
  }
  const currentCode = (prob.submitted_code || "").trim();
  const starter = (prob.starter_code || "").trim();
  if (currentCode && currentCode !== starter) {
    return "in_progress";
  }
  return prob.status || "not_started";
}

function getStatusLabel(status) {
  if (status === "submitted") return "Submitted";
  if (status === "in_progress") return "In Progress";
  return "Not Started";
}

function renderOverview() {
  if (!overviewListEl) return;
  overviewListEl.innerHTML = "";
  problems.forEach((prob, idx) => {
    const status = computeProblemStatus(prob);
    prob.status = status;

    const row = document.createElement("div");
    row.style.cssText =
      "display:flex;justify-content:space-between;align-items:center;gap:16px;padding:14px 16px;border:1px solid #dce3ee;border-radius:8px;background:#f8fafc;flex-wrap:wrap;";

    const info = document.createElement("div");
    info.style.cssText = "flex:1;min-width:240px;";

    const heading = document.createElement("div");
    heading.style.cssText = "font-weight:600;color:#0f2744;font-size:1rem;margin-bottom:4px;";
    heading.textContent = "Problem " + prob.order_index + ": " + prob.title;

    const summary = document.createElement("div");
    summary.style.cssText = "color:#475569;font-size:0.9rem;";
    summary.textContent = prob.summary || "";

    info.appendChild(heading);
    info.appendChild(summary);

    const actions = document.createElement("div");
    actions.style.cssText = "display:flex;align-items:center;gap:10px;";

    const badge = document.createElement("span");
    badge.className = "question-badge";
    badge.textContent = getStatusLabel(status);
    if (status === "submitted") {
      badge.style.background = "#dcfce7";
      badge.style.color = "#166534";
    } else if (status === "in_progress") {
      badge.style.background = "#fef3c7";
      badge.style.color = "#92400e";
    }

    const openBtn = document.createElement("button");
    openBtn.type = "button";
    openBtn.className = "btn btn-primary";
    openBtn.textContent = status === "not_started" ? "Open Problem" : "Continue";
    openBtn.addEventListener("click", function () {
      openProblem(idx);
    });

    actions.appendChild(badge);
    actions.appendChild(openBtn);
    row.appendChild(info);
    row.appendChild(actions);
    overviewListEl.appendChild(row);
  });
}

function showOverview() {
  if (problems[currentIdx] && workspacePanelEl && !workspacePanelEl.classList.contains("hidden")) {
    problems[currentIdx].submitted_code = getEditorCode();
    problems[currentIdx].status = computeProblemStatus(problems[currentIdx]);
    sendCodeSnapshot("switch_problem", false);
  }
  renderTabs();
  renderOverview();
  if (overviewPanelEl) overviewPanelEl.classList.remove("hidden");
  if (workspacePanelEl) workspacePanelEl.classList.add("hidden");
}

function openProblem(idx) {
  if (problems[currentIdx] && workspacePanelEl && !workspacePanelEl.classList.contains("hidden")) {
    problems[currentIdx].submitted_code = getEditorCode();
    problems[currentIdx].status = computeProblemStatus(problems[currentIdx]);
    sendCodeSnapshot("switch_problem", false);
  }
  currentIdx = idx;
  if (problems[currentIdx] && !problemOpenedAt[problems[currentIdx].assignment_id]) {
    problemOpenedAt[problems[currentIdx].assignment_id] = Date.now();
  }
  if (overviewPanelEl) overviewPanelEl.classList.add("hidden");
  if (workspacePanelEl) workspacePanelEl.classList.remove("hidden");
  renderProblem();
}

function renderTabs() {
  tabsEl.innerHTML = "";
  const overviewBtn = document.createElement("button");
  overviewBtn.type = "button";
  overviewBtn.className = "problem-tab";
  if (overviewPanelEl && !overviewPanelEl.classList.contains("hidden")) {
    overviewBtn.classList.add("is-active");
  }
  overviewBtn.textContent = "Overview";
  overviewBtn.addEventListener("click", showOverview);
  tabsEl.appendChild(overviewBtn);

  let submittedCount = 0;
  problems.forEach((prob, idx) => {
    if (prob.is_submitted) {
      submittedCount += 1;
    }
    const status = computeProblemStatus(prob);
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "problem-tab";
    if (workspacePanelEl && !workspacePanelEl.classList.contains("hidden") && idx === currentIdx) {
      btn.classList.add("is-active");
    }
    btn.textContent =
      "Problem " +
      prob.order_index +
      (status === "submitted" ? " (Submitted)" : status === "in_progress" ? " (In Progress)" : "");
    btn.addEventListener("click", function () {
      openProblem(idx);
    });
    tabsEl.appendChild(btn);
  });
  progressEl.textContent = submittedCount + " of " + problems.length + " submitted";
}

function renderProblem() {
  const prob = problems[currentIdx];
  if (!prob) {
    return;
  }
  titleEl.textContent = prob.order_index + ". " + prob.title;
  stmtEl.textContent = prob.statement;
  inFmtEl.textContent = prob.input_format;
  outFmtEl.textContent = prob.output_format;
  constraintsEl.textContent = prob.constraints;
  const langLabel = prob.problem_type === "sql" ? "SQL (In-Memory SQLite)" : "Python 3";
  limitsBadgeEl.textContent =
    langLabel + " | Time: " + prob.time_limit_seconds + "s | Mem: " + prob.memory_limit_mb + " MB";
  submitStatusEl.textContent = prob.is_submitted ? "Submitted" : "";

  samplesEl.innerHTML = "";
  prob.sample_cases.forEach((sc, idx) => {
    const box = document.createElement("div");
    box.className = "sample-case-box";

    const label = document.createElement("div");
    label.className = "sample-case-label";
    label.textContent = "Sample " + (idx + 1);

    const preIn = document.createElement("pre");
    preIn.className = "problem-pre";
    preIn.textContent = "Input:\n" + sc.input;

    const preOut = document.createElement("pre");
    preOut.className = "problem-pre";
    preOut.textContent = "Expected Output:\n" + sc.output;

    box.appendChild(label);
    box.appendChild(preIn);
    box.appendChild(preOut);
    samplesEl.appendChild(box);
  });

  setEditorCode(prob.submitted_code || prob.starter_code);
  outputBodyEl.textContent = 'Click "Run Sample Cases" to test your code against visible examples.';
  if (backToListBtn) {
  backToListBtn.addEventListener("click", showOverview);
}
if (prevProbBtn) {
    prevProbBtn.disabled = currentIdx === 0;
  }
  if (nextProbBtn) {
    nextProbBtn.disabled = currentIdx >= problems.length - 1;
  }
  renderTabs();
}

async function runSampleCases() {
  const prob = problems[currentIdx];
  const code = getEditorCode();
  prob.submitted_code = code;

  runBtn.disabled = true;
  outputBodyEl.textContent = "Executing sample test cases in sandbox...";

  try {
    const res = await fetch("/api/coding/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ assignment_id: prob.assignment_id, code }),
    });
    if (res.status === 403 || res.status === 409) {
      let nextUrl = "/complete";
      try {
        const errData = await res.json();
        if (errData && errData.code === "section_expired" && errData.next_url) nextUrl = errData.next_url;
      } catch (_e) {}
      if (proctor) proctor.markNavigating();
      window.location.href = nextUrl;
      return;
    }
    const data = await res.json();
    outputBodyEl.innerHTML = "";

    (data.results || []).forEach((item) => {
      const row = document.createElement("div");
      row.className = "sample-result-item";

      const head = document.createElement("div");
      head.className = item.passed ? "result-pass" : "result-fail";
      head.textContent =
        "Sample Case " + item.case_index + ": " + (item.passed ? "Passed" : "Failed");
      row.appendChild(head);

      const outPre = document.createElement("pre");
      outPre.className = "problem-pre";
      outPre.textContent =
        "Expected: " +
        item.expected_output +
        "\nActual:   " +
        (item.actual_output || "(empty)") +
        (item.error ? "\nError:    " + item.error : "");
      row.appendChild(outPre);

      outputBodyEl.appendChild(row);
    });
  } catch (_err) {
    outputBodyEl.textContent = "Unable to run code right now.";
  } finally {
    runBtn.disabled = false;
  }
}

async function submitProblem() {
  const prob = problems[currentIdx];
  const code = getEditorCode();
  prob.submitted_code = code;

  submitBtn.disabled = true;
  submitStatusEl.textContent = "Submitting...";

  try {
    const res = await fetch("/api/coding/submit-problem", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ assignment_id: prob.assignment_id, code }),
    });
    if (res.status === 403 || res.status === 409) {
      let nextUrl = "/complete";
      try {
        const errData = await res.json();
        if (errData && errData.code === "section_expired" && errData.next_url) nextUrl = errData.next_url;
      } catch (_e) {}
      if (proctor) proctor.markNavigating();
      window.location.href = nextUrl;
      return;
    }
    const data = await res.json();
    prob.is_submitted = true;
    submitStatusEl.textContent = data.status || "Submitted";
    renderTabs();

    // Automatically advance to the next problem after submitting if more remain.
    if (currentIdx < problems.length - 1) {
      setTimeout(function () {
        currentIdx += 1;
        renderProblem();
      }, 650);
    }
  } catch (_err) {
    submitStatusEl.textContent = "Submission error";
  } finally {
    submitBtn.disabled = false;
  }
}

async function finishAssessment() {
  if (isFinishing) {
    return;
  }
  isFinishing = true;
  if (proctor) {
    proctor.markNavigating();
  }
  clearInterval(timerHandle);
  try {
    const res = await fetch("/api/coding/finish", {
      method: "POST",
      credentials: "same-origin",
    });
    const data = await res.json();
    window.location.href = data.next_url || "/complete";
  } catch (_err) {
    window.location.href = "/complete";
  }
}

function startTimer() {
  timerEl.textContent = formatTime(remainingSeconds);
  timerHandle = setInterval(function () {
    remainingSeconds = Math.max(0, remainingSeconds - 1);
    timerEl.textContent = formatTime(remainingSeconds);
    if (remainingSeconds <= 120) {
      timerEl.classList.add("is-urgent");
    }
    if (remainingSeconds <= 0) {
      finishAssessment();
    }
  }, 1000);
}

function logProctorEvent(eventType) {
  if (proctor) {
    proctor.sendEvent(eventType);
  }
}

function initProctoring() {
  const rootEl = document.getElementById("coding-exam-root");
  if (window.ExamProctor) {
    proctor = window.ExamProctor.create({
      roundName: "coding",
      getSection: function () {
        if (overviewPanelEl && !overviewPanelEl.classList.contains("hidden")) {
          return "overview";
        }
        return "problem_" + (currentIdx + 1);
      },
      isClockRunning: function () {
        return !isFinishing && remainingSeconds > 0;
      },
      hideContentOnBlur: rootEl ? rootEl.dataset.hideOnBlur !== "false" : true,
      warningCooldownMs: rootEl ? Number(rootEl.dataset.warningCooldownMs || 3000) : 3000,
      repeatThreshold: rootEl ? Number(rootEl.dataset.repeatThreshold || 5) : 5,
      onBlurClearClipboard: function () {
        internalCopyValid = false;
        internalClipboard = "";
      },
    });
    if (statementPanelEl) {
      proctor.protectReadOnlyZone(statementPanelEl);
      statementPanelEl.addEventListener("paste", function (event) {
        event.preventDefault();
        proctor.recordViolation("paste_blocked", "paste");
      });
    }
    if (overviewPanelEl) {
      proctor.protectReadOnlyZone(overviewPanelEl);
    }
  }
}

async function init() {
  try {
    const res = await fetch("/api/coding/state", { credentials: "same-origin" });
    if (res.status === 403 || res.status === 409) {
      let nextUrl = "/complete";
      try {
        const errData = await res.json();
        if (errData && errData.code === "section_expired" && errData.next_url) nextUrl = errData.next_url;
      } catch (_e) {}
      if (proctor) proctor.markNavigating();
      window.location.href = nextUrl;
      return;
    }
    const data = await res.json();
    problems = data.problems || [];
    remainingSeconds = data.remaining_seconds || 0;
    const starter = problems.length ? problems[0].submitted_code || problems[0].starter_code : "";
    await initCodeEditor(starter);
    showOverview();
    startTimer();
    initProctoring();
  } catch (_err) {
    titleEl.textContent = "Unable to load coding problems.";
  }
}

runBtn.addEventListener("click", function () {
  if (proctor) proctor.markUiAction("run_sample_cases");
  runSampleCases();
});
submitBtn.addEventListener("click", function () {
  if (proctor) proctor.markUiAction("submit_problem");
  submitProblem();
});
if (backToListBtn) {
  backToListBtn.addEventListener("click", showOverview);
}
if (prevProbBtn) {
  prevProbBtn.addEventListener("click", function () {
    if (currentIdx > 0) {
      problems[currentIdx].submitted_code = getEditorCode();
      currentIdx -= 1;
      renderProblem();
    }
  });
}
if (nextProbBtn) {
  nextProbBtn.addEventListener("click", function () {
    if (currentIdx < problems.length - 1) {
      problems[currentIdx].submitted_code = getEditorCode();
      currentIdx += 1;
      renderProblem();
    }
  });
}
finishBtn.addEventListener("click", function () {
  finishModalEl.classList.remove("hidden");
});
finishCancelBtn.addEventListener("click", function () {
  finishModalEl.classList.add("hidden");
});
finishConfirmBtn.addEventListener("click", finishAssessment);

document.addEventListener("DOMContentLoaded", init);
