// Integrated Top 100 Folder Risk Heatmap (Zero external dependencies, live-synced with ALL_ROWS & STATUS)

let hmActiveEngine = "all";
let hmTopLimit = 100;
let hmSizeScale = "sqrt";    // 'sqrt' | 'linear' | 'count'
let hmColorMode = "severity"; // 'severity' | 'heat'
let hmScope = "pending";     // 'pending' | 'all'
let hmSearchQuery = "";
let hmSelectedFolder = null;
let hmCurrentFolders = [];
let hmLastLaidOut = [];
let hmFocusPane = "list";    // 'list' | 'treemap'
let hmControlsBound = false;

const HM_ENGINES = [
  { key: "all", short: "All", color: "#3b82f6" },
  { key: "E5 Metadata Integrity", short: "E5 Integrity", color: "#ff4757" },
  { key: "E2 Filename/EXIF Burst", short: "E2 Burst", color: "#ffa502" },
  { key: "E1 Temporal Drift", short: "E1 Drift", color: "#eccc68" },
  { key: "E6 Sequence Break", short: "E6 Sequence", color: "#a855f7" },
  { key: "E3 Geolocation", short: "E3 Geo", color: "#00d2d3" },
  { key: "E7 Scattered Dates", short: "E7 Scattered", color: "#3b82f6" },
  { key: "E4 Folder Structure", short: "E4 Structure", color: "#2ed573" },
];

function isOrganizeFolder(folderPath) {
  if (!folderPath) return false;
  const parts = String(folderPath).replace(/\\/g, "/").split("/");
  return parts.some((p) => p.trim().toLowerCase() === "organize");
}

function getHeatmapSourceRows() {
  return ALL_ROWS.filter((r) => {
    if (isOrganizeFolder(r.folder)) return false;
    return hmScope === "pending" ? !STATUS[r.id] : true;
  });
}

function aggregateHeatmapFolders(sourceRows) {
  const filtered =
    hmActiveEngine === "all"
      ? sourceRows
      : sourceRows.filter((r) => r.engine_id === hmActiveEngine);
  const map = new Map();

  for (const r of filtered) {
    const fpath = (r.folder || "").trim();
    if (!fpath) continue;
    let entry = map.get(fpath);
    if (!entry) {
      const norm = fpath.replace(/\\/g, "/").replace(/\/+$/, "");
      const parts = norm.split("/");
      const leaf = parts.pop() || fpath;
      const parent = parts.pop() || "";
      entry = {
        path: fpath,
        leaf,
        parent,
        high: 0,
        med: 0,
        low: 0,
        total: 0,
        risk: 0,
        engines: {},
      };
      map.set(fpath, entry);
    }
    entry.total++;
    const sev = (r.severity || "low").toLowerCase();
    if (sev === "high") {
      entry.high++;
      entry.risk += 10;
    } else if (sev === "medium") {
      entry.med++;
      entry.risk += 5;
    } else {
      entry.low++;
      entry.risk += 1;
    }
    entry.engines[r.engine_id] = (entry.engines[r.engine_id] || 0) + 1;
  }

  const list = Array.from(map.values()).sort(
    (a, b) => b.risk - a.risk || b.total - a.total || a.path.localeCompare(b.path),
  );
  const top = list.slice(0, hmTopLimit);
  const leafCounts = {};
  top.forEach((x) => {
    leafCounts[x.leaf] = (leafCounts[x.leaf] || 0) + 1;
  });
  top.forEach((x, idx) => {
    x.rank = idx + 1;
    x.isDupName = leafCounts[x.leaf] > 1;
  });
  return { top, allCount: list.length };
}

