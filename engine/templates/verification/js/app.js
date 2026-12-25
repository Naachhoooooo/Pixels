function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

const manifestDataEl = document.getElementById("manifestData");
let state = {};

try {
  state = JSON.parse(manifestDataEl.textContent);
} catch (e) {
  console.error("Failed to parse manifest data:", e);
  state = {};
}

// Elements

const treeContainer = document.getElementById("treeContainer");
const searchInput = document.getElementById("searchInput");
const statusFilter = document.getElementById("statusFilter");
const exportBtn = document.getElementById("exportBtn");
const diffModal = document.getElementById("diffModal");
const diffContent = document.getElementById("diffContent");
const closeBtn = document.querySelector(".close-btn");
let currentView = "home";
let currentFolderId = null;
let charts = {};
let treeRoot = null;
const expandedFolders = new Set();
let isFirstRender = true;

// Global theme setup from Anomaly

const style = getComputedStyle(document.documentElement);
if (typeof Chart !== "undefined") {
  Chart.defaults.color = style.getPropertyValue("--text-mid").trim();
  Chart.defaults.font.family = style.getPropertyValue("--sans").trim();
}

const tooltipOptions = {
  backgroundColor: style.getPropertyValue("--panel").trim(),
  titleColor: style.getPropertyValue("--text-hi").trim(),
  bodyColor: style.getPropertyValue("--text-mid").trim(),
  borderColor: style.getPropertyValue("--border-soft").trim(),
  borderWidth: 1,
  padding: 14,
  cornerRadius: 8,
  boxPadding: 6,
  usePointStyle: true,
  titleFont: { size: 14, weight: "bold" },
};

// SVG Icons

const ICON_FOLDER = `<svg width="16" height="16" fill="currentColor" viewBox="0 0 24 24"><path d="M10 4H4c-1.1 0-1.99.9-1.99 2L2 18c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V8c0-1.1-.9-2-2-2h-8l-2-2z"></path></svg>`;
const ICON_FILE = `<svg width="16" height="16" fill="currentColor" viewBox="0 0 24 24"><path d="M14 2H6c-1.1 0-1.99.9-1.99 2L4 20c0 1.1.89 2 1.99 2H18c1.1 0 2-.9 2-2V8l-6-6zm2 16H8v-2h8v2zm0-4H8v-2h8v2zm-3-5V3.5L18.5 9H13z"></path></svg>`;
const ICON_CHEVRON = `<svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M9 5l7 7-7 7"></path></svg>`;

// Sidebar toggle

const sidebarToggle = document.getElementById("sidebar-toggle");
const sidebar = document.querySelector(".sidebar");

sidebarToggle.addEventListener("click", () => {
  sidebar.classList.toggle("collapsed");
  setTimeout(() => window.dispatchEvent(new Event("resize")), 300);
});

// Build Tree

function navigateTo(view, folderId = null) {
  currentView = view;
  currentFolderId = folderId;

  document
    .querySelectorAll(".view-section")
    .forEach((el) => el.classList.remove("active"));

  // Update active states without rebuilding the whole sidebar

  document.querySelectorAll(".nav-item").forEach((el) => {
    const t = el.dataset.target;
    if (
      (view === "home" && t === "home") ||
      (view === "pending" && t === "pending") ||
      (view === "folder" && t === currentFolderId)
    ) {
      el.classList.add("active");
    } else {
      el.classList.remove("active");
    }
  });
  if (view === "home") {
    document.getElementById("view-home").classList.add("active");
    renderHomeView();
  } else if (view === "pending") {
    document.getElementById("view-pending").classList.add("active");
    renderPendingView();
  } else if (view === "folder") {
    document.getElementById("view-folder").classList.add("active");
    renderFolderView(folderId);
  }
}

// -------------------------------------------------------------------------------------------------

// Overview Dashboard

// -------------------------------------------------------------------------------------------------

