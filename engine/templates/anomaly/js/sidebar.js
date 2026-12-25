function setupSidebar() {
  const menu = document.getElementById("nav-menu");
  let globalPending = 0;
  let highPending = 0;
  let medLowPending = 0;
  const autoFixedByEngine = (window.AUTO_FIXED_STATS && window.AUTO_FIXED_STATS.by_engine) || {};
  const autoFixedTotal = Number((window.AUTO_FIXED_STATS && window.AUTO_FIXED_STATS.total_auto_fixed) || 0);
  let globalTriaged = Object.keys(GLOBAL_STATE).length + autoFixedTotal;

  ALL_ROWS.forEach((r) => {
    if (!STATUS[r.id]) {
      globalPending++;
      const s = (r.severity || "").toLowerCase();
      if (s === "high") {
        highPending++;
      } else {
        medLowPending++;
      }
    }
  });
  const globalTotal = globalPending + globalTriaged;
  const pctTriaged =
    globalTotal > 0
      ? (globalTriaged / globalTotal) * 100
      : globalPending === 0
        ? 100
        : 0;
  const pctHigh = globalTotal > 0 ? (highPending / globalTotal) * 100 : 0;
  const pctMedLow = globalTotal > 0 ? (medLowPending / globalTotal) * 100 : 0;
  const progText = document.getElementById("sidebar-progress-text");
  if (progText) progText.textContent = Math.round(pctTriaged) + "%";
  const countTriaged = document.getElementById("sidebar-count-triaged");
  if (countTriaged) countTriaged.textContent = globalTriaged;
  const countHigh = document.getElementById("sidebar-count-high");
  if (countHigh) countHigh.textContent = highPending;
  const countTotal = document.getElementById("sidebar-count-total");
  if (countTotal) countTotal.textContent = globalTotal;

  // Multi-segmented bar in sidebar
  const barTriaged = document.getElementById("sidebar-prog-triaged");
  if (barTriaged) barTriaged.style.width = pctTriaged + "%";
  const barHigh = document.getElementById("sidebar-prog-high");
  if (barHigh) barHigh.style.width = pctHigh + "%";
  const barMedLow = document.getElementById("sidebar-prog-medlow");
  if (barMedLow) barMedLow.style.width = pctMedLow + "%";

  // Multi-segmented bar at the top
  const topTriaged = document.getElementById("top-prog-triaged");
  if (topTriaged) topTriaged.style.width = pctTriaged + "%";
  const topHigh = document.getElementById("top-prog-high");
  if (topHigh) topHigh.style.width = pctHigh + "%";
  const topMedLow = document.getElementById("top-prog-medlow");
  if (topMedLow) topMedLow.style.width = pctMedLow + "%";
  let html = "";

  html += `<div class="nav-item ${currentView === "home" ? "active" : ""}" data-target="home" style="position: sticky; top: -1px; z-index: 10; background: var(--sidebar); box-shadow: 0 4px 10px rgba(0,0,0,0.1);">
    <svg class="nav-icon" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0a1 1 0 001-1v-4a1 1 0 011-1h2a1 1 0 011 1v4a1 1 0 001 1m-6 0h6"></path></svg>
    <span class="nav-label">Overview Dashboard</span>
  </div>`;
  const affectedFoldersCount = new Set(
    ALL_ROWS.filter(
      (r) =>
        !STATUS[r.id] &&
        r.folder &&
        (typeof isOrganizeFolder !== "function" || !isOrganizeFolder(r.folder)),
    ).map((r) => r.folder),
  ).size;
  html += `<div class="nav-item ${currentView === "heatmap" ? "active" : ""}" data-target="heatmap">
    <svg class="nav-icon" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><rect x="3" y="3" width="8" height="10" rx="1"></rect><rect x="13" y="3" width="8" height="6" rx="1"></rect><rect x="13" y="11" width="8" height="10" rx="1"></rect><rect x="3" y="15" width="8" height="6" rx="1"></rect></svg>
    <span class="nav-label">Risk Heatmap</span>
    <span class="nav-badge">${affectedFoldersCount}</span>
  </div>`;
  const totalPendingAll = ALL_ROWS.filter((r) => !STATUS[r.id]).length;
  html += `<div class="nav-item ${currentView === "pending-queue" ? "active" : ""}" data-target="pending-queue" style="margin-bottom: 6px; background: rgba(59, 130, 246, 0.08); border: 1px solid rgba(59, 130, 246, 0.25);">
    <svg class="nav-icon" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2m-6 9l2 2 4-4"></path></svg>
    <span class="nav-label" style="font-weight: 600; color: var(--text-hi);">Pending Tasks</span>
    <span class="nav-badge" style="background: var(--sev-high); color: #fff; font-weight: 700;">${totalPendingAll}</span>
  </div>`;

  const guideEngineOrder = (typeof REMEDIATION_GUIDE_ORDER !== "undefined")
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

  const sortedEngines = Object.entries(window.ENGINE_META_PY || {}).sort(([a], [b]) => {
    const idxA = guideEngineOrder.indexOf(a);
    const idxB = guideEngineOrder.indexOf(b);
    return (idxA >= 0 ? idxA : 999) - (idxB >= 0 ? idxB : 999);
  });

  sortedEngines.forEach(([engine, meta]) => {
    const engineRows = ALL_ROWS.filter((r) => r.engine_id === engine);
    const currentlyPending = engineRows.filter((r) => !STATUS[r.id]).length;
    const triaged =
      Object.values(GLOBAL_STATE).filter((s) => s.engine_id === engine).length +
      Number(autoFixedByEngine[engine] || 0);
    const realTotal = currentlyPending + triaged;
    let progress = 100;
    if (realTotal > 0) {
      progress = (triaged / realTotal) * 100;
    } else if (engineRows.length > 0) {
      progress = 0;
    }

    if (currentlyPending === 0) {
      progress = 100;
    }

    const enginePrefix = meta.name.split(" ")[0];
    const badgeHtml =
      currentlyPending === 0
        ? `<span class="nav-badge" style="background: rgba(46,160,67,0.15); color: #3fb950;"><svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.5" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M5 13l4 4L19 7"></path></svg></span>`
        : `<span class="nav-badge">${currentlyPending}</span>`;

    html += `<div class="nav-item ${currentView === engine ? "active" : ""}" data-target="${engine}">
      <div class="nav-progress-bg" style="width: ${progress}%;"></div>
      <div class="nav-icon engine-icon">${enginePrefix}</div>
      <span class="nav-label">${meta.name}</span>
      ${badgeHtml}
    </div>`;
  });
  const savedCount = Object.keys(GLOBAL_STATE).length;

  html += `<div class="nav-item ${currentView === "triage-state" ? "active" : ""}" data-target="triage-state" style="margin-top: 10px; border-top: 1px solid var(--border-soft); padding-top: 10px;">
    <svg class="nav-icon" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M5 8h14M5 8a2 2 0 110-4h14a2 2 0 110 4M5 8v10a2 2 0 002 2h10a2 2 0 002-2V8m-9 4h4"></path></svg>
    <span class="nav-label">Triage Records</span>
    <span class="nav-badge">${savedCount}</span>
  </div>`;
  menu.innerHTML = html;

  menu.querySelectorAll(".nav-item").forEach((item) => {
    item.addEventListener("click", () => {
      menu
        .querySelectorAll(".nav-item")
        .forEach((el) => el.classList.remove("active"));
      item.classList.add("active");
      navigateTo(item.dataset.target);
    });
  });
}

