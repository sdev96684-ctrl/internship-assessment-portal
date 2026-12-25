/**
 * Client-side interactions for onboarding forms:
 * 1. Tech stack tag input (add/remove tags, sync to hidden JSON field).
 * 2. Resume file dropzone preview.
 */

(function () {
  "use strict";

  function initTagInput() {
    const container = document.getElementById("tag-input-container");
    const textInput = document.getElementById("tag-text-input");
    const hiddenInput = document.getElementById("tech_stack_hidden");
    const addBtn = document.getElementById("tag-add-btn");

    if (!container || !textInput || !hiddenInput) {
      return;
    }

    let tags = [];
    try {
      const initial = JSON.parse(hiddenInput.value || "[]");
      if (Array.isArray(initial)) {
        tags = initial.map((t) => String(t).trim()).filter(Boolean);
      }
    } catch (_err) {
      tags = [];
    }

    function syncHidden() {
      hiddenInput.value = JSON.stringify(tags);
    }

    function renderTags() {
      const existingChips = container.querySelectorAll(".tag-chip");
      existingChips.forEach((chip) => chip.remove());

      tags.forEach((tag, index) => {
        const chip = document.createElement("span");
        chip.className = "tag-chip";

        const label = document.createElement("span");
        label.textContent = tag;

        const removeBtn = document.createElement("button");
        removeBtn.type = "button";
        removeBtn.className = "tag-remove-btn";
        removeBtn.setAttribute("aria-label", "Remove " + tag);
        removeBtn.textContent = "x";
        removeBtn.addEventListener("click", function () {
          tags.splice(index, 1);
          syncHidden();
          renderTags();
        });

        chip.appendChild(label);
        chip.appendChild(removeBtn);
        container.insertBefore(chip, textInput);
      });

      syncHidden();
    }

    function addTagFromInput() {
      const raw = textInput.value.replace(/,/g, "").trim();
      if (!raw) {
        return;
      }
      const exists = tags.some((t) => t.toLowerCase() === raw.toLowerCase());
      if (!exists && tags.length < 25) {
        tags.push(raw.slice(0, 50));
        renderTags();
      }
      textInput.value = "";
    }

    textInput.addEventListener("keydown", function (event) {
      if (event.key === "Enter" || event.key === ",") {
        event.preventDefault();
        addTagFromInput();
      } else if (event.key === "Backspace" && textInput.value === "" && tags.length > 0) {
        tags.pop();
        renderTags();
      }
    });

    textInput.addEventListener("blur", function () {
      addTagFromInput();
    });

    if (addBtn) {
      addBtn.addEventListener("click", function () {
        addTagFromInput();
        textInput.focus();
      });
    }

    renderTags();
  }

  function initResumeDropzone() {
    const dropzone = document.getElementById("resume-dropzone");
    const fileInput = document.getElementById("resume_file");
    const fileLabel = document.getElementById("resume-selected-name");
    const browseBtn = document.getElementById("resume-browse-btn");

    if (!dropzone || !fileInput || !fileLabel) {
      return;
    }

    function updateSelectedFileName(files) {
      if (files && files.length > 0) {
        const file = files[0];
        const sizeMb = (file.size / (1024 * 1024)).toFixed(2);
        fileLabel.textContent = file.name + " (" + sizeMb + " MB)";
      } else {
        fileLabel.textContent = "No file selected.";
      }
    }

    if (browseBtn) {
      browseBtn.addEventListener("click", function () {
        fileInput.click();
      });
    }

    fileInput.addEventListener("change", function () {
      updateSelectedFileName(fileInput.files);
    });

    dropzone.addEventListener("dragover", function (event) {
      event.preventDefault();
      dropzone.classList.add("is-dragover");
    });

    dropzone.addEventListener("dragleave", function () {
      dropzone.classList.remove("is-dragover");
    });

    dropzone.addEventListener("drop", function (event) {
      event.preventDefault();
      dropzone.classList.remove("is-dragover");
      if (event.dataTransfer && event.dataTransfer.files.length > 0) {
        fileInput.files = event.dataTransfer.files;
        updateSelectedFileName(fileInput.files);
      }
    });
  }

  function initPrepStatusPolling() {
    const banner = document.getElementById("prep-status-banner");
    const statusText = document.getElementById("prep-status-text");
    const progressBar = document.getElementById("prep-progress-bar");
    if (!banner || !statusText) {
      return;
    }

    let examStatus = banner.getAttribute("data-exam-status") || "";
    if (examStatus === "READY" || examStatus === "MCQ_IN_PROGRESS") {
      return;
    }

    let pollDelayMs = 1000;
    let stopped = false;
    let timer = null;

    async function pollStatus() {
      if (stopped) return;
      try {
        const res = await fetch("/api/candidate/status", { credentials: "same-origin" });
        if (!res.ok) {
          stopped = true;
          return;
        }
        const data = await res.json();
        examStatus = data.exam_status || "";
        banner.setAttribute("data-resume-status", data.resume_status || "");
        banner.setAttribute("data-exam-status", examStatus);

        if (data.stage_label) {
          statusText.textContent = data.stage_label;
        }
        if (progressBar && typeof data.progress_percent === "number") {
          progressBar.style.width = data.progress_percent + "%";
        }

        if (examStatus === "READY" || examStatus === "MCQ_IN_PROGRESS") {
          banner.dataset.examStatus = examStatus;
          banner.dataset.resumeStatus = data.resume_status || banner.dataset.resumeStatus;
          statusText.textContent = "Exam questions are generated and ready. You may start Round 1 when ready.";
          if (progressBar) {
            progressBar.style.width = "100%";
          }
          const pulseDot = banner.querySelector(".status-pulse");
          if (pulseDot) {
            pulseDot.classList.add("is-ready");
          }
          const startBtn = document.getElementById("start-exam-btn");
          const consentCb = document.getElementById("monitoring-consent-checkbox");
          const waitHint = document.getElementById("monitoring-wait-hint");
          if (consentCb) {
            consentCb.disabled = false;
          }
          if (waitHint) {
            waitHint.style.display = "none";
          }
          if (startBtn) {
            startBtn.disabled = consentCb ? !consentCb.checked : false;
          }
          stopped = true;
          return;
        }
      } catch (_err) {
        stopped = true;
        return;
      }
      pollDelayMs = Math.min(3000, pollDelayMs + 500);
      timer = setTimeout(pollStatus, pollDelayMs);
    }

    timer = setTimeout(pollStatus, pollDelayMs);
  }

  document.addEventListener("DOMContentLoaded", function () {
    initTagInput();
    initResumeDropzone();
    initPrepStatusPolling();
  });
})();