function copyInline(btn, text) {
  if (!text) return;

  navigator.clipboard.writeText(text).then(() => {
    if (btn._copiedTimeout) clearTimeout(btn._copiedTimeout);
    if (!btn._origHtml) btn._origHtml = btn.innerHTML;
    btn.innerHTML = "Copied!";
    btn.classList.add("btn-copied");

    btn._copiedTimeout = setTimeout(() => {
      btn.innerHTML = btn._origHtml;
      btn.classList.remove("btn-copied");
      delete btn._origHtml;
    }, 1500);
  });
}

function showToast(message, type = "info") {
  const container = document.getElementById("toastContainer");
  if (!container) return;
  const toast = document.createElement("div");
  toast.className = `toast ${type}`;

  let icon =
    type === "success"
      ? '<svg width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M5 13l4 4L19 7"></path></svg>'
      : '<svg width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"></path></svg>';
  toast.innerHTML = `${icon} <span>${message}</span>`;
  container.appendChild(toast);
  setTimeout(() => {
    toast.classList.add("fade-out");
    setTimeout(() => toast.remove(), 300);
  }, 3000);
}

function updateAll() {
  treeRoot = buildTree(state);
  computeStats(treeRoot);

  // Auto-verify parent folders if 100% complete

  let changed = false;
  const checkAutoVerify = (node) => {
    if (!node) return;
    if (
      node.nodeData &&
      !node.nodeData.is_leaf &&
      !node.isRoot &&
      node.computedStats
    ) {
      const stats = node.computedStats;
      if (stats.totalLeafs > 0 && stats.verifiedLeafs === stats.totalLeafs) {
        if (!node.nodeData.verified) {
          node.nodeData.verified = true;
          node.nodeData.needs_reverification = false;
          changed = true;
        }
      } else {
        if (node.nodeData.verified) {
          node.nodeData.verified = false;
          changed = true;
        }
      }
    }

    for (const key in node.childrenMap) {
      checkAutoVerify(node.childrenMap[key]);
    }
  };
  checkAutoVerify(treeRoot);
  if (changed) {
    treeRoot = buildTree(state);
    computeStats(treeRoot);
  }

  buildSidebarNavigation(treeRoot);
  updateGlobalProgress();
  if (currentView === "home") renderHomeView();
  else if (currentView === "pending") renderPendingView();
  else renderFolderView(currentFolderId);
}

// -------------------------------------------------------------------------------------------------

// Actions

// -------------------------------------------------------------------------------------------------

function markVerified(path) {
  const prefix = path === "root" ? "" : path + "/";
  let count = 0;

  Object.keys(state).forEach((p) => {
    if (p === path || p.startsWith(prefix)) {
      const folder = state[p];
      folder.verified = true;
      folder.needs_reverification = false;
      folder.last_verified = new Date().toISOString();
      folder.last_verified_fingerprint = folder.fingerprint;

      folder.last_verified_children = JSON.parse(
        JSON.stringify(folder.children),
      );
      count++;
    }
  });
  updateAll();
  const folderName = path.split("/").pop() || path;
  showToast(`Verified: ${folderName}`, "success");
}

function undoVerified(path) {
  const prefix = path === "root" ? "" : path + "/";

  Object.keys(state).forEach((p) => {
    if (p === path || p.startsWith(prefix)) {
      const folder = state[p];
      folder.verified = false;
      folder.needs_reverification = false;
      folder.last_verified = null;
      folder.last_verified_fingerprint = null;
      folder.last_verified_children = [];
    }
  });
  updateAll();
  const folderName = path.split("/").pop() || path;
  showToast(`Verification undone: ${folderName}`, "info");
}

function updateFocusableElements() {
  focusableElements = Array.from(
    document.querySelectorAll(".node-content, .file-path-row"),
  );
  if (currentFocusIndex >= focusableElements.length)
    currentFocusIndex = Math.max(0, focusableElements.length - 1);
  applyFocus();
}

