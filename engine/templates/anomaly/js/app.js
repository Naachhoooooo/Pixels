function setupFavicon() {
  const link = document.getElementById("app-favicon");
  const assets = window.LOGO_ASSETS || {};
  if (!link || (!assets.white && !assets.black)) return;

  const updateFavicon = () => {
    const prefersLight =
      window.matchMedia &&
      window.matchMedia("(prefers-color-scheme: light)").matches;
    link.href =
      prefersLight && assets.black ? assets.black : assets.white || assets.black;
  };

  updateFavicon();
  if (window.matchMedia) {
    const mq = window.matchMedia("(prefers-color-scheme: light)");
    if (mq.addEventListener) mq.addEventListener("change", updateFavicon);
  }
}

function formatLibraryBytes(bytes) {
  let val = Number(bytes || 0);
  if (!val || val <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB", "PB"];
  let idx = 0;
  while (val >= 1024 && idx < units.length - 1) {
    val /= 1024;
    idx++;
  }
  return `${idx === 0 ? Math.round(val) : val.toFixed(3)} ${units[idx]}`;
}

function renderLibrarySummaryCard(periodKey) {
  const lib = (window.LIBRARY_STATS && window.LIBRARY_STATS.library) || {};
  const meta = (window.LIBRARY_STATS && window.LIBRARY_STATS.metadata) || {};
  const totalFiles = Number(lib.total_files ?? meta.total ?? 0);
  const totalBytes = Number(lib.total_bytes || 0);

  const sizeEl = document.getElementById("lib-total-size");
  const filesEl = document.getElementById("lib-total-files");
  const deltaEl = document.getElementById("delta-lib-files");
  const cardEl = document.getElementById("library-size-card");

  if (sizeEl) sizeEl.textContent = totalBytes > 0 ? formatLibraryBytes(totalBytes) : "—";
  if (filesEl) filesEl.textContent = totalFiles.toLocaleString();

  const snapshots = Array.isArray(window.METRICS_HISTORY) ? window.METRICS_HISTORY : [];
  const activeWin = periodKey || (typeof historyPeriod !== "undefined" ? historyPeriod : "all");
  const filtered = typeof filterHistoryByPeriod === "function"
    ? filterHistoryByPeriod(snapshots, activeWin)
    : snapshots;
  const pts = filtered.filter((s) => typeof s.total_files === "number");

  let deltaNote = "";
  if (deltaEl) {
    if (pts.length <= 1) {
      deltaEl.className = "delta-chip neutral";
      deltaEl.textContent = "Baseline";
    } else {
      const diff = totalFiles - Number(pts[0].total_files || 0);
      if (diff === 0) {
        deltaEl.className = "delta-chip neutral";
        deltaEl.textContent = "— 0";
      } else if (diff > 0) {
        deltaEl.className = "delta-chip good";
        deltaEl.textContent = `▲ +${diff.toLocaleString()}`;
      } else {
        deltaEl.className = "delta-chip warn";
        deltaEl.textContent = `▼ ${diff.toLocaleString()}`;
      }
      if (pts.length >= 2) {
        const prev = pts[pts.length - 2];
        const lastDiff = totalFiles - Number(prev.total_files || 0);
        const lastSign = lastDiff > 0 ? `+${lastDiff.toLocaleString()}` : lastDiff.toLocaleString();
        deltaNote = `Last run: ${lastSign} files`;
      }
    }
  }

  if (cardEl && totalBytes > 0 && lib.by_category_bytes) {
    const b = lib.by_category_bytes;
    const parts = [];
    if (b.image) parts.push(`Images: ${formatLibraryBytes(b.image)}`);
    if (b.video) parts.push(`Videos: ${formatLibraryBytes(b.video)}`);
    if (b.audio) parts.push(`Audio: ${formatLibraryBytes(b.audio)}`);
    if (b.other) parts.push(`Other: ${formatLibraryBytes(b.other)}`);
    if (deltaNote) parts.push(deltaNote);
    if (parts.length) cardEl.title = `Library Footprint · ${parts.join(" | ")}`;
  }
}

function renderHomeView() {
  const stats = computeGlobalStats(ALL_ROWS);
  renderLibrarySummaryCard();
  renderPendingSortingCard();
  renderVerificationCard();
  renderCharts(stats);
}

function renderVerificationCard() {
  const v = (window.LIBRARY_STATS && window.LIBRARY_STATS.verification) || {
    folders: { total: 0, verified: 0, needs_reverification: 0, unverified: 0, pct: 0 },
    files: { total: 0, verified: 0, needs_reverification: 0, unverified: 0, pct: 0 },
  };
  const f = v.folders || { total: 0, verified: 0, needs_reverification: 0, unverified: 0, pct: 0 };
  const fl = v.files || { total: 0, verified: 0, needs_reverification: 0, unverified: 0, pct: 0 };

  const subEl = document.getElementById("verif-subtitle");
  if (subEl) {
    subEl.textContent = `${f.total.toLocaleString()} folders · ${fl.total.toLocaleString()} files tracked`;
  }

  const badgeEl = document.getElementById("verif-overall-badge");
  if (badgeEl) {
    badgeEl.textContent = `${Number(fl.pct || 0).toFixed(1)}% Files Verified`;
    badgeEl.classList.toggle("is-zero", (fl.verified || 0) === 0);
  }

  const setEl = (id, txt) => {
    const el = document.getElementById(id);
    if (el) el.textContent = txt;
  };

  setEl("verif-folders-pct", `${Number(f.pct || 0).toFixed(1)}%`);
  setEl("verif-folders-val", `${f.verified.toLocaleString()} / ${f.total.toLocaleString()}`);
  setEl(
    "verif-folders-sub",
    `${f.needs_reverification.toLocaleString()} re-verify · ${f.unverified.toLocaleString()} pending`,
  );

  setEl("verif-files-pct", `${Number(fl.pct || 0).toFixed(1)}%`);
  setEl("verif-files-val", `${fl.verified.toLocaleString()} / ${fl.total.toLocaleString()}`);
  setEl(
    "verif-files-sub",
    `${fl.needs_reverification.toLocaleString()} re-verify · ${fl.unverified.toLocaleString()} pending`,
  );
}

function renderPendingSortingCard() {
  const ps = (window.LIBRARY_STATS && window.LIBRARY_STATS.pending_sorting) || {
    root_path: "",
    total: 0,
    image: 0,
    video: 0,
    audio: 0,
    other: 0,
    folders: [],
  };

  const totalBadge = document.getElementById("ps-total-badge");
  const subtitleEl = document.getElementById("ps-root-subtitle");
  const pillsEl = document.getElementById("ps-summary-pills");
  const listEl = document.getElementById("ps-folder-list");
  if (!totalBadge || !pillsEl || !listEl) return;

  const totalFiles = ps.total || 0;
  totalBadge.textContent = `${totalFiles.toLocaleString()} ${totalFiles === 1 ? "file" : "files"}`;

  if (subtitleEl) {
    if (ps.root_path) {
      const folderUri = `pixels://folder/?${encodeURIComponent(ps.root_path)}`;
      subtitleEl.innerHTML = `<a href="${folderUri}" title="Open Organize folder in Explorer">${escapeHtml(ps.root_path)}</a>`;
    } else {
      subtitleEl.textContent = "Organize folder manual queue";
    }
  }

  let pillsHtml = `
    <span class="media-pill img">${(ps.image || 0).toLocaleString()} Images</span>
    <span class="media-pill vid">${(ps.video || 0).toLocaleString()} Videos</span>
  `;
  if ((ps.audio || 0) > 0) {
    pillsHtml += `<span class="media-pill aud">${ps.audio.toLocaleString()} Audio</span>`;
  }
  if ((ps.other || 0) > 0) {
    pillsHtml += `<span class="media-pill">${ps.other.toLocaleString()} Other</span>`;
  }
  pillsEl.innerHTML = pillsHtml;

  const folders = ps.folders || [];
  if (folders.length === 0) {
    listEl.innerHTML = `<div class="ps-empty-state">No files remaining in the Organize folder.</div>`;
    return;
  }

  listEl.innerHTML = folders
    .map((f) => {
      const pct = totalFiles > 0 ? Math.round((f.total / totalFiles) * 100) : 0;
      const folderHref = f.path
        ? `pixels://folder/?${encodeURIComponent(f.path)}`
        : "#";
      const iconSvg = f.is_root
        ? `<svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M7 21h10a2 2 0 002-2V9.414a1 1 0 00-.293-.707l-5.414-5.414A1 1 0 0012.586 3H7a2 2 0 00-2 2v14a2 2 0 002 2z"></path></svg>`
        : `<svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z"></path></svg>`;
      const rootBadge = f.is_root
        ? `<span class="ps-folder-tag">Root</span>`
        : "";
      const audioText =
        (f.audio || 0) > 0
          ? `<span>·</span><span>${f.audio.toLocaleString()} Audio</span>`
          : "";
      const otherText =
        (f.other || 0) > 0
          ? `<span>·</span><span>${f.other.toLocaleString()} Other</span>`
          : "";

      return `
        <div class="ps-folder-row">
          <div class="ps-folder-fill" style="width: ${pct}%;"></div>
          <div class="ps-folder-top">
            <a class="ps-folder-name" href="${folderHref}" title="Open ${escapeHtml(f.path || f.name)} in Explorer">
              ${iconSvg}
              <span>${escapeHtml(f.name)}</span>
              ${rootBadge}
            </a>
            <span class="ps-folder-count">${f.total.toLocaleString()} <span style="font-weight:400; color:var(--text-mid); font-size:11px;">(${pct}%)</span></span>
          </div>
          <div class="ps-folder-breakdown">
            <span>${(f.image || 0).toLocaleString()} Images</span>
            <span>·</span>
            <span>${(f.video || 0).toLocaleString()} Videos</span>
            ${audioText}
            ${otherText}
          </div>
        </div>
      `;
    })
    .join("");
}

function setupEngineHeader(engine) {
  const meta = window.ENGINE_META_PY[engine];
  document.getElementById("engine-title").textContent = meta.name;
  document.getElementById("engine-desc").textContent = meta.short;
  document.getElementById("engine-parallel").textContent = "→ " + meta.parallel;
  const toolbar = document.getElementById("engine-toolbar");
  const state = engineState[engine];

  toolbar.querySelector(".filter-controls").innerHTML = `
    <button class="btn btn-filter ${state.statusFilter === "all" ? "active" : ""}" data-filter="all">All</button>
    <button class="btn btn-filter ${state.statusFilter === "pending" ? "active" : ""}" data-filter="pending">Pending</button>
    <button class="btn btn-filter ${state.statusFilter === "reviewed" ? "active" : ""}" data-filter="reviewed">Reviewed</button>
    <button class="btn btn-filter ${state.statusFilter === "false-positive" ? "active" : ""}" data-filter="false-positive">False Positive</button>
  `;

  toolbar.querySelectorAll(".btn-filter").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      state.statusFilter = e.target.dataset.filter;
      state.page = 1;
      renderEngineView(engine);
      setupEngineHeader(engine);
    });
  });
}