function squarifyHeatmap(items, x, y, w, h) {
  if (!items.length || w <= 0 || h <= 0) return [];
  const totalWeight = items.reduce((s, d) => s + d.weight, 0);
  if (totalWeight <= 0) return [];
  const scaled = items.map((d) => ({ ...d, area: (d.weight / totalWeight) * (w * h) }));
  const rects = [];

  function worstRatio(row, side) {
    if (!row.length) return Infinity;
    let sum = 0;
    let maxA = 0;
    let minA = Infinity;
    for (const r of row) {
      sum += r.area;
      if (r.area > maxA) maxA = r.area;
      if (r.area < minA) minA = r.area;
    }
    const s2 = side * side;
    return Math.max((s2 * maxA) / (sum * sum), (sum * sum) / (s2 * minA));
  }

  let rem = scaled.slice();
  let cx = x;
  let cy = y;
  let cw = w;
  let ch = h;
  while (rem.length > 0) {
    const shortSide = Math.min(cw, ch);
    const row = [rem[0]];
    let i = 1;
    while (i < rem.length) {
      const nextRow = row.concat([rem[i]]);
      if (worstRatio(nextRow, shortSide) <= worstRatio(row, shortSide)) {
        row.push(rem[i]);
        i++;
      } else break;
    }
    rem = rem.slice(i);

    const rowArea = row.reduce((s, d) => s + d.area, 0);
    if (cw >= ch) {
      const rw = rowArea / ch;
      let ry = cy;
      for (const d of row) {
        const rh = rw > 0 ? d.area / rw : 0;
        rects.push({ ...d, rx: cx, ry, rw, rh });
        ry += rh;
      }
      cx += rw;
      cw -= rw;
    } else {
      const rh = rowArea / cw;
      let rx = cx;
      for (const d of row) {
        const rw = rh > 0 ? d.area / rh : 0;
        rects.push({ ...d, rx, ry: cy, rw, rh });
        rx += rw;
      }
      cy += rh;
      ch -= rh;
    }
  }
  return rects;
}

function heatmapTileColor(d, maxRisk) {
  if (hmColorMode === "heat") {
    const t = Math.min(1, Math.sqrt(d.risk / Math.max(1, maxRisk)));
    if (t < 0.5) {
      const k = t * 2;
      return `rgb(${Math.round(29 + (217 - 29) * k)},${Math.round(78 + (119 - 78) * k)},${Math.round(216 + (6 - 216) * k)})`;
    }
    const k = (t - 0.5) * 2;
    return `rgb(${Math.round(217 + (220 - 217) * k)},${Math.round(119 + (38 - 119) * k)},${Math.round(6 + (38 - 6) * k)})`;
  }
  if (d.high > 0) {
    const intensity = Math.min(1, 0.35 + (d.high / Math.max(1, d.total)) * 0.65);
    return `rgb(${Math.round(170 + 62 * intensity)}, ${Math.round(35 + 15 * (1 - intensity))}, ${Math.round(52 + 12 * (1 - intensity))})`;
  }
  if (d.med > 0) {
    const intensity = Math.min(1, 0.35 + (d.risk / Math.max(1, maxRisk)) * 0.65);
    return `rgb(${Math.round(165 + 52 * intensity)}, ${Math.round(95 + 30 * intensity)}, 18)`;
  }
  const blueBoost = Math.min(1, 0.25 + (d.risk / Math.max(1, maxRisk)) * 0.75);
  return `rgb(${Math.round(28 + 18 * blueBoost)}, ${Math.round(78 + 42 * blueBoost)}, ${Math.round(168 + 60 * blueBoost)})`;
}

function renderHeatmapEnginePills(sourceRows) {
  const wrap = document.getElementById("hm-engine-pills");
  if (!wrap) return;
  wrap.innerHTML = HM_ENGINES.map((eng) => {
    const cnt =
      eng.key === "all"
        ? sourceRows.length
        : sourceRows.filter((r) => r.engine_id === eng.key).length;
    return `<button class="hm-ctrl-btn ${hmActiveEngine === eng.key ? "active" : ""}" data-eng="${escapeHtml(eng.key)}">
      <span class="hm-dot" style="background:${eng.color}"></span>
      <span>${escapeHtml(eng.short)}</span>
      <span class="hm-cnt-chip">${cnt.toLocaleString()}</span>
    </button>`;
  }).join("");
  wrap.querySelectorAll(".hm-ctrl-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      hmActiveEngine = btn.dataset.eng;
      hmSelectedFolder = null;
      renderRiskHeatmapView();
    });
  });
}

