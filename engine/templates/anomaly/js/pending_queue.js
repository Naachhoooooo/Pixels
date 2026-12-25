// Pending Tasks Queue Orchestrator (Sorting, Filter Phase, Milestones)
function getPendingRows() {
  let rows = ALL_ROWS.filter((r) => !STATUS[r.id]);

  if (typeof pendingFolderFilter !== "undefined" && pendingFolderFilter) {
    rows = rows.filter((r) => r.folder === pendingFolderFilter);
  }

  if (pendingEngineFilter !== "all") {
    rows = rows.filter((r) => r.engine_id === pendingEngineFilter);
  }

  const guideOrder = (typeof REMEDIATION_GUIDE_ORDER !== "undefined")
    ? REMEDIATION_GUIDE_ORDER
    : [
        "E5 Metadata Integrity",
        "E2 Filename/EXIF Burst",
        "E1 Temporal Drift",
        "E6 Sequence Break",
        "E3 Geolocation",
        "E7 Scattered Dates",
        "E4 Folder Structure",
      ];

  if (pendingSortMode === "guide") {
    rows.sort((a, b) => {
      // 1. Remediation Guide order
      const idxA = guideOrder.indexOf(a.engine_id);
      const idxB = guideOrder.indexOf(b.engine_id);
      if (idxA !== idxB) {
        return (idxA >= 0 ? idxA : 999) - (idxB >= 0 ? idxB : 999);
      }
      // 2. Severity order (High -> Medium -> Low -> Info)
      const sevA = SEVERITY_ORDER.indexOf((a.severity || "").toLowerCase());
      const sevB = SEVERITY_ORDER.indexOf((b.severity || "").toLowerCase());
      if (sevA !== sevB) {
        return (sevA >= 0 ? sevA : 999) - (sevB >= 0 ? sevB : 999);
      }
      // 3. Parent Folder (group items in the same album for contextual triage)
      const fA = a.folder || "";
      const fB = b.folder || "";
      if (fA !== fB) {
        return fA.localeCompare(fB);
      }
      // 4. Filepath
      return (a.filepath || "").localeCompare(b.filepath || "");
    });
  } else {
    // Severity First
    rows.sort((a, b) => {
      const sevA = SEVERITY_ORDER.indexOf((a.severity || "").toLowerCase());
      const sevB = SEVERITY_ORDER.indexOf((b.severity || "").toLowerCase());
      if (sevA !== sevB) {
        return (sevA >= 0 ? sevA : 999) - (sevB >= 0 ? sevB : 999);
      }
      const idxA = guideOrder.indexOf(a.engine_id);
      const idxB = guideOrder.indexOf(b.engine_id);
      if (idxA !== idxB) {
        return (idxA >= 0 ? idxA : 999) - (idxB >= 0 ? idxB : 999);
      }
      return (a.filepath || "").localeCompare(b.filepath || "");
    });
  }

  return rows;
}