function renderEngineView(engine) {
  const state = engineState[engine];
  let rows = ALL_ROWS.filter((r) => r.engine_id === engine);
  if (state.statusFilter === "pending") {
    rows = rows.filter((r) => !STATUS[r.id]);
  } else if (state.statusFilter === "reviewed") {
    rows = rows.filter((r) => STATUS[r.id] === "reviewed");
  } else if (state.statusFilter === "false-positive") {
    rows = rows.filter((r) => STATUS[r.id] === "false-positive");
  }

  rows.sort((a, b) => {
    const ia = SEVERITY_ORDER.indexOf((a.severity || "").toLowerCase());
    const ib = SEVERITY_ORDER.indexOf((b.severity || "").toLowerCase());
    return (ia >= 0 ? ia : 999) - (ib >= 0 ? ib : 999);
  });
  const total = rows.length;
  const totalPages = Math.ceil(total / PAGE_SIZE) || 1;
  if (state.page > totalPages) state.page = totalPages;
  const start = (state.page - 1) * PAGE_SIZE;
  const pageRows = rows.slice(start, start + PAGE_SIZE);
  const list = document.getElementById("findings-list");
  list.innerHTML = pageRows.map((r) => generateCardHtml(r)).join("");
  attachCardEventListeners(list, pageRows);

  document.getElementById("pager-info").textContent =
    `Showing ${total > 0 ? start + 1 : 0}-${Math.min(start + PAGE_SIZE, total)} of ${total} results`;
  renderPagination(engine, state.page, totalPages);
}

