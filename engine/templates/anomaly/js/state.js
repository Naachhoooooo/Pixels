// Main Application Logic for Anomaly Dashboard SPA

const SEVERITY_ORDER = ["high", "medium", "low", "info"];
const PAGE_SIZE = 50;
let ALL_ROWS = [];
let STATUS = {}; // id -> status

const REMEDIATION_GUIDE_ORDER = [
  "E5 Metadata Integrity",
  "E2 Filename/EXIF Burst",
  "E1 Temporal Drift",
  "E6 Sequence Break",
  "E3 Geolocation",
  "E7 Scattered Dates",
  "E4 Folder Structure",
];

const REMEDIATION_SHORT_NAMES = {
  "E5 Metadata Integrity": "E5 Integrity",
  "E2 Filename/EXIF Burst": "E2 Burst",
  "E1 Temporal Drift": "E1 Drift",
  "E6 Sequence Break": "E6 Sequence",
  "E3 Geolocation": "E3 Geolocation",
  "E7 Scattered Dates": "E7 Scattered",
  "E4 Folder Structure": "E4 Folders",
};

let pendingQueueIndex = 0;
let pendingSortMode = "guide"; // 'guide' | 'severity'
let pendingEngineFilter = "all"; // 'all' | specific engine_id
let pendingFolderFilter = null; // null | specific folder path
let pendingMilestoneDismissed = false;

let GLOBAL_STATE = {}; // Rich state for triage_state.json

let engineState = {};
let currentView = "home";
let historyPeriod = "all"; // '7d' | '30d' | '90d' | 'all'
let charts = {};

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

async function init() {
  ALL_ROWS = window.DATA || [];

  // Preserve deterministic backend IDs (disambiguate only on exact duplicate IDs)
  const seenIds = {};
  const rowById = {};
  const rowsByLegacyKey = {};

  ALL_ROWS.forEach((r) => {
    const fallbackIdentity = r.filepath || r.folder || "";
    const baseId = r.id ? String(r.id) : `${r.engine_id}::${fallbackIdentity}`;
    const occ = (seenIds[baseId] || 0) + 1;
    seenIds[baseId] = occ;
    r.id = occ === 1 ? baseId : `${baseId}#${occ}`;
    rowById[r.id] = r;

    const legacyIdentity = r.filepath || r.folder || "";
    if (legacyIdentity) {
      const legacyKey = `${r.engine_id}::${legacyIdentity}`;
      if (!rowsByLegacyKey[legacyKey]) rowsByLegacyKey[legacyKey] = [];
      rowsByLegacyKey[legacyKey].push(r);
    }
  });

  let rawState = window.SAVED_STATE_FULL || {};
  GLOBAL_STATE = {};

  // Migrate legacy engine_id::filepath / engine_id::folder keys onto row IDs without dropping folder-level anomalies
  Object.keys(rawState).forEach((key) => {
    const record = rawState[key];
    if (!record || !record.engine_id || (!record.filepath && !record.folder)) return;

    let targetId = key;
    if (!rowById[targetId]) {
      const legacyIdentity = record.filepath || record.folder || "";
      const legacyKey = `${record.engine_id}::${legacyIdentity}`;
      const candidates = rowsByLegacyKey[legacyKey] || [];
      if (candidates.length === 1) {
        targetId = candidates[0].id;
      } else if (candidates.length > 1) {
        const descMatch = candidates.find((c) => c.description === record.description);
        if (descMatch) targetId = descMatch.id;
      }
    }

    GLOBAL_STATE[targetId] = record;
    STATUS[targetId] = record.status;
  });

  engineState["triage-state"] = {
    page: 1,
    statusFilter: "all",
    engineFilter: "all",
  };

  Object.keys(window.ENGINE_META_PY).forEach((engine) => {
    engineState[engine] = {
      page: 1,
      statusFilter: "pending", // all | pending | reviewed | false-positive
    };
  });
  setupSidebar();
  setupThemeToggle();
  setupHistoryPeriodSelector();
  setupFavicon();
  setupHelpPopover();
  setupExportBtn();
  const sidebarToggle = document.getElementById("sidebar-toggle");
  if (sidebarToggle) {
    sidebarToggle.addEventListener("click", () => {
      document.querySelector(".sidebar").classList.toggle("collapsed");

      // trigger resize for charts

      setTimeout(() => window.dispatchEvent(new Event("resize")), 300);
    });
  }

  // Render

  setupPendingQueueControls();
  navigateTo("home");
}

function setupExportBtn() {
  const btn = document.getElementById("export-json-btn");
  if (!btn) return;

  btn.addEventListener("click", () => {
    const exportData = {
      version: 1,
      last_updated: new Date().toISOString(),
      decisions: GLOBAL_STATE,
    };

    const payload = JSON.stringify(exportData, null, 2);
    const blob = new Blob([payload], { type: "application/json;charset=utf-8" });
    const blobUrl = URL.createObjectURL(blob);
    const dlAnchorElem = document.createElement("a");
    dlAnchorElem.setAttribute("href", blobUrl);
    dlAnchorElem.setAttribute("download", "triage_state.json");
    document.body.appendChild(dlAnchorElem);
    dlAnchorElem.click();
    dlAnchorElem.remove();
    setTimeout(() => URL.revokeObjectURL(blobUrl), 1000);
    showToast("State exported successfully!", "success");
  });
}

function showToast(message, type = "success") {
  const container = document.getElementById("toast-container");
  if (!container) return;
  const toast = document.createElement("div");
  toast.className = `toast ${type}`;

  // Icon based on type

  const icon =
    type === "success"
      ? `<svg width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M5 13l4 4L19 7"></path></svg>`
      : `<svg width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"></path></svg>`;
  toast.innerHTML = `${icon} <span>${escapeHtml(message)}</span>`;
  container.appendChild(toast);
  setTimeout(() => {
    toast.classList.add("fade-out");
    toast.addEventListener("animationend", () => toast.remove());
  }, 3000);
}

function setStatus(id, value, r, options = {}) {
  if (value === null || STATUS[id] === value) {
    delete STATUS[id];
    delete GLOBAL_STATE[id];
    // When resetting an anomaly that was historical/suppressed (not in ALL_ROWS),
    // restore it into ALL_ROWS so that it counts back into its engine, updates the sidebar,
    // and becomes fully reviewable in the engine view!
    if (r && !ALL_ROWS.some((x) => x.id === id)) {
      const restored = { ...r };
      restored.status = "";
      delete restored._isHistorical;
      ALL_ROWS.push(restored);
    }
  } else {
    STATUS[id] = value;

    // Track both false-positives and reviewed items for persistent saving

    GLOBAL_STATE[id] = {
      status: value,
      engine_id: r.engine_id,
      filepath: r.filepath || "",
      folder: r.folder || "",
      description: r.description,
      decided_at: new Date().toISOString(),
    };
  }

  setupSidebar();
  if (options && options.skipRender) return;
  if (currentView === "triage-state") renderTriageStateView();
  else if (currentView === "pending-queue") renderPendingQueueView();
  else if (currentView === "heatmap" && typeof renderRiskHeatmapView === "function") renderRiskHeatmapView();
  else if (currentView !== "home") renderEngineView(currentView);
}
