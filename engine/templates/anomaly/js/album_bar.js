// Album Context Bar & File Drawer Dropdown Component
/**
 * Render the Album Context Bar with a full-widget progress bar background and in-flow files drawer
 */
function renderAlbumContextBarHtml(cur, pendingRows) {
  const curFolder =
    cur.folder ||
    (cur.filepath
      ? cur.filepath.substring(
          0,
          Math.max(cur.filepath.lastIndexOf("\\"), cur.filepath.lastIndexOf("/")),
        )
      : "");
  if (!curFolder) return "";

  const albumAnomalies = ALL_ROWS.filter(
    (r) => (r.folder || "") === curFolder,
  );
  const albumPending = albumAnomalies.filter((r) => !STATUS[r.id]);
  const albumTriaged = albumAnomalies.length - albumPending.length;
  const albumIdx = albumAnomalies.findIndex((r) => r.id === cur.id);
  const folderLeaf = curFolder.split(/[\\/]/).pop() || curFolder;
  const progressPct =
    albumAnomalies.length > 0
      ? (albumTriaged / albumAnomalies.length) * 100
      : 100;
  const isAllTriaged = albumPending.length === 0;
  const isTrayOpen = !!window.albumTrayOpen;

  const shortNames =
    typeof REMEDIATION_SHORT_NAMES !== "undefined"
      ? REMEDIATION_SHORT_NAMES
      : {};

  // Build vertical list rows for the floating overlay dropdown
  const albumListHtml = albumAnomalies
    .map((r) => {
      const isCur = r.id === cur.id;
      const st = STATUS[r.id];
      const isPending = !st;
      const fn = r.filepath
        ? r.filepath.split(/[/\\]/).pop()
        : r.filename || "file";
      const ext = (fn.split(".").pop() || "").toUpperCase();
      const sev = (r.severity || "medium").toLowerCase();
      const thumb =
        r.thumbnail_path ||
        (r.related_thumbnails && r.related_thumbnails[0]) ||
        "";
      const engShort = shortNames[r.engine_id] || r.engine_id;

      let statusBadge = `<span class="pq-dropdown-status-pill pending">Pending</span>`;
      if (st === "reviewed") {
        statusBadge = `<span class="pq-dropdown-status-pill reviewed">Reviewed ✓</span>`;
      } else if (st === "false-positive") {
        statusBadge = `<span class="pq-dropdown-status-pill fp">FP ✗</span>`;
      }

      return `
        <div class="pq-dropdown-list-row ${isCur ? "active" : ""}" data-item-id="${r.id}" data-status="${isPending ? "pending" : "triaged"}" title="Click to inspect ${fn.replace(/"/g, "&quot;")}">
          <div class="pq-dropdown-thumb">
            ${
              thumb
                ? `<img src="${thumb}" loading="lazy" alt="Thumb" />`
                : `<span class="pq-dropdown-ext">.${ext || "FILE"}</span>`
            }
          </div>
          <div class="pq-dropdown-row-body">
            <div class="pq-dropdown-row-top">
              <span class="pq-dropdown-filename">${fn}</span>
              ${isCur ? `<span class="pq-dropdown-current-badge">CURRENT</span>` : ""}
            </div>
            <div class="pq-dropdown-row-tags">
              <span class="pq-dropdown-badge ${sev}">${r.severity || "MED"}</span>
              <span class="pq-dropdown-engine">${engShort}</span>
            </div>
          </div>
          <div class="pq-dropdown-row-right">
            ${statusBadge}
          </div>
        </div>
      `;
    })
    .join("");

  return `
    <div class="pq-album-context-bar" id="pq-album-context-bar">
      <!-- Main bar with dynamic progress background -->
      <div class="pq-album-bar-main">
        <div class="pq-album-progress-bg ${isAllTriaged ? "completed" : ""}" style="width: ${progressPct}%;"></div>
        <div class="pq-album-title" title="${curFolder.replace(/"/g, "&quot;")}">
          <div class="pq-album-folder-icon">
            <svg width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z"></path></svg>
          </div>
          <div class="pq-album-event-text">
            <span>Album Event: <strong>${folderLeaf}</strong></span>
          </div>
        </div>

        <div class="pq-album-meta">
          <!-- Position in album -->
          <div class="pq-album-position-pill" title="Position of this file within this album event">
            Item <strong>${albumIdx >= 0 ? albumIdx + 1 : 1}</strong> of ${albumAnomalies.length}
          </div>

          <!-- Floating Overlay List Dropdown Wrapper -->
          <div class="pq-album-dropdown-wrapper" id="pq-album-dropdown-wrapper">
            <button type="button" class="pq-album-dropdown-trigger ${isAllTriaged ? "zero" : ""}" id="pq-album-dropdown-trigger" aria-expanded="false" title="Click to open album files list">
              <span class="pq-pending-dot ${isAllTriaged ? "zero" : ""}"></span>
              <span class="pq-album-pending-label"><strong>${albumPending.length}</strong> Pending in album</span>
              <svg class="pq-tray-chevron" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.5" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M19 9l-7 7-7-7"></path></svg>
            </button>

            <!-- Floating Overlay Actual List (Zero Widget Shift) -->
            <div class="pq-album-dropdown-overlay" id="pq-album-dropdown-overlay" style="display: none;">
              <div class="pq-dropdown-header">
                <div class="pq-dropdown-tabs" id="pq-dropdown-tabs">
                  <button type="button" class="pq-dropdown-tab-btn active" data-tab="pending">Pending (${albumPending.length})</button>
                  <button type="button" class="pq-dropdown-tab-btn" data-tab="all">All Files (${albumAnomalies.length})</button>
                  <button type="button" class="pq-dropdown-tab-btn" data-tab="triaged">Triaged (${albumTriaged})</button>
                </div>
                <button type="button" class="pq-dropdown-close-btn" id="pq-dropdown-close-btn" title="Close List">✕</button>
              </div>

              <div class="pq-dropdown-list" id="pq-dropdown-list">
                ${albumListHtml}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  `;
}