function setupTriageStateHeader() {
  document.getElementById("state-file-path-display").textContent =
    window.STATE_FILE_PATH || "None";
  const state = engineState["triage-state"];
  const toolbar = document.querySelector("#view-triage-state .filter-controls");
  const engineSelect = document.getElementById("triage-engine-select");
  if (engineSelect) {
    engineSelect.value = state.engineFilter || "all";
    engineSelect.onchange = (e) => {
      state.engineFilter = e.target.value;
      state.page = 1;
      renderTriageStateView();
    };
  }

  toolbar.querySelectorAll(".btn-filter").forEach((btn) => {
    btn.onclick = (e) => {
      toolbar
        .querySelectorAll(".btn-filter")
        .forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.statusFilter = e.target.dataset.filter;
      state.page = 1;
      renderTriageStateView();
    };
  });
}

function renderTriageStateView() {
  const state = engineState["triage-state"];

  // Build rows from GLOBAL_STATE

  let rows = Object.keys(GLOBAL_STATE).map((id) => {
    const saved = GLOBAL_STATE[id];

    // Try to enrich from ALL_ROWS if available, else use saved minimal info

    const fullRow = ALL_ROWS.find((r) => r.id === id);
    return (
      fullRow || {
        id: id,
        engine_id: saved.engine_id,
        filepath: saved.filepath || "",
        folder: saved.folder || "",
        description: saved.description,
        severity: saved.severity || "info", // Default for suppressed historicals
        thumbnail_path: saved.thumbnail_path || "",
        _isHistorical: true,
      }
    );
  });
  if (state.statusFilter === "false-positive") {
    rows = rows.filter((r) => STATUS[r.id] === "false-positive");
  } else if (state.statusFilter === "reviewed") {
    rows = rows.filter((r) => STATUS[r.id] === "reviewed");
  }

  // Populate dynamic engine counts for dropdown
  const engSelectEl = document.getElementById("triage-engine-select");
  if (engSelectEl) {
    const engineCounts = {};
    rows.forEach((r) => {
      const eid = r.engine_id || "Unknown";
      engineCounts[eid] = (engineCounts[eid] || 0) + 1;
    });

    const knownEngines = [
      "E1 Temporal Drift",
      "E2 Filename/EXIF Burst",
      "E3 Geolocation",
      "E4 Folder Structure",
      "E5 Metadata Integrity",
      "E6 Sequence Break",
      "E7 Scattered Dates",
    ];
    const curVal = state.engineFilter || "all";
    let optHtml = `<option value="all" ${curVal === "all" ? "selected" : ""}>All Engines (${rows.length})</option>`;
    knownEngines.forEach((eng) => {
      const c = engineCounts[eng] || 0;
      optHtml += `<option value="${escapeHtml(eng)}" ${curVal === eng ? "selected" : ""}>${escapeHtml(eng)} (${c})</option>`;
    });
    engSelectEl.innerHTML = optHtml;
  }

  if (state.engineFilter && state.engineFilter !== "all") {
    rows = rows.filter((r) => r.engine_id === state.engineFilter);
  }

  const total = rows.length;
  const totalPages = Math.ceil(total / PAGE_SIZE) || 1;
  if (state.page > totalPages) state.page = totalPages;
  const start = (state.page - 1) * PAGE_SIZE;
  const pageRows = rows.slice(start, start + PAGE_SIZE);
  const list = document.getElementById("triage-state-list");
  if (rows.length === 0) {
    list.innerHTML = `<div style="padding: 40px; text-align: center; color: var(--text-mid);">No saved decisions match this filter.</div>`;
  } else {
    list.innerHTML = pageRows.map((r) => generateCardHtml(r)).join("");
  }

  // Attach path expand listeners

  list.querySelectorAll(".expand-paths").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.preventDefault();
      const el = document.getElementById("related-" + btn.dataset.id);
      if (el)
        el.style.display = el.style.display === "block" ? "none" : "block";
    });
  });

  // Attach unified card listeners (reset, copy, frame switching, tabs, open)
  attachCardEventListeners(list, pageRows);

  document.getElementById("triage-pager-info").textContent =
    `Showing ${total > 0 ? start + 1 : 0}-${Math.min(start + PAGE_SIZE, total)} of ${total} results`;

  renderPagination(
    "triage-state",
    state.page,
    totalPages,
    "triage-pager-pages",
  );
}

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

    // 1. Pending Tasks Queue High-Velocity Keyboard Triage
    if (currentView === "pending-queue") {
      // Previous Task: ArrowLeft, P, or ArrowUp
      if (
        e.key === "ArrowLeft" ||
        e.key === "p" ||
        e.key === "P" ||
        e.key === "ArrowUp"
      ) {
        if (e.shiftKey) {
          const prevEngBtn = document.getElementById("pq-prev-engine-btn");
          if (prevEngBtn && !prevEngBtn.disabled) {
            e.preventDefault();
            prevEngBtn.click();
            return;
          }
        }
        const prevBtn = document.getElementById("pq-prev-btn");
        if (prevBtn && !prevBtn.disabled) {
          e.preventDefault();
          prevBtn.click();
          return;
        }
      }

      // Next Task: ArrowRight, N, or ArrowDown
      if (
        e.key === "ArrowRight" ||
        e.key === "n" ||
        e.key === "N" ||
        e.key === "ArrowDown"
      ) {
        if (e.shiftKey) {
          const nextEngBtn = document.getElementById("pq-next-engine-btn");
          if (nextEngBtn && !nextEngBtn.disabled) {
            e.preventDefault();
            nextEngBtn.click();
            return;
          }
        }
        const nextBtn = document.getElementById("pq-next-btn");
        if (nextBtn && !nextBtn.disabled) {
          e.preventDefault();
          nextBtn.click();
          return;
        }
      }

      // Switch burst frames inside multi-item task: [ and ]
      if (e.key === "[" || e.key === "]") {
        const pills = Array.from(
          document.querySelectorAll("#pq-inspector-stage .burst-frame-pill"),
        );
        if (pills.length > 1) {
          e.preventDefault();
          const activeIdx = pills.findIndex((p) =>
            p.classList.contains("primary"),
          );
          const cur = activeIdx >= 0 ? activeIdx : 0;
          const targetIdx =
            e.key === "["
              ? (cur - 1 + pills.length) % pills.length
              : (cur + 1) % pills.length;
          pills[targetIdx].click();
          return;
        }
      }
    } else if (currentView !== "heatmap") {
      // 2. Feed View: ArrowLeft/ArrowRight to switch burst frames when hovering a card
      if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
        const targetCard =
          document.querySelector(".finding-card:hover") ||
          document.activeElement?.closest(".finding-card") ||
          window.CURRENT_ACTIVE_CARD;

        if (targetCard) {
          const pills = Array.from(
            targetCard.querySelectorAll(".burst-frame-pill"),
          );
          if (pills.length > 1) {
            e.preventDefault();
            const activeIdx = pills.findIndex((p) =>
              p.classList.contains("primary"),
            );
            const cur = activeIdx >= 0 ? activeIdx : 0;
            const targetIdx =
              e.key === "ArrowLeft"
                ? (cur - 1 + pills.length) % pills.length
                : (cur + 1) % pills.length;
            pills[targetIdx].click();
            return;
          }
        }
      }
    }

    if (e.key === "h" || e.key === "H" || e.key === "?") {
      e.preventDefault();
      toggleHelp();
    } else if (e.key === "Escape") {
      toggleHelp(false);
    }
  });
}