function getVisibleHeatmapFolders() {
  const q = hmSearchQuery.trim().toLowerCase();
  return q
    ? hmCurrentFolders.filter((f) => f.path.toLowerCase().includes(q))
    : hmCurrentFolders;
}

function selectHeatmapFolder(folderPath, scrollRow = true) {
  if (!folderPath) return;
  hmSelectedFolder = folderPath;
  const item = hmCurrentFolders.find((x) => x.path === folderPath) || null;

  const stage = document.getElementById("hm-treemap-stage");
  if (stage) {
    stage.querySelectorAll(".tm-tile").forEach((tile) => {
      tile.classList.toggle("selected", tile.dataset.path === folderPath);
    });
  }

  const listEl = document.getElementById("hm-leader-list");
  if (listEl) {
    let targetRow = null;
    listEl.querySelectorAll(".hm-leader-row").forEach((row) => {
      const match = row.dataset.path === folderPath;
      row.classList.toggle("selected", match);
      if (match) targetRow = row;
    });
    if (scrollRow && targetRow && typeof targetRow.scrollIntoView === "function") {
      targetRow.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
  }

  renderHeatmapInspector(item);
}

function setHeatmapFocusPane(pane) {
  hmFocusPane = pane === "treemap" ? "treemap" : "list";
  const mapCard = document.getElementById("hm-treemap-card");
  const listCard = document.getElementById("hm-sidebar-card");
  const mapBadge = document.getElementById("hm-pane-map-badge");
  const listBadge = document.getElementById("hm-pane-list-badge");
  if (mapCard) mapCard.classList.toggle("hm-pane-focused", hmFocusPane === "treemap");
  if (listCard) listCard.classList.toggle("hm-pane-focused", hmFocusPane === "list");
  if (mapBadge) mapBadge.classList.toggle("active", hmFocusPane === "treemap");
  if (listBadge) listBadge.classList.toggle("active", hmFocusPane === "list");
}

function findSpatialTreemapNeighbor(direction) {
  if (!hmLastLaidOut || hmLastLaidOut.length === 0) return null;
  const cur = hmLastLaidOut.find((t) => t.path === hmSelectedFolder);
  if (!cur) return hmLastLaidOut[0].path;

  const curCx = cur.rx + cur.rw / 2;
  const curCy = cur.ry + cur.rh / 2;
  const curLeft = cur.rx;
  const curRight = cur.rx + cur.rw;
  const curTop = cur.ry;
  const curBot = cur.ry + cur.rh;

  let bestPath = null;
  let bestScore = Infinity;

  for (const cand of hmLastLaidOut) {
    if (cand.path === cur.path) continue;
    const cx = cand.rx + cand.rw / 2;
    const cy = cand.ry + cand.rh / 2;
    const candLeft = cand.rx;
    const candRight = cand.rx + cand.rw;
    const candTop = cand.ry;
    const candBot = cand.ry + cand.rh;

    let primaryDist = 0;
    let edgeGap = 0;
    let perpDist = 0;
    let hasOverlap = false;

    if (direction === "right" || direction === "left") {
      primaryDist = direction === "right" ? cx - curCx : curCx - cx;
      if (primaryDist <= 1) continue;
      edgeGap = direction === "right" ? Math.max(0, candLeft - curRight) : Math.max(0, curLeft - candRight);
      const overlap = Math.min(curBot, candBot) - Math.max(curTop, candTop);
      hasOverlap = overlap > 2;
      perpDist = Math.abs(cy - curCy);
    } else {
      primaryDist = direction === "down" ? cy - curCy : curCy - cy;
      if (primaryDist <= 1) continue;
      edgeGap = direction === "down" ? Math.max(0, candTop - curBot) : Math.max(0, curTop - candBot);
      const overlap = Math.min(curRight, candRight) - Math.max(curLeft, candLeft);
      hasOverlap = overlap > 2;
      perpDist = Math.abs(cx - curCx);
    }

    const score = edgeGap * 4.0 + primaryDist + perpDist * (hasOverlap ? 0.4 : 4.0);
    if (score < bestScore) {
      bestScore = score;
      bestPath = cand.path;
    }
  }
  return bestPath;
}

function renderRiskHeatmapTreemap() {
  const stage = document.getElementById("hm-treemap-stage");
  if (!stage) return;
  const rect = stage.getBoundingClientRect();
  if (!rect.width || !rect.height) return;

  const visible = getVisibleHeatmapFolders();

  if (visible.length === 0) {
    hmLastLaidOut = [];
    stage.innerHTML = `<div style="display:flex;align-items:center;justify-content:center;height:100%;color:var(--text-mid);font-size:13px;">No folders match current filter.</div>`;
    return;
  }

  const maxRisk = visible[0].risk || 1;
  const weighted = visible.map((f) => ({
    ...f,
    weight:
      hmSizeScale === "linear"
        ? f.risk
        : hmSizeScale === "count"
          ? f.total
          : Math.sqrt(f.risk),
  }));

  const laidOut = squarifyHeatmap(weighted, 0, 0, rect.width, rect.height);
  hmLastLaidOut = laidOut;
  const tooltip = document.getElementById("tm-tooltip");

  stage.innerHTML = laidOut
    .map((d) => {
      const bg = heatmapTileColor(d, maxRisk);
      const isSel = hmSelectedFolder === d.path;
      const showLabel = d.rw >= 52 && d.rh >= 26;
      const showMeta = d.rw >= 88 && d.rh >= 54;
      const showParent = d.isDupName && d.parent && d.rw >= 95 && d.rh >= 68;
      const rankChip =
        d.rank <= 10 && d.rw >= 62 && d.rh >= 36
          ? `<span class="tm-rank">#${d.rank}</span>`
          : "";

      return `<div class="tm-tile ${isSel ? "selected" : ""}"
                   data-path="${escapeHtml(d.path)}"
                   style="left:${d.rx.toFixed(1)}px; top:${d.ry.toFixed(1)}px; width:${Math.max(1, d.rw).toFixed(1)}px; height:${Math.max(1, d.rh).toFixed(1)}px; background:${bg};">
        ${
          showLabel
            ? `<div class="tm-tile-top">
          <div style="min-width:0;">
            <div class="tm-name">${escapeHtml(d.leaf)}</div>
            ${showParent ? `<div class="tm-parent">${escapeHtml(d.parent)}</div>` : ""}
          </div>
          ${rankChip}
        </div>`
            : ""
        }
        ${showMeta ? `<div class="tm-meta"><span>${d.total} items</span><span>· Risk ${d.risk}</span></div>` : ""}
      </div>`;
    })
    .join("");

  stage.querySelectorAll(".tm-tile").forEach((tile) => {
    const path = tile.dataset.path;
    const item = visible.find((x) => x.path === path);
    tile.addEventListener("click", () => {
      setHeatmapFocusPane("treemap");
      selectHeatmapFolder(path, true);
    });
    if (tooltip) {
      tile.addEventListener("mousemove", (e) => {
        if (!item) return;
        tooltip.style.display = "block";
        tooltip.innerHTML = `
          <div class="tt-title">#${item.rank} ${escapeHtml(item.leaf)}</div>
          <div class="tt-path">${escapeHtml(item.path)}</div>
          <div class="tt-grid">
            <span style="color:#ff6b81">High: ${item.high}</span>
            <span style="color:#ffa502">Med: ${item.med}</span>
            <span style="color:#60a5fa">Low: ${item.low}</span>
            <span>Risk: ${item.risk}</span>
          </div>
        `;
        const tx = Math.min(window.innerWidth - 350, e.clientX + 14);
        const ty = Math.min(window.innerHeight - 110, e.clientY + 14);
        tooltip.style.left = tx + "px";
        tooltip.style.top = ty + "px";
      });
      tile.addEventListener("mouseleave", () => {
        tooltip.style.display = "none";
      });
    }
  });
}

function renderHeatmapInspector(item) {
  const box = document.getElementById("hm-inspector-box");
  if (!box) return;
  if (!item) {
    box.innerHTML = `<div style="color:var(--text-mid);font-size:12px;">Click any treemap tile or leaderboard row to inspect and triage its anomalies.</div>`;
    return;
  }

  const hPct = (item.high / Math.max(1, item.total)) * 100;
  const mPct = (item.med / Math.max(1, item.total)) * 100;
  const lPct = (item.low / Math.max(1, item.total)) * 100;
  const engHtml = Object.entries(item.engines)
    .sort((a, b) => b[1] - a[1])
    .map(([e, c]) => {
      const short = (HM_ENGINES.find((x) => x.key === e) || {}).short || e;
      return `<span class="hm-eng-mini" data-eng="${escapeHtml(e)}" title="Filter heatmap to ${escapeHtml(e)}">${escapeHtml(short)}: ${c}</span>`;
    })
    .join("");

  const pendingInFolder = ALL_ROWS.filter(
    (r) =>
      r.folder === item.path &&
      !STATUS[r.id] &&
      (hmActiveEngine === "all" || r.engine_id === hmActiveEngine),
  ).length;

  box.innerHTML = `
    <div class="hm-insp-head">
      <div>
        <h3 class="hm-insp-title">#${item.rank} ${escapeHtml(item.leaf)}</h3>
        <div class="hm-insp-path">${escapeHtml(item.path)}</div>
      </div>
      <span class="hm-insp-score-badge">Risk ${item.risk}</span>
    </div>
    <div class="hm-insp-sev-bar">
      <div style="width:${hPct}%; background:var(--sev-high);"></div>
      <div style="width:${mPct}%; background:var(--sev-medium);"></div>
      <div style="width:${lPct}%; background:var(--sev-low);"></div>
    </div>
    <div class="hm-insp-stats-row">
      <span class="hm-stat-tag h">${item.high} High</span>
      <span class="hm-stat-tag m">${item.med} Med</span>
      <span class="hm-stat-tag l">${item.low} Low/Info</span>
      <span style="color:var(--text-mid); font-size:11px; align-self:center;">${item.total} total anomalies</span>
    </div>
    <div class="hm-insp-engines">${engHtml}</div>
    <div class="hm-insp-actions">
      <a href="pixels://folder/?${encodeURIComponent(item.path)}" class="hm-btn-action hm-btn-open">Open Folder</a>
      <button type="button" class="hm-btn-action hm-btn-triage" id="hm-triage-folder-btn" ${pendingInFolder === 0 ? "disabled style='opacity:0.5;cursor:not-allowed;'" : ""}>
        ${pendingInFolder > 0 ? `Triage ${pendingInFolder} Pending →` : "All Items Triaged ✓"}
      </button>
    </div>
  `;

  box.querySelectorAll(".hm-eng-mini").forEach((el) => {
    el.addEventListener("click", () => {
      hmActiveEngine = el.dataset.eng;
      renderRiskHeatmapView();
    });
  });

  const triageBtn = document.getElementById("hm-triage-folder-btn");
  if (triageBtn && pendingInFolder > 0) {
    triageBtn.addEventListener("click", () => {
      pendingFolderFilter = item.path;
      pendingEngineFilter = hmActiveEngine;
      pendingQueueIndex = 0;
      const tip = document.getElementById("tm-tooltip");
      if (tip) tip.style.display = "none";
      setupSidebar();
      navigateTo("pending-queue");
    });
  }
}

function renderHeatmapLeaderboard() {
  const listEl = document.getElementById("hm-leader-list");
  if (!listEl) return;
  const q = hmSearchQuery.trim().toLowerCase();
  const visible = q
    ? hmCurrentFolders.filter((f) => f.path.toLowerCase().includes(q))
    : hmCurrentFolders;

  listEl.innerHTML = visible
    .map((f) => {
      const riskColor =
        f.high > 0
          ? "var(--sev-high)"
          : f.med > 0
            ? "var(--sev-medium)"
            : "var(--sev-low)";
      return `<div class="hm-leader-row ${hmSelectedFolder === f.path ? "selected" : ""}" data-path="${escapeHtml(f.path)}">
        <div class="hm-l-rank">#${f.rank}</div>
        <div class="hm-l-main">
          <div class="hm-l-name">${escapeHtml(f.leaf)}</div>
          <div class="hm-l-sub">${escapeHtml(f.parent || f.path)}</div>
        </div>
        <div class="hm-l-right">
          <span class="hm-l-risk" style="color:${riskColor}">Risk ${f.risk}</span>
          <span class="hm-l-counts">${f.total} items · ${f.high ? f.high + "H " : ""}${f.med ? f.med + "M " : ""}${f.low ? f.low + "L" : ""}</span>
        </div>
      </div>`;
    })
    .join("");

  listEl.querySelectorAll(".hm-leader-row").forEach((row) => {
    row.addEventListener("click", () => {
      setHeatmapFocusPane("list");
      selectHeatmapFolder(row.dataset.path, false);
    });
  });
}

function bindHeatmapControlsOnce() {
  if (hmControlsBound) return;
  hmControlsBound = true;

  document.querySelectorAll("#hm-limit-group .hm-seg-btn").forEach((b) => {
    b.addEventListener("click", () => {
      document.querySelectorAll("#hm-limit-group .hm-seg-btn").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      hmTopLimit = parseInt(b.dataset.limit, 10);
      renderRiskHeatmapView();
    });
  });

  document.querySelectorAll("#hm-scale-group .hm-seg-btn").forEach((b) => {
    b.addEventListener("click", () => {
      document.querySelectorAll("#hm-scale-group .hm-seg-btn").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      hmSizeScale = b.dataset.scale;
      renderRiskHeatmapTreemap();
    });
  });

  document.querySelectorAll("#hm-color-group .hm-seg-btn").forEach((b) => {
    b.addEventListener("click", () => {
      document.querySelectorAll("#hm-color-group .hm-seg-btn").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      hmColorMode = b.dataset.color;
      renderRiskHeatmapTreemap();
    });
  });

  document.querySelectorAll("#hm-scope-group .hm-seg-btn").forEach((b) => {
    b.addEventListener("click", () => {
      document.querySelectorAll("#hm-scope-group .hm-seg-btn").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      hmScope = b.dataset.scope;
      renderRiskHeatmapView();
    });
  });

  const searchInput = document.getElementById("hm-folder-search");
  if (searchInput) {
    searchInput.addEventListener("input", (e) => {
      hmSearchQuery = e.target.value;
      renderRiskHeatmapTreemap();
      renderHeatmapLeaderboard();
    });
  }

  const mapBadge = document.getElementById("hm-pane-map-badge");
  if (mapBadge) {
    mapBadge.addEventListener("click", () => setHeatmapFocusPane("treemap"));
  }
  const listBadge = document.getElementById("hm-pane-list-badge");
  if (listBadge) {
    listBadge.addEventListener("click", () => setHeatmapFocusPane("list"));
  }

  window.addEventListener("resize", () => {
    if (currentView === "heatmap") renderRiskHeatmapTreemap();
  });

  document.addEventListener("keydown", (e) => {
    if (currentView !== "heatmap") return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;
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

    if (e.key === "Tab") {
      e.preventDefault();
      setHeatmapFocusPane(hmFocusPane === "list" ? "treemap" : "list");
      return;
    }

    const visible = getVisibleHeatmapFolders();
    if (visible.length === 0) return;

    const curIdx = visible.findIndex((f) => f.path === hmSelectedFolder);
    const activeIdx = curIdx >= 0 ? curIdx : 0;

    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (hmFocusPane === "treemap") {
        const neighbor = findSpatialTreemapNeighbor("down");
        if (neighbor) selectHeatmapFolder(neighbor, true);
      } else {
        const nextIdx = Math.min(visible.length - 1, activeIdx + 1);
        selectHeatmapFolder(visible[nextIdx].path, true);
      }
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      if (hmFocusPane === "treemap") {
        const neighbor = findSpatialTreemapNeighbor("up");
        if (neighbor) selectHeatmapFolder(neighbor, true);
      } else {
        const prevIdx = Math.max(0, activeIdx - 1);
        selectHeatmapFolder(visible[prevIdx].path, true);
      }
    } else if (e.key === "ArrowRight") {
      e.preventDefault();
      setHeatmapFocusPane("treemap");
      const neighbor = findSpatialTreemapNeighbor("right");
      if (neighbor) selectHeatmapFolder(neighbor, true);
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      setHeatmapFocusPane("treemap");
      const neighbor = findSpatialTreemapNeighbor("left");
      if (neighbor) selectHeatmapFolder(neighbor, true);
    } else if (e.key === "PageDown") {
      e.preventDefault();
      setHeatmapFocusPane("list");
      const nextIdx = Math.min(visible.length - 1, activeIdx + 10);
      selectHeatmapFolder(visible[nextIdx].path, true);
    } else if (e.key === "PageUp") {
      e.preventDefault();
      setHeatmapFocusPane("list");
      const prevIdx = Math.max(0, activeIdx - 10);
      selectHeatmapFolder(visible[prevIdx].path, true);
    } else if (e.key === "Home") {
      e.preventDefault();
      selectHeatmapFolder(visible[0].path, true);
    } else if (e.key === "End") {
      e.preventDefault();
      selectHeatmapFolder(visible[visible.length - 1].path, true);
    } else if (e.key === "Enter" && tag !== "button" && tag !== "a") {
      const triageBtn = document.getElementById("hm-triage-folder-btn");
      if (triageBtn && !triageBtn.disabled) {
        e.preventDefault();
        triageBtn.click();
      }
    }
  });
}