function renderPendingQueueView() {
  const pendingRows = getPendingRows();
  const stage = document.getElementById("pq-inspector-stage");
  const counterText = document.getElementById("pq-counter-text");
  const counterVal = document.getElementById("pq-dock-counter-val");
  const sevDot = document.getElementById("pq-dock-sev-dot");
  const breadcrumbEl = document.getElementById("pq-dock-breadcrumb");
  const prevBtn = document.getElementById("pq-prev-btn");
  const nextBtn = document.getElementById("pq-next-btn");
  const prevEngBtn = document.getElementById("pq-prev-engine-btn");
  const nextEngBtn = document.getElementById("pq-next-engine-btn");
  const headerActions = document.getElementById("pq-header-actions");

  if (!stage) return;

  if (pendingRows.length === 0) {
    if (counterVal) {
      counterVal.innerHTML = `<span class="pq-cnt-cur">0</span><span class="pq-cnt-sep">/</span><span class="pq-cnt-tot">0</span>`;
    } else if (counterText) {
      counterText.textContent = "0 / 0";
    }
    if (breadcrumbEl) breadcrumbEl.textContent = "";
    if (sevDot) sevDot.className = "pq-dock-sev-dot";
    if (prevBtn) prevBtn.disabled = true;
    if (nextBtn) nextBtn.disabled = true;
    if (prevEngBtn) prevEngBtn.disabled = true;
    if (nextEngBtn) nextEngBtn.disabled = true;
    if (headerActions) headerActions.innerHTML = "";

    const hasFolderFilter = typeof pendingFolderFilter !== "undefined" && !!pendingFolderFilter;
    const isFiltered = pendingEngineFilter !== "all" || hasFolderFilter;
    const folderLeafEmpty = hasFolderFilter
      ? pendingFolderFilter.split(/[\\/]/).filter(Boolean).pop() || pendingFolderFilter
      : "";
    stage.innerHTML = `
      <div class="pq-empty-state">
        <div class="pq-empty-icon">🎉</div>
        <div class="pq-empty-title">${hasFolderFilter ? "Folder Triaged!" : (isFiltered ? "Phase Triaged!" : "All Anomaly Tasks Triaged!")}</div>
        <div class="pq-empty-desc">${
          hasFolderFilter
            ? `No remaining pending items in <strong>${escapeHtml(folderLeafEmpty)}</strong>.`
            : isFiltered
              ? `There are no remaining pending items in <strong>${escapeHtml(pendingEngineFilter)}</strong>.`
              : 'There are no remaining pending items across any engine. Click "Download JSON" in the sidebar to export your triage decisions.'
        }</div>
        <div style="display: flex; gap: 10px; margin-top: 10px;">
          ${
            hasFolderFilter
              ? `<button class="btn fc-btn success" id="pq-reset-filter-btn">View Full Queue</button>
                 <button class="btn fc-btn info" id="pq-back-heatmap-btn">Return to Risk Heatmap</button>`
              : isFiltered
                ? `<button class="btn fc-btn success" id="pq-reset-filter-btn">View All Engines</button>`
                : ""
          }
          <button class="btn fc-btn info" id="pq-back-home-btn">Return to Overview Dashboard</button>
        </div>
      </div>
    `;

    const resetBtn = document.getElementById("pq-reset-filter-btn");
    if (resetBtn) {
      resetBtn.addEventListener("click", () => {
        pendingFolderFilter = null;
        pendingEngineFilter = "all";
        pendingQueueIndex = 0;
        renderPendingQueueView();
      });
    }

    const backHeatmapBtn = document.getElementById("pq-back-heatmap-btn");
    if (backHeatmapBtn) {
      backHeatmapBtn.addEventListener("click", () => {
        pendingFolderFilter = null;
        pendingEngineFilter = "all";
        setupSidebar();
        navigateTo("heatmap");
      });
    }

    const backBtn = document.getElementById("pq-back-home-btn");
    if (backBtn) {
      backBtn.addEventListener("click", () => navigateTo("home"));
    }

    renderPhaseRibbon(null);
    updateControlsBar(0);
    if (typeof highlightSidebarActiveEngine === "function") {
      highlightSidebarActiveEngine(null);
    }
    return;
  }

  if (pendingQueueIndex >= pendingRows.length) {
    pendingQueueIndex = pendingRows.length - 1;
  }
  if (pendingQueueIndex < 0) pendingQueueIndex = 0;

  const cur = pendingRows[pendingQueueIndex];
  const guideOrder = (typeof REMEDIATION_GUIDE_ORDER !== "undefined")
    ? REMEDIATION_GUIDE_ORDER
    : [];
  const shortNames = (typeof REMEDIATION_SHORT_NAMES !== "undefined")
    ? REMEDIATION_SHORT_NAMES
    : {};

  const phaseIdx = guideOrder.indexOf(cur.engine_id);
  const phaseNum = phaseIdx >= 0 ? phaseIdx + 1 : 1;
  const engineShortName = shortNames[cur.engine_id] || cur.engine_id;

  // Filter pending items belonging to current engine
  const enginePendingRows = pendingRows.filter(
    (r) => r.engine_id === cur.engine_id,
  );
  const itemInEngineIdx = enginePendingRows.findIndex((r) => r.id === cur.id);

  if (counterVal) {
    counterVal.innerHTML = `<span class="pq-cnt-cur">${itemInEngineIdx + 1}</span><span class="pq-cnt-sep">/</span><span class="pq-cnt-tot">${enginePendingRows.length}</span>`;
  } else if (counterText) {
    counterText.textContent = `${itemInEngineIdx + 1} / ${enginePendingRows.length}`;
  }

  if (breadcrumbEl) {
    const folderLeaf =
      (cur.folder || "").split(/[\\/]/).filter(Boolean).pop() ||
      (cur.filepath ? cur.filepath.split(/[\\/]/).slice(-2, -1)[0] : "") ||
      "Library";
    breadcrumbEl.innerHTML = `<span class="pq-bc-engine">${escapeHtml(engineShortName)}</span><span class="pq-bc-sep">·</span><span class="pq-bc-folder" title="${escapeHtml(folderLeaf)}">${escapeHtml(folderLeaf)}</span><span class="pq-bc-sep">·</span><span class="pq-bc-rem">${pendingRows.length.toLocaleString()} remaining</span>`;
  }

  if (sevDot) {
    const sev = (cur.severity || "info").toLowerCase();
    sevDot.className = `pq-dock-sev-dot ${sev}`;
    sevDot.title = `Severity: ${cur.severity || "Info"}`;
  }

  if (prevBtn) prevBtn.disabled = pendingQueueIndex === 0;
  if (nextBtn) nextBtn.disabled = pendingQueueIndex === pendingRows.length - 1;

  // Engine navigation logic
  const uniqueEnginesInQueue = [...new Set(pendingRows.map((r) => r.engine_id))];
  const curEnginePos = uniqueEnginesInQueue.indexOf(cur.engine_id);

  if (prevEngBtn) prevEngBtn.disabled = curEnginePos <= 0;
  if (nextEngBtn) {
    nextEngBtn.disabled =
      curEnginePos < 0 || curEnginePos >= uniqueEnginesInQueue.length - 1;
  }

  // Album Context Bar + Studio HTML first (so E4/E6 derived remediation commands populate before Copy Fix)
  const albumBarHtml = renderAlbumContextBarHtml(cur, pendingRows);
  const studioHtml = renderPendingStudioHtml(cur);

  // Bottom action buttons
  if (headerActions) {
    let copyFixHtml = "";
    const fullScript = getQuickFixCommand(cur.remediation_command);
    if (fullScript) {
      copyFixHtml = `
        <button class="btn pq-copy-fix-btn action-copy" data-copy="${escapeHtml(fullScript)}" title="Copy recommended remediation PowerShell command">
          <svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M8 5H6a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2v-1M8 5a2 2 0 002 2h2a2 2 0 002-2M8 5a2 2 0 012-2h2a2 2 0 012 2m0 0h2a2 2 0 012 2v3m2 4H10m0 0l3-3m-3 3l3 3"></path></svg>
          <span>Copy Fix</span>
        </button>
      `;
    }

    headerActions.innerHTML = `
      ${copyFixHtml}
      <button class="btn pq-action-btn-fp" id="pq-fp-action" title="Mark this anomaly as a False-Positive">
        <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.5" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M6 18L18 6M6 6l12 12"></path></svg>
        <span>Mark False-Positive</span>
      </button>
      <button class="btn pq-action-btn-rev" id="pq-reviewed-action" title="Approve and mark this task as Reviewed">
        <svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.5" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M5 13l4 4L19 7"></path></svg>
        <span>Mark Reviewed</span>
      </button>
    `;

    headerActions.querySelectorAll(".action-copy").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const textToCopy = btn.dataset.copy;
        if (!textToCopy) return;
        navigator.clipboard.writeText(textToCopy).then(() => {
          showToast("Copied remediation command!", "info");
          btn.classList.add("btn-copied");
          setTimeout(() => btn.classList.remove("btn-copied"), 1500);
        });
      });
    });

    document
      .getElementById("pq-reviewed-action")
      .addEventListener("click", () => {
        const engineBefore = cur.engine_id;
        setStatus(cur.id, "reviewed", cur, { skipRender: true });
        showToast(`Marked #${pendingQueueIndex + 1} as Reviewed`, "info");
        checkEngineCompletionMilestone(engineBefore);
      });

    document.getElementById("pq-fp-action").addEventListener("click", () => {
      const engineBefore = cur.engine_id;
      setStatus(cur.id, "false-positive", cur, { skipRender: true });
      showToast(`Marked #${pendingQueueIndex + 1} as False-Positive`, "warn");
      checkEngineCompletionMilestone(engineBefore);
    });
  }

  stage.innerHTML = albumBarHtml + studioHtml;
  attachCardEventListeners(stage, [cur]);
  attachAlbumDropdownEvents();

  renderPhaseRibbon(cur.engine_id);
  updateControlsBar(pendingRows.length);
  if (typeof highlightSidebarActiveEngine === "function") {
    highlightSidebarActiveEngine(cur.engine_id);
  }
}

