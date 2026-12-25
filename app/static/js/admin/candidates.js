(function () {
  "use strict";

  const table = document.getElementById("candidates-table");
  const selectAll = document.getElementById("candidates-select-all");
  const bulkBar = document.getElementById("candidates-bulk-bar");
  const bulkCount = document.getElementById("candidates-bulk-count");
  const modal = document.getElementById("candidates-bulk-modal");
  const modalTitle = document.getElementById("bulk-modal-title");
  const modalDesc = document.getElementById("bulk-modal-desc");
  const bulkForm = document.getElementById("candidates-bulk-form");
  const bulkActionInput = document.getElementById("bulk-form-action");
  const bulkIdsContainer = document.getElementById("bulk-form-ids");
  const bulkReasonWrap = document.getElementById("bulk-reason-wrap");
  const modalCancel = document.getElementById("bulk-modal-cancel");

  function getSelectedIds() {
    if (!table) return [];
    return Array.from(table.querySelectorAll(".cand-row-check:checked")).map((cb) => cb.value);
  }

  function syncBulkBar() {
    const ids = getSelectedIds();
    if (!bulkBar || !bulkCount) return;
    bulkBar.hidden = ids.length === 0;
    bulkCount.textContent = ids.length + " selected";
  }

  if (selectAll && table) {
    selectAll.addEventListener("change", function () {
      table.querySelectorAll(".cand-row-check").forEach((cb) => {
        cb.checked = selectAll.checked;
      });
      syncBulkBar();
    });
  }

  if (table) {
    table.addEventListener("change", function (e) {
      if (e.target && e.target.classList.contains("cand-row-check")) {
        syncBulkBar();
      }
    });

    table.addEventListener("click", function (e) {
      if (e.target.closest("a, button, input, label")) return;
      const row = e.target.closest("tr.clickable-row");
      if (row && row.dataset.href) {
        window.location.href = row.dataset.href;
      }
    });
  }

  function populateHiddenIds(ids) {
    if (!bulkIdsContainer) return;
    bulkIdsContainer.innerHTML = "";
    ids.forEach((id) => {
      const inp = document.createElement("input");
      inp.type = "hidden";
      inp.name = "candidate_ids";
      inp.value = id;
      bulkIdsContainer.appendChild(inp);
    });
  }

  function closeModal() {
    if (modal) modal.hidden = true;
  }

  if (modalCancel) {
    modalCancel.addEventListener("click", closeModal);
  }
  if (modal) {
    modal.addEventListener("click", function (e) {
      if (e.target === modal) closeModal();
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && !modal.hidden) closeModal();
    });
  }

  document.querySelectorAll("[data-bulk-action]").forEach((btn) => {
    btn.addEventListener("click", function () {
      const ids = getSelectedIds();
      if (!ids.length) return;
      const action = btn.dataset.bulkAction;
      populateHiddenIds(ids);
      if (bulkActionInput) bulkActionInput.value = action;

      if (action === "export_csv") {
        if (bulkForm) bulkForm.submit();
        return;
      }

      const labelMap = {
        shortlist: "Shortlist",
        hold: "Put On Hold",
        reject: "Reject",
      };
      if (modalTitle) modalTitle.textContent = (labelMap[action] || "Update") + " Selected Candidates";
      if (modalDesc) modalDesc.textContent = "Apply this decision to " + ids.length + " selected candidate(s)? This action is recorded in the admin audit log.";
      if (bulkReasonWrap) bulkReasonWrap.hidden = false;
      if (modal) {
        modal.hidden = false;
        if (modalCancel) modalCancel.focus();
      }
    });
  });
})();
