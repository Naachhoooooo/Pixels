function generateCardHtml(r) {
  const st = STATUS[r.id];
  let cardClass = "finding-card";
  if (st) cardClass += " " + st;
  const cleanCardId = r.id.replace(/[^a-zA-Z0-9_-]/g, "_");
  const isE2Burst =
    r.engine_id === "E2 Filename/EXIF Burst" &&
    ((r.description || "").toLowerCase().includes("burst") ||
      (r.evidence_actual || "").includes("files share"));
  const isE4Overlap =
    r.engine_id === "E4 Folder Structure" &&
    (r.evidence_actual || "").includes("overlap by");
  const isE5Batch =
    r.engine_id === "E5 Metadata Integrity" &&
    ((r.description || "").toLowerCase().includes("batch-export") ||
      (r.evidence_actual || "").includes("files share"));
  const isE6CatchAll =
    r.engine_id === "E6 Sequence Break" &&
    ((r.description || "").toLowerCase().includes("gap") ||
      (r.evidence_actual || "").includes("gaps"));
  const isE7Scattered = r.engine_id === "E7 Scattered Dates";
  let relatedHtml = "";
  if (
    r.related_filepaths &&
    !isE2Burst &&
    !isE4Overlap &&
    !isE5Batch &&
    !isE6CatchAll &&
    !isE7Scattered
  ) {
    const paths = r.related_filepaths.split(";").filter((p) => p.trim());
    if (paths.length > 0) {
      const allPaths = [r.filepath, ...paths].filter(Boolean);
      const allThumbs = [
        r.thumbnail_path || "",
        ...(r.related_thumbnails || []),
      ];

      const pillsHtml = allPaths
        .map((fp, idx) => {
          const fn = fp.split(/[\\/]/).pop();
          const isPrimary = idx === 0;
          const displayLabel =
            fn.length > 20 ? fn.slice(0, 10) + "…" + fn.slice(-8) : fn;
          const tb = allThumbs[idx] || "";
          const folderLeaf = fp.split(/[\\/]/).slice(-2, -1)[0] || "";
          return `
          <button type="button" class="burst-frame-pill ${isPrimary ? "primary" : ""}"
                  data-card-id="${cleanCardId}"
                  data-idx="${idx}"
                  data-filepath="${fp.replace(/"/g, "&quot;")}"
                  data-filename="${fn.replace(/"/g, "&quot;")}"
                  data-thumb="${tb.replace(/"/g, "&quot;")}"
                  title="${folderLeaf ? `[${folderLeaf}] ` : ""}${fn} (Click to inspect frame &amp; thumbnail)">
            <span class="burst-frame-idx">#${idx + 1}</span> ${displayLabel}
          </button>
        `;
        })
        .join("");

      relatedHtml = `
        <div class="multi-file-strip">
          <div class="multi-file-label">
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-right: 4px; vertical-align: -1px; color: #38bdf8;"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
            INSPECT INVOLVED FILES (${allPaths.length}):
          </div>
          <div class="burst-frames-row">
            ${pillsHtml}
          </div>
        </div>
      `;
    }
  }

  // Extension badge
  let extBadge = "";
  if (r.filepath) {
    const ext = r.filepath.split(".").pop();
    if (ext && ext.length <= 5) {
      extBadge = `<span class="fc-ext-badge">.${ext.toUpperCase()}</span>`;
    }
  }

  // Context widgets for E1-E7 (Modular Engine Context Dispatch)
  let contextWidgetHtml = "";
  let hideDuplicateEvidenceBox = false;
  let e2BurstVerdictHtml = "";
  let e4VerdictHtml = "";
  let e5VerdictHtml = "";
  let e6VerdictHtml = "";

  if (r.engine_id === "E1 Temporal Drift" && typeof window.renderE1CardContext === "function") {
    const res = window.renderE1CardContext(r);
    contextWidgetHtml = res.contextWidgetHtml || "";
    hideDuplicateEvidenceBox = res.hideDuplicateEvidenceBox || false;
  } else if (r.engine_id === "E2 Filename/EXIF Burst" && typeof window.renderE2CardContext === "function") {
    const res = window.renderE2CardContext(r, cleanCardId);
    contextWidgetHtml = res.contextWidgetHtml || "";
    hideDuplicateEvidenceBox = res.hideDuplicateEvidenceBox || false;
    e2BurstVerdictHtml = res.e2BurstVerdictHtml || "";
  } else if (r.engine_id === "E3 Geolocation" && typeof window.renderE3CardContext === "function") {
    const res = window.renderE3CardContext(r);
    contextWidgetHtml = res.contextWidgetHtml || "";
    hideDuplicateEvidenceBox = res.hideDuplicateEvidenceBox || false;
  } else if (r.engine_id === "E4 Folder Structure" && typeof window.renderE4CardContext === "function") {
    const res = window.renderE4CardContext(r, cleanCardId);
    contextWidgetHtml = res.contextWidgetHtml || "";
    hideDuplicateEvidenceBox = res.hideDuplicateEvidenceBox || false;
    e4VerdictHtml = res.e4VerdictHtml || "";
  } else if (r.engine_id === "E5 Metadata Integrity" && typeof window.renderE5CardContext === "function") {
    const res = window.renderE5CardContext(r, cleanCardId);
    contextWidgetHtml = res.contextWidgetHtml || "";
    hideDuplicateEvidenceBox = res.hideDuplicateEvidenceBox || false;
    e5VerdictHtml = res.e5VerdictHtml || "";
  } else if (r.engine_id === "E6 Sequence Break" && typeof window.renderE6CardContext === "function") {
    const res = window.renderE6CardContext(r, cleanCardId);
    contextWidgetHtml = res.contextWidgetHtml || "";
    hideDuplicateEvidenceBox = res.hideDuplicateEvidenceBox || false;
    e6VerdictHtml = res.e6VerdictHtml || "";
  } else if (r.engine_id === "E7 Scattered Dates" && typeof window.renderE7CardContext === "function") {
    const res = window.renderE7CardContext(r, cleanCardId);
    contextWidgetHtml = res.contextWidgetHtml || "";
    hideDuplicateEvidenceBox = res.hideDuplicateEvidenceBox || false;
  }

  let thumbHtml = "";
  let studioThumbHtml = "";
  const initialThumb =
    r.thumbnail_path ||
    (r.related_thumbnails && r.related_thumbnails.find((t) => t)) ||
    "";
  if (initialThumb) {
    thumbHtml = `<img src="${initialThumb}" class="fc-thumb-single" loading="lazy">`;
    studioThumbHtml = `
      <div class="pq-studio-thumb-wrap">
        <img src="${initialThumb}" class="pq-studio-thumb-img" loading="lazy" title="Media Preview">
      </div>
    `;
  } else if (r.related_thumbnails && r.related_thumbnails.length > 0) {
    thumbHtml = `
      <div class="fc-thumbs-row" style="display:flex; flex-wrap:wrap; gap:5px; max-width: 120px;">
        ${r.related_thumbnails
          .slice(0, 4)
          .map((t) =>
            t
              ? `<img src="${t}" style="width:55px; height:55px; object-fit:cover; border-radius:4px;" loading="lazy">`
              : "",
          )
          .join("")}
      </div>
    `;
    studioThumbHtml = `
      <div class="pq-studio-thumb-wrap">
        <img src="${r.related_thumbnails[0]}" class="pq-studio-thumb-img" loading="lazy">
      </div>
    `;
  } else if (r.engine_id === "E4 Folder Structure") {
    if (r.filepath) {
      const ext = (r.filepath.split(".").pop() || "DOC").toUpperCase();
      thumbHtml = `
        <div class="fc-doc-thumb-placeholder">
          <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="9" y1="13" x2="15" y2="13"></line><line x1="9" y1="17" x2="13" y2="17"></line></svg>
          <span class="fc-doc-thumb-badge">.${ext}</span>
        </div>
      `;
      studioThumbHtml = `
        <div class="pq-studio-thumb-wrap pq-studio-thumb-placeholder">
          <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="9" y1="13" x2="15" y2="13"></line><line x1="9" y1="17" x2="13" y2="17"></line></svg>
          <span class="fc-doc-thumb-badge" style="margin-top: 6px;">.${ext}</span>
        </div>
      `;
    } else {
      thumbHtml = `
        <div class="fc-doc-thumb-placeholder folder-placeholder">
          <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path></svg>
          <span class="fc-doc-thumb-badge">FOLDER</span>
        </div>
      `;
      studioThumbHtml = `
        <div class="pq-studio-thumb-wrap pq-studio-thumb-placeholder">
          <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path></svg>
          <span class="fc-doc-thumb-badge" style="margin-top: 6px;">FOLDER</span>
        </div>
      `;
    }
  } else if (r.filepath) {
    const ext = (r.filepath.split(".").pop() || "FILE").toUpperCase();
    const isHistorical = r._isHistorical;
    thumbHtml = `
      <div class="fc-doc-thumb-placeholder ${isHistorical ? "historical-placeholder" : ""}" title="${isHistorical ? "Historical record: file moved, renamed, or not present at scanned path" : "No thumbnail available"}">
        <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"></rect><circle cx="8.5" cy="8.5" r="1.5"></circle><polyline points="21 15 16 10 5 21"></polyline></svg>
        <span class="fc-doc-thumb-badge">.${ext}</span>
      </div>
    `;
    studioThumbHtml = `
      <div class="pq-studio-thumb-wrap pq-studio-thumb-placeholder">
        <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"></rect><circle cx="8.5" cy="8.5" r="1.5"></circle><polyline points="21 15 16 10 5 21"></polyline></svg>
        <span class="fc-doc-thumb-badge" style="margin-top: 6px;">.${ext}</span>
      </div>
    `;
  }

  // Remediation Section with Option Switcher Tabs
  let remHtml = "";
  if (r.remediation_command) {
    const cmds = r.remediation_command.split("|||");
    let switcherBar = "";
    if (cmds.length > 1) {
      switcherBar = `
        <div class="rem-switcher-bar">
          ${cmds
            .map((cmdStr, i) => {
              const m = cmdStr.trim().match(/^\[(.*?)\]/);
              const lbl = m ? m[1] : `Option ${String.fromCharCode(65 + i)}`;
              const isRec = i === 0;
              return `
              <button class="rem-tab-btn ${i === 0 ? "active" : ""}" data-target-pane="pane-${cleanCardId}-${i}" data-card-id="${cleanCardId}">
                ${isRec ? '<span class="rem-tab-badge rec">Recommended</span>' : ""}
                <span class="rem-tab-title">${lbl}</span>
              </button>
            `;
            })
            .join("")}
        </div>
      `;
    }

    const panesHtml = cmds
      .map((cmdStr, i) => {
        let label = "";
        let cmd = cmdStr.trim();
        const match = cmd.match(/^\[(.*?)\]\s*(.*)/);
        if (match) {
          label = `<div class="remediation-label">${match[1]}</div>`;
          cmd = match[2];
        }

        let h = cmd
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;");
        h = h.replace(
          /^(exiftool|Move-Item|New-Item|Rename-Item|Remove-Item)(\s+)/i,
          '<span class="syn-cmd">$1</span>$2',
        );
        h = h.replace(/(\s-[\w]+)/g, '<span class="syn-arg">$1</span>');
        h = h.replace(/(&quot;.*?&quot;)/g, '<span class="syn-str">$1</span>');
        return `
        <div class="remediation-pane" id="pane-${cleanCardId}-${i}" style="${i > 0 && cmds.length > 1 ? "display:none;" : ""}">
          ${cmds.length === 1 ? label : ""}
          <div class="terminal-window">
            <button class="copy-btn" data-cmd="${cmd.replace(/"/g, "&quot;")}">Copy</button>
            <div class="terminal-body"><span class="syn-prompt">$</span> ${h}</div>
          </div>
        </div>
      `;
      })
      .join("");

    remHtml = `
      <div class="remediation-group">
        ${switcherBar}
        <div class="remediation-panes" id="panes-${cleanCardId}">
          ${panesHtml}
        </div>
      </div>
    `;
  }

  let quickFixBtn = "";
  if (r.remediation_command) {
    const rawCmds = r.remediation_command.split("|||");
    const cleanCmds = rawCmds.map((c) => {
      const match = c.trim().match(/^\[(.*?)\]\s*(.*)/);
      return match ? match[2] : c.trim();
    });
    const fullScript = cleanCmds.join(" ; ");
    quickFixBtn = `<button class="btn fc-btn info action-copy" data-copy="${fullScript.replace(/"/g, "&quot;")}"><svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" style="margin-right: 4px;"><path stroke-linecap="round" stroke-linejoin="round" d="M8 5H6a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2v-1M8 5a2 2 0 002 2h2a2 2 0 002-2M8 5a2 2 0 012-2h2a2 2 0 012 2m0 0h2a2 2 0 012 2v3m2 4H10m0 0l3-3m-3 3l3 3"></path></svg> Copy Fix</button>`;
  }

  let actionHtml = "";
  if (!st) {
    actionHtml = `
      ${quickFixBtn}
      <button class="btn fc-btn success action-reviewed" data-id="${r.id}">Mark Reviewed</button>
      <button class="btn fc-btn warn action-fp" data-id="${r.id}">Mark False-Positive</button>
    `;
  } else {
    actionHtml = `
      ${quickFixBtn}
      <button class="btn fc-btn action-reset" data-id="${r.id}">Reset</button>
    `;
  }



  return `
    <div class="${cardClass}" id="card-${cleanCardId}">
      <div class="fc-header">
        <div class="fc-badges">
          <span class="badge ${r.severity}">${r.severity}</span>
          <span class="fc-engine-badge">${r.engine_id}</span>
          ${extBadge}
        </div>
        <div class="fc-actions">
          ${actionHtml}
        </div>
      </div>
      <div class="fc-grid-two-wing">
        <!-- LEFT WING: THE PROBLEM & CONTEXT -->
        <div class="fc-wing fc-wing-problem">
          <div class="fc-wing-header">
            <span class="fc-wing-tag problem">The Problem</span>
          </div>
          <h3 class="fc-title" style="margin: 0 0 6px 0;">${(r.description || "").replace(/\b(\d{4})-(\d{2})-(\d{2})\b/g, (m) => formatPrettyDate(m))}</h3>
          <div class="fc-paths">
            ${r.filepath ? renderPathWithButtons(r.filepath, r.related_filepaths, r.remediation_command, r.engine_id, r.evidence_actual) : renderFolderOnlyWithButtons(r.folder)}
            ${relatedHtml}
          </div>
        </div>
        <!-- RIGHT WING: THE SOLUTION & ACTIONS -->
        <div class="fc-wing fc-wing-solution">
          <div class="fc-wing-header">
            <span class="fc-wing-tag solution">Suggested Remediation</span>
          </div>
          ${
            remHtml
              ? remHtml
              : e2BurstVerdictHtml
                ? e2BurstVerdictHtml
                : e4VerdictHtml
                  ? e4VerdictHtml
                  : e5VerdictHtml
                    ? e5VerdictHtml
                    : e6VerdictHtml
                      ? e6VerdictHtml
                      : `
            <div class="remediation-group">
              <div class="remediation-item">
                <div class="remediation-label" style="color: var(--text-mid);">Manual Review / Inspection</div>
                <div style="padding: 12px; background: rgba(255,255,255,0.03); border: 1px solid var(--border-soft); border-radius: var(--radius-sm); font-size: 12px; color: var(--text-mid); line-height: 1.5;">
                  No automatic script needed. Review the context and mark as <strong>Reviewed</strong> or <strong>False-Positive</strong>.
                </div>
              </div>
            </div>
          `
          }
        </div>
      </div>
      <!-- FULL-WIDTH EVIDENCE & CONTEXT STRIP (Spans 100% width, reusing remaining space) -->
      ${
        thumbHtml || contextWidgetHtml
          ? `
      <div class="fc-media-context-row full-width">
        ${thumbHtml}
        <div class="fc-context-col">
          ${contextWidgetHtml}
        </div>
      </div>`
          : ""
      }

      ${
        !hideDuplicateEvidenceBox && (r.evidence_expected || r.evidence_actual)
          ? `
      <div class="evidence-box">
        <div class="evidence-col ev-expected">
          <span class="evidence-label">
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"></path><polyline points="22 4 12 14.01 9 11.01"></polyline></svg>
            Expected
          </span>
          <span class="evidence-value">${formatEvidence(r.evidence_expected || "")}</span>
        </div>
        <div class="evidence-divider"></div>
        <div class="evidence-col ev-actual">
          <span class="evidence-label">
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="8" x2="12" y2="12"></line><line x1="12" y1="16" x2="12.01" y2="16"></line></svg>
            Actual
          </span>
          <span class="evidence-value">${formatEvidence(r.evidence_actual || "")}</span>
        </div>
      </div>`
          : ""
      }
    </div>
  `;
}

function renderPagination(engine, current, total, targetId = "pager-pages") {
  const p = document.getElementById(targetId);
  if (total <= 1) {
    p.innerHTML = "";
    return;
  }

  let html = "";
  if (current > 1)
    html += `<button class="page-btn" data-p="${current - 1}">Prev</button>`;
  let start = Math.max(1, current - 2);
  let end = Math.min(total, current + 2);
  for (let i = start; i <= end; i++) {
    html += `<button class="page-btn ${i === current ? "active" : ""}" data-p="${i}">${i}</button>`;
  }

  if (current < total)
    html += `<button class="page-btn" data-p="${current + 1}">Next</button>`;
  p.innerHTML = html;

  p.querySelectorAll(".page-btn").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      engineState[engine].page = parseInt(e.target.dataset.p, 10);
      if (engine === "triage-state") {
        renderTriageStateView();
      } else {
        renderEngineView(engine);
      }
    });
  });
}