function applyFocus() {
  document
    .querySelectorAll(".keyboard-focus")
    .forEach((el) => el.classList.remove("keyboard-focus"));
  if (currentFocusIndex >= 0 && focusableElements[currentFocusIndex]) {
    const el = focusableElements[currentFocusIndex];
    el.classList.add("keyboard-focus");
    el.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
}

document.addEventListener("keydown", (e) => {
  // Don't trigger shortcuts with modifier keys or while typing/selecting
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  const tag = e.target && e.target.tagName ? e.target.tagName.toUpperCase() : "";
  if (
    tag === "INPUT" ||
    tag === "TEXTAREA" ||
    tag === "SELECT" ||
    e.target?.isContentEditable
  ) {
    return;
  }
  if (e.key === "ArrowDown") {
    e.preventDefault();
    if (focusableElements.length === 0) updateFocusableElements();

    currentFocusIndex = Math.min(
      focusableElements.length - 1,
      currentFocusIndex + 1,
    );
    applyFocus();
  } else if (e.key === "ArrowUp") {
    e.preventDefault();
    if (focusableElements.length === 0) updateFocusableElements();
    currentFocusIndex = Math.max(0, currentFocusIndex - 1);
    applyFocus();
  } else if (e.key === "Enter") {
    e.preventDefault();
    const el = focusableElements[currentFocusIndex];
    if (el && el.classList.contains("node-content")) {
      el.click(); // Expand/collapse

      setTimeout(updateFocusableElements, 250); // wait for transition
    }
  } else if (e.key === "v" || e.key === "V") {
    const el = focusableElements[currentFocusIndex];
    if (el) {
      const btn =
        el.querySelector(".mark-btn") || el.querySelector(".mark-all-btn");
      if (btn) btn.click();
    }
  } else if (e.key === "u" || e.key === "U") {
    const el = focusableElements[currentFocusIndex];
    if (el) {
      const btn =
        el.querySelector(".undo-btn") || el.querySelector(".undo-all-btn");
      if (btn) btn.click();
    }
  } else if (e.key === " ") {
    // Space

    e.preventDefault();
    const el = focusableElements[currentFocusIndex];
    if (el && el.classList.contains("file-path-row")) {
      const link = el.querySelector("a");
      if (link) link.click();
    }
  } else if (e.key === "]") {
    // Jump to next pending (needs reverify or unverified)

    e.preventDefault();
    if (focusableElements.length === 0) updateFocusableElements();
    let found = false;
    const checkEl = (el) => {
      const badge = el.querySelector(".badge");
      return (
        badge &&
        (badge.textContent.includes("Re-verify") ||
          badge.textContent.includes("Unverified"))
      );
    };
    for (let i = currentFocusIndex + 1; i < focusableElements.length; i++) {
      if (checkEl(focusableElements[i])) {
        currentFocusIndex = i;
        applyFocus();
        found = true;
        break;
      }
    }

    if (!found) {
      for (let i = 0; i <= currentFocusIndex; i++) {
        if (checkEl(focusableElements[i])) {
          currentFocusIndex = i;
          applyFocus();
          break;
        }
      }
    }
  }
});

// Diff Modal Close logic

document.querySelectorAll(".close-btn, .close-modal").forEach((el) => {
  el.addEventListener("click", () => {
    diffModal.classList.remove("active");
  });
});

diffModal.addEventListener("click", (e) => {
  if (e.target === diffModal) diffModal.classList.remove("active");
});

exportBtn.addEventListener("click", () => {
  const payload = JSON.stringify(state, null, 2);
  const blob = new Blob([payload], { type: "application/json;charset=utf-8" });
  const blobUrl = URL.createObjectURL(blob);
  const downloadAnchorNode = document.createElement("a");
  downloadAnchorNode.setAttribute("href", blobUrl);
  downloadAnchorNode.setAttribute("download", "manifest.json");
  document.body.appendChild(downloadAnchorNode);
  downloadAnchorNode.click();
  downloadAnchorNode.remove();
  setTimeout(() => URL.revokeObjectURL(blobUrl), 1000);
});

// Theme Toggle

const themeToggle = document.getElementById("theme-toggle");
let isLight = false;

function setupHelpPopover() {
  const helpToggleBtn = document.getElementById("help-toggle-btn");
  const helpPopover = document.getElementById("helpPopover");
  const closeHelpBtn = document.getElementById("closeHelpBtn");

  function toggleHelp(force) {
    if (!helpPopover) return;
    const isCurrentlyOpen = helpPopover.classList.contains("active");
    const shouldOpen = force !== undefined ? force : !isCurrentlyOpen;
    if (shouldOpen) {
      helpPopover.classList.add("active");
    } else {
      helpPopover.classList.remove("active");
    }
  }

  if (helpToggleBtn) {
    helpToggleBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      toggleHelp();
    });
  }

  if (closeHelpBtn) {
    closeHelpBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      toggleHelp(false);
    });
  }

  if (helpPopover) {
    helpPopover.addEventListener("click", (e) => {
      e.stopPropagation();
    });
  }

  document.addEventListener("click", () => {
    toggleHelp(false);
  });

  document.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) {
      return;
    }
    const tag = document.activeElement
      ? document.activeElement.tagName.toLowerCase()
      : "";
    if (
      tag === "input" ||
      tag === "textarea" ||
      tag === "select" ||
      document.activeElement?.isContentEditable
    ) {
      return;
    }

    if (e.key === "h" || e.key === "H" || e.key === "?") {
      e.preventDefault();
      toggleHelp();
    } else if (e.key === "Escape") {
      toggleHelp(false);
      diffModal?.classList.remove("active");
    }
  });
}

