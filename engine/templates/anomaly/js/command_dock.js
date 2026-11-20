// Floating Command Dock (Dock Stepper, Shortcuts, Action Triggers)
function updateControlsBar(totalPending) {
  // Sort Buttons
  const guideBtn = document.getElementById("pq-sort-guide-btn");
  const sevBtn = document.getElementById("pq-sort-sev-btn");
  if (guideBtn) {
    guideBtn.classList.toggle("active", pendingSortMode === "guide");
  }
  if (sevBtn) {
    sevBtn.classList.toggle("active", pendingSortMode === "severity");
  }

  // Engine Filter Select
  const select = document.getElementById("pq-engine-filter-select");
  if (select) {
    const guideOrder = (typeof REMEDIATION_GUIDE_ORDER !== "undefined")
      ? REMEDIATION_GUIDE_ORDER
      : [];
    const shortNames = (typeof REMEDIATION_SHORT_NAMES !== "undefined")
      ? REMEDIATION_SHORT_NAMES
      : {};

    const totalAllPending = ALL_ROWS.filter((r) => !STATUS[r.id]).length;
    let opts = `<option value="all">All Engines (${totalAllPending} pending)</option>`;
    guideOrder.forEach((engine) => {
      const count = ALL_ROWS.filter(
        (r) => r.engine_id === engine && !STATUS[r.id],
      ).length;
      const sName = shortNames[engine] || engine;
      opts += `<option value="${engine.replace(/"/g, "&quot;")}" ${pendingEngineFilter === engine ? "selected" : ""}>${sName} (${count})</option>`;
    });
    select.innerHTML = opts;
    select.value = pendingEngineFilter;
  }

  // Jump Input
  const jumpTotal = document.getElementById("pq-jump-total-text");
  const jumpInput = document.getElementById("pq-jump-input");
  if (jumpTotal) jumpTotal.textContent = `/ ${totalPending}`;
  if (jumpInput) {
    jumpInput.max = totalPending;
    jumpInput.value = totalPending > 0 ? pendingQueueIndex + 1 : "";
  }
}

