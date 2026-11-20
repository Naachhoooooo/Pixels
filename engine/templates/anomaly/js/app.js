function renderHomeView() {
  const stats = computeGlobalStats(ALL_ROWS);

  document.getElementById("stat-total").textContent =
    stats.total.toLocaleString();

  document.getElementById("stat-pending").textContent =
    stats.pending.toLocaleString();

  document.getElementById("stat-reviewed").textContent =
    stats.reviewed.toLocaleString();

  document.getElementById("stat-high").textContent =
    stats.sev.high.toLocaleString();

  document.getElementById("stat-medium").textContent =
    stats.sev.medium.toLocaleString();

  document.getElementById("stat-low").textContent = (
    stats.sev.low + stats.sev.info
  ).toLocaleString();
  renderCharts(stats);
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
    return (
      SEVERITY_ORDER.indexOf(a.severity) - SEVERITY_ORDER.indexOf(b.severity)
    );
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
    `Showing ${start + 1}-${Math.min(start + PAGE_SIZE, total)} of ${total} results`;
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
        filepath: saved.filepath,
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
      "E6 Sequence Breaks",
      "E7 Scattered Dates",
    ];
    const curVal = state.engineFilter || "all";
    let optHtml = `<option value="all" ${curVal === "all" ? "selected" : ""}>All Engines (${rows.length})</option>`;
    knownEngines.forEach((eng) => {
      const c = engineCounts[eng] || 0;
      optHtml += `<option value="${eng}" ${curVal === eng ? "selected" : ""}>${eng} (${c})</option>`;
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
    const tag = document.activeElement
      ? document.activeElement.tagName.toLowerCase()
      : "";
    if (
      tag === "input" ||
      tag === "textarea" ||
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
    } else {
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

      // 6. Update thumbnail
      const thumbImg =
        card.querySelector(".pq-studio-hero-img") ||
        card.querySelector(".fc-thumb-single") ||
        card.querySelector(".fc-media-context-row img");
      const thumbPlaceholder =
        card.querySelector(".pq-studio-doc-placeholder") ||
        card.querySelector(".fc-doc-thumb-placeholder");
      if (thumbImg) {
        if (thumbUrl) {
          thumbImg.src = thumbUrl;
          thumbImg.style.display = "";
          if (thumbPlaceholder) thumbPlaceholder.style.display = "none";
        } else {
          thumbImg.style.display = "none";
          if (thumbPlaceholder) thumbPlaceholder.style.display = "flex";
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
      if (row) setStatus(btn.dataset.id, "reviewed", row);
      showToast("Marked as Reviewed", "info");
      if (currentView === "pending-queue") renderPendingQueueView();
    });
  });

  // Attach action fp listeners
  container.querySelectorAll(".action-fp").forEach((btn) => {
    btn.addEventListener("click", () => {
      const row =
        (rowsSource || []).find((x) => x.id === btn.dataset.id) ||
        ALL_ROWS.find((x) => x.id === btn.dataset.id);
      if (row) setStatus(btn.dataset.id, "false-positive", row);
      showToast("Marked as False-Positive", "warn");
      if (currentView === "pending-queue") renderPendingQueueView();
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
      if (currentView === "pending-queue") renderPendingQueueView();
    });
  });
}