function checkEngineCompletionMilestone(engineBefore) {
  const remainingInEngine = ALL_ROWS.filter(
    (r) => r.engine_id === engineBefore && !STATUS[r.id],
  ).length;
  const remainingOverall = ALL_ROWS.filter((r) => !STATUS[r.id]).length;

  if (
    remainingInEngine === 0 &&
    remainingOverall > 0 &&
    !pendingMilestoneDismissed
  ) {
    const guideOrder = (typeof REMEDIATION_GUIDE_ORDER !== "undefined")
      ? REMEDIATION_GUIDE_ORDER
      : [];
    const nextEngines = guideOrder.filter((eng) => {
      return (
        eng !== engineBefore &&
        ALL_ROWS.some((r) => r.engine_id === eng && !STATUS[r.id])
      );
    });
    const nextEngine = nextEngines[0] || null;
    const nextEngineCount = nextEngine
      ? ALL_ROWS.filter((r) => r.engine_id === nextEngine && !STATUS[r.id]).length
      : 0;

    renderMilestoneScreen(engineBefore, nextEngine, nextEngineCount, remainingOverall);
  } else {
    pendingMilestoneDismissed = false;
    renderPendingQueueView();
  }
}

function renderMilestoneScreen(completedEngine, nextEngine, nextEngineCount, remainingOverall) {
  const stage = document.getElementById("pq-inspector-stage");
  if (!stage) return;

  const shortNames = (typeof REMEDIATION_SHORT_NAMES !== "undefined")
    ? REMEDIATION_SHORT_NAMES
    : {};
  const completedShortName = shortNames[completedEngine] || completedEngine;
  const nextShortName = nextEngine
    ? shortNames[nextEngine] || nextEngine
    : "Overview";

  // Keep bottom dock & controls synchronized during the Milestone interstitial
  const counterVal = document.getElementById("pq-dock-counter-val");
  const sevDot = document.getElementById("pq-dock-sev-dot");
  const breadcrumbEl = document.getElementById("pq-dock-breadcrumb");
  const headerActions = document.getElementById("pq-header-actions");
  const prevBtn = document.getElementById("pq-prev-btn");
  const nextBtn = document.getElementById("pq-next-btn");
  const prevEngBtn = document.getElementById("pq-prev-engine-btn");
  const nextEngBtn = document.getElementById("pq-next-engine-btn");

  if (counterVal) {
    counterVal.innerHTML = `<span class="pq-cnt-cur">&#10003;</span><span class="pq-cnt-sep">/</span><span class="pq-cnt-tot">Done</span>`;
  }
  if (sevDot) sevDot.className = "pq-dock-sev-dot";
  if (breadcrumbEl) {
    breadcrumbEl.innerHTML = `<span class="pq-bc-engine">${escapeHtml(completedShortName)}</span><span class="pq-bc-sep">·</span><span class="pq-bc-folder">Phase Completed</span><span class="pq-bc-sep">·</span><span class="pq-bc-rem">${(remainingOverall || 0).toLocaleString()} remaining</span>`;
  }
  if (headerActions) headerActions.innerHTML = "";
  if (prevBtn) prevBtn.disabled = true;
  if (nextBtn) nextBtn.disabled = true;
  if (prevEngBtn) prevEngBtn.disabled = true;
  if (nextEngBtn) nextEngBtn.disabled = true;

  renderPhaseRibbon(nextEngine);
  updateControlsBar(remainingOverall || 0);

  stage.innerHTML = `
    <div class="pq-milestone-card glass-panel">
      <div class="pq-milestone-icon">🎉</div>
      <div class="pq-milestone-badge">Phase Completed</div>
      <h2 class="pq-milestone-title">${escapeHtml(completedEngine)} Fully Triaged!</h2>
      <p class="pq-milestone-desc">All anomalies in this engine phase have been successfully reviewed. You are proceeding through the library in clean forensic order.</p>
      ${
        nextEngine
          ? `
        <div class="pq-milestone-next-box">
          <span>Next Recommended Step:</span>
          <strong>${escapeHtml(nextShortName)} (${nextEngineCount} pending)</strong>
        </div>
        <button class="btn fc-btn success" id="pq-milestone-advance-btn" style="padding: 10px 24px; font-weight: 700; margin-top: 10px;">
          Advance to ${escapeHtml(nextShortName)} ➔
        </button>
      `
          : `
        <button class="btn fc-btn info" id="pq-milestone-advance-btn" style="padding: 10px 24px; font-weight: 700; margin-top: 10px;">
          View Remaining Tasks ➔
        </button>
      `
      }
    </div>
  `;

  const btn = document.getElementById("pq-milestone-advance-btn");
  if (btn) {
    btn.addEventListener("click", () => {
      pendingMilestoneDismissed = false;
      if (nextEngine && pendingEngineFilter !== "all") {
        pendingEngineFilter = nextEngine;
        pendingQueueIndex = 0;
      } else if (nextEngine) {
        const pendingRows = getPendingRows();
        const nextIdx = pendingRows.findIndex((r) => r.engine_id === nextEngine);
        pendingQueueIndex = nextIdx >= 0 ? nextIdx : 0;
      } else {
        pendingQueueIndex = 0;
      }
      renderPendingQueueView();
    });
  }
}