function setupHistoryPeriodSelector() {
  const container = document.getElementById("history-period-selector");
  if (!container) return;
  container.querySelectorAll(".history-pill-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      container.querySelectorAll(".history-pill-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      historyPeriod = btn.dataset.period || "all";
      const stats = computeGlobalStats(ALL_ROWS);
      renderLibrarySummaryCard(historyPeriod);
      renderCardHistoryBackgrounds(stats, historyPeriod);
    });
  });
}

function setupThemeToggle() {
  const btn = document.getElementById("theme-toggle");
  if (!btn) return;

  function updateThemeUI(light) {
    const textEl = document.getElementById("theme-text");
    const iconEl = document.getElementById("theme-icon");
    if (textEl) textEl.textContent = light ? "Dark" : "Light";
    btn.title = light ? "Switch to Dark theme" : "Switch to Light theme";
    if (iconEl) {
      iconEl.innerHTML = light
        ? `<svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" style="flex-shrink:0;"><path stroke-linecap="round" stroke-linejoin="round" d="M20.354 15.354A9 9 0 018.646 3.646 9.003 9.003 0 0012 21a9.003 9.003 0 008.354-5.646z"></path></svg>`
        : `<svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" style="flex-shrink:0;"><circle cx="12" cy="12" r="5"></circle><path stroke-linecap="round" d="M12 1v2m0 18v2M4.22 4.22l1.42 1.42m12.72 12.72l1.42 1.42M1 12h2m18 0h2M4.22 19.78l1.42-1.42M18.36 5.64l1.42-1.42"></path></svg>`;
    }
  }

  btn.addEventListener("click", () => {
    const r = document.documentElement;
    const isLight = r.getAttribute("data-theme") === "light";
    const nextIsLight = !isLight;
    r.setAttribute("data-theme", nextIsLight ? "light" : "dark");
    updateThemeUI(nextIsLight);
    if (charts.severity) renderHomeView();
  });
}