function highlightSidebarActiveEngine(activeEngineId) {
  const menu = document.getElementById("nav-menu");
  if (!menu) return;
  menu.querySelectorAll(".nav-item").forEach((el) => {
    el.classList.remove("active-in-queue");
  });
  if (activeEngineId && currentView === "pending-queue") {
    const item = menu.querySelector(`.nav-item[data-target="${activeEngineId}"]`);
    if (item) {
      item.classList.add("active-in-queue");
    }
  }
}

function navigateTo(target) {
  currentView = target;

  document
    .querySelectorAll(".view-section")
    .forEach((el) => el.classList.remove("active"));
  if (target === "home") {
    document.getElementById("view-home").classList.add("active");
    renderHomeView();
  } else if (target === "heatmap") {
    document.getElementById("view-heatmap").classList.add("active");
    if (typeof renderRiskHeatmapView === "function") renderRiskHeatmapView();
  } else if (target === "triage-state") {
    document.getElementById("view-triage-state").classList.add("active");
    setupTriageStateHeader();
    renderTriageStateView();
  } else if (target === "pending-queue") {
    document.getElementById("view-pending-queue").classList.add("active");
    renderPendingQueueView();
  } else {
    document.getElementById("view-engine").classList.add("active");
    setupEngineHeader(target);
    renderEngineView(target);
  }
}