function renderPhaseRibbon(currentEngine) {
  const ribbon = document.getElementById("pq-phase-ribbon");
  if (!ribbon) return;

  const guideOrder = (typeof REMEDIATION_GUIDE_ORDER !== "undefined")
    ? REMEDIATION_GUIDE_ORDER
    : [];
  const shortNames = (typeof REMEDIATION_SHORT_NAMES !== "undefined")
    ? REMEDIATION_SHORT_NAMES
    : {};

  let html = "";
  guideOrder.forEach((engine, idx) => {
    const engPending = ALL_ROWS.filter(
      (r) => r.engine_id === engine && !STATUS[r.id],
    ).length;
    const isCompleted = engPending === 0;
    const isActive = currentEngine === engine;
    const shortName = shortNames[engine] || engine;

    html += `
      <div class="pq-phase-pill ${isActive ? "active" : ""} ${isCompleted ? "completed" : ""}"
           data-engine="${escapeHtml(engine)}"
           title="Step ${idx + 1}: ${escapeHtml(engine)} (${isCompleted ? "Completed" : `${engPending} pending`})">
        <span class="pq-phase-step">${isCompleted ? "✓" : idx + 1}</span>
        <span class="pq-phase-name">${escapeHtml(shortName)}</span>
        <span class="pq-phase-count">${isCompleted ? "Done" : engPending}</span>
      </div>
    `;
  });

  ribbon.innerHTML = html;

  ribbon.querySelectorAll(".pq-phase-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      const targetEngine = pill.dataset.engine;
      const engPending = ALL_ROWS.filter(
        (r) => r.engine_id === targetEngine && !STATUS[r.id],
      ).length;

      if (engPending === 0) {
        showToast(`All tasks in ${targetEngine} are already triaged!`, "success");
        return;
      }

      if (pendingEngineFilter === targetEngine) {
        // Toggle back to All
        pendingEngineFilter = "all";
        pendingQueueIndex = 0;
        showToast("Switched to All Engines workflow", "info");
      } else if (pendingEngineFilter !== "all") {
        pendingEngineFilter = targetEngine;
        pendingQueueIndex = 0;
        showToast(`Focused on ${targetEngine}`, "info");
      } else {
        // In "all" mode, jump directly to first task of targetEngine in the sorted queue
        const pendingRows = getPendingRows();
        const targetIdx = pendingRows.findIndex(
          (r) => r.engine_id === targetEngine,
        );
        if (targetIdx >= 0) {
          pendingQueueIndex = targetIdx;
          showToast(`Jumped to ${targetEngine}`, "info");
        }
      }
      renderPendingQueueView();
    });
  });
}