document.addEventListener("DOMContentLoaded", init);

// ==========================================================================
// Pending Tasks Queue / Full-Screen Inspector Implementation
// ==========================================================================

function attachCardEventListeners(container, rowsSource) {
  // Track hovered/focused card for keyboard navigation
  container.querySelectorAll(".finding-card").forEach((card) => {
    card.addEventListener("mouseenter", () => {
      window.CURRENT_ACTIVE_CARD = card;
    });
    card.addEventListener("focusin", () => {
      window.CURRENT_ACTIVE_CARD = card;
    });
    card.addEventListener("click", () => {
      window.CURRENT_ACTIVE_CARD = card;
    });
  });

  // Frame pill click listener to dynamically switch preview and action buttons
  container.querySelectorAll(".burst-frame-pill").forEach((pill) => {
    pill.addEventListener("click", (e) => {
      e.stopPropagation();
      e.preventDefault();
      const card = pill.closest(".finding-card") || container;
      window.CURRENT_ACTIVE_CARD = card;
      const fileName = pill.dataset.filename;
      const filePath = pill.dataset.filepath;
      const thumbUrl = pill.dataset.thumb;
      const idx = pill.dataset.idx;

      // 1. Highlight clicked pill
      card
        .querySelectorAll(".burst-frame-pill")
        .forEach((p) => p.classList.remove("primary"));
      pill.classList.add("primary");

      // 2. Update hero filename display
      const heroNameEl = card.querySelector(".file-path-hero-name");
      if (heroNameEl) {
        heroNameEl.setAttribute("title", fileName);
        const nameText =
          heroNameEl.querySelector(".hero-name-text") ||
          heroNameEl.querySelector("span:last-child");
        if (nameText) nameText.textContent = fileName;
      }

      // 3. Update folder path row display
      let folderPath = "";
      if (filePath.includes("\\")) {
        folderPath = filePath.substring(0, filePath.lastIndexOf("\\"));
      } else if (filePath.includes("/")) {
        folderPath = filePath.substring(0, filePath.lastIndexOf("/"));
      }
      const folderRowEl = card.querySelector(".file-path-folder-row");
      if (folderRowEl && folderPath) {
        folderRowEl.setAttribute("title", folderPath);
        const folderSpan = folderRowEl.querySelector("span");
        if (folderSpan) folderSpan.textContent = folderPath + "\\";
      }

      // 4. Update extension badge
      const ext = fileName.split(".").pop();
      const extBadge = card.querySelector(".fc-ext-badge");
      if (extBadge && ext && ext.length <= 5) {
        extBadge.textContent = "." + ext.toUpperCase();
      }

      // 5. Update action buttons
      const copyFnBtn = card.querySelector(".action-copy-filename");
      if (copyFnBtn) {
        copyFnBtn.dataset.copy = fileName;
      }
      const copyPathBtn = card.querySelector(".action-copy-path");
      if (copyPathBtn) {
        copyPathBtn.dataset.copy = filePath;
      }
      const openBtn = card.querySelector(".action-open");
      if (openBtn) {
        openBtn.href = `pixels://open/?${encodeURIComponent(filePath)}`;
      }
      const propsBtn = card.querySelector(".action-props");
      if (propsBtn) {
        propsBtn.href = `pixels://props/?${encodeURIComponent(filePath)}`;
      }
      const folderBtn = card.querySelector(".action-folder");
      if (folderBtn && folderPath) {
        folderBtn.href = `pixels://folder/?${encodeURIComponent(filePath)}`;
        folderBtn.title = `Reveal in File Explorer: ${folderPath.split(/[\\/]/).pop()}`;
      }

      // 6. Update thumbnail / placeholder cleanly in both directions
      const studioMediaPanel = card.querySelector(".pq-studio-media-panel");
      if (studioMediaPanel && typeof renderStudioMediaStage === "function") {
        studioMediaPanel.innerHTML = renderStudioMediaStage(
          { filepath: filePath, thumbnail_path: thumbUrl || "" },
          pill.dataset.cardId || "",
          ext,
        );
      } else {
        const mediaRow = card.querySelector(".fc-media-context-row");
        let thumbImg =
          card.querySelector(".pq-studio-hero-img") ||
          card.querySelector(".fc-thumb-single") ||
          card.querySelector(".fc-media-context-row img");
        let thumbPlaceholder =
          card.querySelector(".pq-studio-doc-placeholder") ||
          card.querySelector(".fc-doc-thumb-placeholder");

        if (mediaRow) {
          if (thumbUrl && !thumbImg) {
            thumbImg = document.createElement("img");
            thumbImg.className = "fc-thumb-single";
            thumbImg.loading = "lazy";
            mediaRow.insertBefore(thumbImg, mediaRow.firstChild);
          }
          if (!thumbUrl && !thumbPlaceholder) {
            thumbPlaceholder = document.createElement("div");
            thumbPlaceholder.className = "fc-doc-thumb-placeholder";
            thumbPlaceholder.title = "No thumbnail available";
            thumbPlaceholder.innerHTML = `
              <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"></rect><circle cx="8.5" cy="8.5" r="1.5"></circle><polyline points="21 15 16 10 5 21"></polyline></svg>
              <span class="fc-doc-thumb-badge">.${escapeHtml((ext || "FILE").toUpperCase())}</span>
            `;
            mediaRow.insertBefore(thumbPlaceholder, mediaRow.firstChild);
          }
        }

        if (thumbUrl) {
          if (thumbImg) {
            thumbImg.src = thumbUrl;
            thumbImg.style.display = "";
          }
          if (thumbPlaceholder) thumbPlaceholder.style.display = "none";
        } else {
          if (thumbImg) thumbImg.style.display = "none";
          if (thumbPlaceholder) {
            const badge = thumbPlaceholder.querySelector(".fc-doc-thumb-badge");
            if (badge) badge.textContent = "." + (ext || "FILE").toUpperCase();
            thumbPlaceholder.style.display = "flex";
          }
        }
      }

      const pillIdxEl = pill.querySelector(".burst-frame-idx");
      const pillLabel = pillIdxEl
        ? pillIdxEl.textContent.trim()
        : `Frame #${parseInt(idx, 10) + 1}`;
      showToast(`Inspecting ${pillLabel}: ${fileName}`, "info");
    });
  });

  // Option switcher tabs
  container.querySelectorAll(".rem-tab-btn").forEach((tab) => {
    tab.addEventListener("click", (e) => {
      e.stopPropagation();
      const cardId = tab.dataset.cardId;
      const targetPaneId = tab.dataset.targetPane;
      const card = tab.closest(".finding-card") || container;
      card
        .querySelectorAll(`.rem-tab-btn[data-card-id="${cardId}"]`)
        .forEach((b) => b.classList.remove("active"));
      tab.classList.add("active");
      card
        .querySelectorAll(`#panes-${cardId} .remediation-pane`)
        .forEach((p) => (p.style.display = "none"));
      const targetPane = card.querySelector("#" + targetPaneId);
      if (targetPane) targetPane.style.display = "flex";
    });
  });

  // Attach copy listeners
  container.querySelectorAll(".copy-btn, .action-copy").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const textToCopy = btn.dataset.cmd || btn.dataset.copy;
      if (!textToCopy) return;
      navigator.clipboard.writeText(textToCopy).then(() => {
        if (btn.classList.contains("burst-frame-pill")) {
          showToast("Copied: " + textToCopy);
          return;
        }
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
    });
  });

  // Attach path expand listeners
  container.querySelectorAll(".expand-paths").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.preventDefault();
      const el = document.getElementById("related-" + btn.dataset.id);
      if (el)
        el.style.display = el.style.display === "block" ? "none" : "block";
    });
  });

  // Attach action reviewed listeners
  container.querySelectorAll(".action-reviewed").forEach((btn) => {
    btn.addEventListener("click", () => {
      const row =
        (rowsSource || []).find((x) => x.id === btn.dataset.id) ||
        ALL_ROWS.find((x) => x.id === btn.dataset.id);
      if (row) {
        const useMilestone =
          currentView === "pending-queue" &&
          typeof checkEngineCompletionMilestone === "function";
        setStatus(btn.dataset.id, "reviewed", row, { skipRender: useMilestone });
        showToast("Marked as Reviewed", "info");
        if (useMilestone) checkEngineCompletionMilestone(row.engine_id);
      }
    });
  });

  // Attach action fp listeners
  container.querySelectorAll(".action-fp").forEach((btn) => {
    btn.addEventListener("click", () => {
      const row =
        (rowsSource || []).find((x) => x.id === btn.dataset.id) ||
        ALL_ROWS.find((x) => x.id === btn.dataset.id);
      if (row) {
        const useMilestone =
          currentView === "pending-queue" &&
          typeof checkEngineCompletionMilestone === "function";
        setStatus(btn.dataset.id, "false-positive", row, { skipRender: useMilestone });
        showToast("Marked as False-Positive", "warn");
        if (useMilestone) checkEngineCompletionMilestone(row.engine_id);
      }
    });
  });

  // Attach reset listeners
  container.querySelectorAll(".action-reset").forEach((btn) => {
    btn.addEventListener("click", () => {
      const row =
        (rowsSource || []).find((x) => x.id === btn.dataset.id) ||
        ALL_ROWS.find((x) => x.id === btn.dataset.id);
      if (row) setStatus(btn.dataset.id, null, row);
      showToast("Reset review state", "info");
    });
  });
}