function setupPendingQueueControls() {
  const prevBtn = document.getElementById("pq-prev-btn");
  const nextBtn = document.getElementById("pq-next-btn");
  const prevEngBtn = document.getElementById("pq-prev-engine-btn");
  const nextEngBtn = document.getElementById("pq-next-engine-btn");
  const guideBtn = document.getElementById("pq-sort-guide-btn");
  const sevBtn = document.getElementById("pq-sort-sev-btn");
  const engineSelect = document.getElementById("pq-engine-filter-select");
  const jumpInput = document.getElementById("pq-jump-input");

  if (prevBtn) {
    prevBtn.addEventListener("click", () => {
      if (pendingQueueIndex > 0) {
        pendingQueueIndex--;
        renderPendingQueueView();
      }
    });
  }

  if (nextBtn) {
    nextBtn.addEventListener("click", () => {
      const pendingRows = getPendingRows();
      if (pendingQueueIndex < pendingRows.length - 1) {
        pendingQueueIndex++;
        renderPendingQueueView();
      }
    });
  }

  if (prevEngBtn) {
    prevEngBtn.addEventListener("click", () => {
      const pendingRows = getPendingRows();
      if (pendingRows.length === 0) return;
      const curEngine = pendingRows[pendingQueueIndex]?.engine_id;
      const uniqueEngines = [...new Set(pendingRows.map((r) => r.engine_id))];
      const curPos = uniqueEngines.indexOf(curEngine);
      if (curPos > 0) {
        const targetEngine = uniqueEngines[curPos - 1];
        const targetIdx = pendingRows.findIndex(
          (r) => r.engine_id === targetEngine,
        );
        if (targetIdx >= 0) {
          pendingQueueIndex = targetIdx;
          showToast(`Jumped to ${targetEngine}`, "info");
          renderPendingQueueView();
        }
      }
    });
  }

  if (nextEngBtn) {
    nextEngBtn.addEventListener("click", () => {
      const pendingRows = getPendingRows();
      if (pendingRows.length === 0) return;
      const curEngine = pendingRows[pendingQueueIndex]?.engine_id;
      const uniqueEngines = [...new Set(pendingRows.map((r) => r.engine_id))];
      const curPos = uniqueEngines.indexOf(curEngine);
      if (curPos >= 0 && curPos < uniqueEngines.length - 1) {
        const targetEngine = uniqueEngines[curPos + 1];
        const targetIdx = pendingRows.findIndex(
          (r) => r.engine_id === targetEngine,
        );
        if (targetIdx >= 0) {
          pendingQueueIndex = targetIdx;
          showToast(`Jumped to ${targetEngine}`, "info");
          renderPendingQueueView();
        }
      }
    });
  }

  if (guideBtn) {
    guideBtn.addEventListener("click", () => {
      if (pendingSortMode !== "guide") {
        pendingSortMode = "guide";
        pendingQueueIndex = 0;
        showToast("Sorted by Remediation Guide order & album grouping", "info");
        renderPendingQueueView();
      }
    });
  }

  if (sevBtn) {
    sevBtn.addEventListener("click", () => {
      if (pendingSortMode !== "severity") {
        pendingSortMode = "severity";
        pendingQueueIndex = 0;
        showToast("Sorted strictly by Severity (High first)", "info");
        renderPendingQueueView();
      }
    });
  }

  if (engineSelect) {
    engineSelect.addEventListener("change", (e) => {
      pendingEngineFilter = e.target.value;
      pendingQueueIndex = 0;
      renderPendingQueueView();
    });
  }

  if (jumpInput) {
    const handleJump = () => {
      const pendingRows = getPendingRows();
      const val = parseInt(jumpInput.value, 10);
      if (!isNaN(val) && val >= 1 && val <= pendingRows.length) {
        pendingQueueIndex = val - 1;
        renderPendingQueueView();
      } else {
        jumpInput.value = pendingQueueIndex + 1;
      }
    };

    jumpInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        handleJump();
      }
    });
  }

  // Interactive Dock Counter Jump
  const dockCounterText = document.getElementById("pq-counter-text");
  const dockJumpInput = document.getElementById("pq-dock-jump-input");

  if (dockCounterText && dockJumpInput) {
    dockCounterText.addEventListener("click", () => {
      const pendingRows = getPendingRows();
      if (pendingRows.length === 0) return;
      const cur = pendingRows[pendingQueueIndex];
      const enginePendingRows = pendingRows.filter((r) => r.engine_id === cur.engine_id);
      const itemInEngineIdx = enginePendingRows.findIndex((r) => r.id === cur.id);

      dockCounterText.style.display = "none";
      dockJumpInput.style.display = "inline-block";
      dockJumpInput.max = enginePendingRows.length;
      dockJumpInput.value = itemInEngineIdx + 1;
      dockJumpInput.focus();
      dockJumpInput.select();
    });

    const closeDockJump = () => {
      dockJumpInput.style.display = "none";
      dockCounterText.style.display = "inline-flex";
    };

    dockJumpInput.addEventListener("blur", closeDockJump);

    dockJumpInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        const pendingRows = getPendingRows();
        const cur = pendingRows[pendingQueueIndex];
        const enginePendingRows = pendingRows.filter((r) => r.engine_id === cur.engine_id);
        const val = parseInt(dockJumpInput.value, 10);
        if (!isNaN(val) && val >= 1 && val <= enginePendingRows.length) {
          const targetItem = enginePendingRows[val - 1];
          const globalIdx = pendingRows.findIndex((r) => r.id === targetItem.id);
          if (globalIdx >= 0) {
            pendingQueueIndex = globalIdx;
            renderPendingQueueView();
          }
        }
        closeDockJump();
      } else if (e.key === "Escape") {
        e.preventDefault();
        closeDockJump();
      }
    });
  }
}