/**
 * Attach interaction events for the Floating Overlay Album Files List
 */
function attachAlbumDropdownEvents() {
  const wrapper = document.getElementById("pq-album-dropdown-wrapper");
  const triggerBtn = document.getElementById("pq-album-dropdown-trigger");
  const overlay = document.getElementById("pq-album-dropdown-overlay");
  const closeBtn = document.getElementById("pq-dropdown-close-btn");
  const tabs = document.getElementById("pq-dropdown-tabs");
  const list = document.getElementById("pq-dropdown-list");
  if (!triggerBtn || !overlay) return;

  const closeDropdown = () => {
    overlay.style.display = "none";
    triggerBtn.classList.remove("open");
    triggerBtn.setAttribute("aria-expanded", "false");
  };

  const openDropdown = () => {
    overlay.style.display = "flex";
    triggerBtn.classList.add("open");
    triggerBtn.setAttribute("aria-expanded", "true");
  };

  const toggleDropdown = () => {
    if (overlay.style.display === "none" || !overlay.style.display) {
      openDropdown();
    } else {
      closeDropdown();
    }
  };

  triggerBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    toggleDropdown();
  });

  if (closeBtn) {
    closeBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      closeDropdown();
    });
  }

  // Outside click listener
  const onDocClick = (e) => {
    if (wrapper && !wrapper.contains(e.target)) {
      closeDropdown();
    }
  };
  document.removeEventListener("click", window._pqAlbumDropdownDocClick);
  window._pqAlbumDropdownDocClick = onDocClick;
  document.addEventListener("click", onDocClick);

  // Escape key listener
  const onKeyDown = (e) => {
    if (e.key === "Escape") {
      closeDropdown();
    }
  };
  document.removeEventListener("keydown", window._pqAlbumDropdownKeyDown);
  window._pqAlbumDropdownKeyDown = onKeyDown;
  document.addEventListener("keydown", onKeyDown);

  // Filter tabs: Pending | All Files | Triaged
  if (tabs && list) {
    const applyTabFilter = (tab) => {
      tabs.querySelectorAll(".pq-dropdown-tab-btn").forEach((t) => {
        t.classList.toggle("active", t.dataset.tab === tab);
      });
      list.querySelectorAll(".pq-dropdown-list-row").forEach((row) => {
        const itemStatus = row.dataset.status;
        if (tab === "all") {
          row.style.display = "flex";
        } else if (tab === "pending") {
          row.style.display = itemStatus === "pending" ? "flex" : "none";
        } else if (tab === "triaged") {
          row.style.display = itemStatus === "triaged" ? "flex" : "none";
        }
      });
    };

    tabs.querySelectorAll(".pq-dropdown-tab-btn").forEach((tBtn) => {
      tBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        applyTabFilter(tBtn.dataset.tab);
      });
    });

    // Default to 'pending' if pending items exist, else 'all'
    const pendingCount = list.querySelectorAll(
      '.pq-dropdown-list-row[data-status="pending"]',
    ).length;
    applyTabFilter(pendingCount > 0 ? "pending" : "all");
  }

  // Clicking an item in the list
  if (list) {
    list.querySelectorAll(".pq-dropdown-list-row").forEach((row) => {
      row.addEventListener("click", (e) => {
        e.stopPropagation();
        const targetId = row.dataset.itemId;
        const pendingRows = getPendingRows();
        const pendingIdx = pendingRows.findIndex((r) => r.id === targetId);
        if (pendingIdx >= 0) {
          pendingQueueIndex = pendingIdx;
          renderPendingQueueView();
        } else {
          showToast("Item is already triaged", "info");
        }
      });
    });
  }
}