setupHelpPopover();

function updateThemeUI(light) {
  const textEl = document.getElementById("theme-text");
  const iconEl = document.getElementById("theme-icon");
  if (textEl) textEl.textContent = light ? "Dark" : "Light";
  if (themeToggle)
    themeToggle.title = light
      ? "Switch to Dark theme"
      : "Switch to Light theme";
  if (iconEl) {
    iconEl.innerHTML = light
      ? `<svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" style="flex-shrink:0;"><path stroke-linecap="round" stroke-linejoin="round" d="M20.354 15.354A9 9 0 018.646 3.646 9.003 9.003 0 0012 21a9.003 9.003 0 008.354-5.646z"></path></svg>`
      : `<svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" style="flex-shrink:0;"><circle cx="12" cy="12" r="5"></circle><path stroke-linecap="round" d="M12 1v2m0 18v2M4.22 4.22l1.42 1.42m12.72 12.72l1.42 1.42M1 12h2m18 0h2M4.22 19.78l1.42-1.42M18.36 5.64l1.42-1.42"></path></svg>`;
  }
}

function refreshChartTheme() {
  const s = getComputedStyle(document.documentElement);
  const textMid = s.getPropertyValue("--text-mid").trim();
  const textHi = s.getPropertyValue("--text-hi").trim();
  const panel = s.getPropertyValue("--panel").trim();
  const borderSoft = s.getPropertyValue("--border-soft").trim();
  if (typeof Chart !== "undefined") {
    Chart.defaults.color = textMid;
  }
  tooltipOptions.backgroundColor = panel;
  tooltipOptions.titleColor = textHi;
  tooltipOptions.bodyColor = textMid;
  tooltipOptions.borderColor = borderSoft;
}

themeToggle.addEventListener("click", () => {
  isLight = !isLight;
  document.documentElement.setAttribute(
    "data-theme",
    isLight ? "light" : "dark",
  );
  updateThemeUI(isLight);
  refreshChartTheme();
  if (currentView === "home" && treeRoot) {
    renderCharts(treeRoot.computedStats);
  }
});

// Init

updateAll();