function renderRiskHeatmapView() {
  bindHeatmapControlsOnce();
  const sourceRows = getHeatmapSourceRows();
  const { top, allCount } = aggregateHeatmapFolders(sourceRows);
  hmCurrentFolders = top;

  if (!hmSelectedFolder || !hmCurrentFolders.some((x) => x.path === hmSelectedFolder)) {
    hmSelectedFolder = hmCurrentFolders[0]?.path || null;
  }
  const selItem = hmCurrentFolders.find((x) => x.path === hmSelectedFolder) || null;

  const shownAnoms = hmCurrentFolders.reduce((s, x) => s + x.total, 0);
  const shownHigh = hmCurrentFolders.reduce((s, x) => s + x.high, 0);
  const shownRisk = hmCurrentFolders.reduce((s, x) => s + x.risk, 0);

  const elShown = document.getElementById("hm-kpi-shown");
  const elAnoms = document.getElementById("hm-kpi-anoms");
  const elHigh = document.getElementById("hm-kpi-high");
  const elScore = document.getElementById("hm-kpi-score");
  const elHeading = document.getElementById("hm-tm-heading");

  if (elShown) elShown.textContent = `${hmCurrentFolders.length} / ${allCount}`;
  if (elAnoms) elAnoms.textContent = shownAnoms.toLocaleString();
  if (elHigh) elHigh.textContent = shownHigh.toLocaleString();
  if (elScore) elScore.textContent = shownRisk.toLocaleString();
  if (elHeading) elHeading.textContent = `Top ${hmCurrentFolders.length} Folders by Risk (${allCount} affected total)`;

  renderHeatmapEnginePills(sourceRows);
  requestAnimationFrame(() => renderRiskHeatmapTreemap());
  renderHeatmapInspector(selItem);
  renderHeatmapLeaderboard();
  setHeatmapFocusPane(hmFocusPane);
}
