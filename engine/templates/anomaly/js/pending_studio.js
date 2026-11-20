/**
 * Project Pixels - Pending Tasks Analysis Studio v3
 * Dedicated full-stage forensic workstation module for curating memory anomalies.
 */

function renderPendingStudioHtml(r) {
  const cleanCardId = r.id.replace(/[^a-zA-Z0-9_-]/g, "_");
  const st = STATUS[r.id];

  // Extension badge
  let ext = "";
  let extBadge = "";
  if (r.filepath) {
    ext = (r.filepath.split(".").pop() || "").toUpperCase();
    if (ext && ext.length <= 5) {
      extBadge = `<span class="fc-ext-badge">.${ext}</span>`;
    }
  }

  // 1. Left Stage: Media Stage & Chronological Timeline
  const mediaStageHtml = renderStudioMediaStage(r, cleanCardId, ext);

  // 2. Right Stage: Forensic Intelligence & Remediation Console
  const forensicStageHtml = renderStudioForensicStage(r, cleanCardId, extBadge);

  return `
    <div class="pq-analysis-studio finding-card ${st || ""}" id="card-${cleanCardId}">
      <div class="pq-studio-stage-grid">
        <!-- LEFT: HERO MEDIA & TIMELINE STAGE -->
        <div class="pq-studio-media-panel">
          ${mediaStageHtml}
        </div>

        <!-- RIGHT: FORENSIC INTELLIGENCE & REMEDIATION CONSOLE -->
        <div class="pq-studio-forensic-panel">
          ${forensicStageHtml}
        </div>
      </div>
    </div>
  `;
}

/**
 * Render the large, high-resolution media stage (360px–420px height)
 */
function renderStudioMediaStage(r, cleanCardId, ext) {
  const initialThumb =
    r.thumbnail_path ||
    (r.related_thumbnails && r.related_thumbnails.find((t) => t)) ||
    "";
  const escapedPath = r.filepath ? encodeURIComponent(r.filepath) : "";

  let mediaViewerHtml = "";
  if (initialThumb) {
    mediaViewerHtml = `
      <div class="pq-studio-hero-viewer">
        <a href="pixels://open/?${escapedPath}" title="Click to open full media in default viewer" class="pq-studio-media-link">
          <img src="${initialThumb}" class="pq-studio-hero-img" loading="lazy" alt="Media Preview" />
          <div class="pq-studio-media-overlay">
            <span class="pq-studio-format-pill">.${ext || "MEDIA"}</span>
            <span class="pq-studio-expand-hint">
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7"/></svg>
              Open
            </span>
          </div>
        </a>
      </div>
    `;
  } else if (r.filepath) {
    mediaViewerHtml = `
      <div class="pq-studio-hero-viewer pq-studio-doc-placeholder">
        <svg width="56" height="56" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"></rect><circle cx="8.5" cy="8.5" r="1.5"></circle><polyline points="21 15 16 10 5 21"></polyline></svg>
        <span class="pq-studio-format-pill large">.${ext || "FILE"}</span>
        <span style="font-size: 11px; color: var(--text-dim); margin-top: 6px;">No preview thumbnail cached</span>
      </div>
    `;
  } else {
    mediaViewerHtml = `
      <div class="pq-studio-hero-viewer pq-studio-doc-placeholder">
        <svg width="56" height="56" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path></svg>
        <span class="pq-studio-format-pill large">FOLDER</span>
      </div>
    `;
  }

  // Visual Timeline / Telemetry Strip directly beneath media
  const telemetryHtml = renderStudioTelemetry(r, cleanCardId);

  return `
    <div class="pq-studio-media-wrapper">
      ${mediaViewerHtml}
      ${telemetryHtml ? `<div class="pq-studio-media-telemetry-row">${telemetryHtml}</div>` : ""}
    </div>
  `;
}

/**
 * Render Contextual Telemetry (E1 Timeline, E2 Burst, E3 GPS, E4 Overlap, E5 Batch, E6 Gap, E7 Scattered)
 */
function renderStudioTelemetry(r, cleanCardId) {
  if (r.engine_id === "E1 Temporal Drift") {
    const expMatch = (r.evidence_expected || "").match(
      /(\d{4}-\d{2}-\d{2})\s+and\s+(\d{4}-\d{2}-\d{2})/,
    );
    const actMatch = (r.evidence_actual || "").match(
      /EXIF date is\s+(\d{4}-\d{2}-\d{2})\s+\((\d+)\s+days outside window\)(?:\s+\[Match:\s+([^\]]+)\])?/,
    );
    const curFolderLeaf =
      (r.folder || "").split(/[\\/]/).pop() || "Current Folder";
    const startD = expMatch ? formatPrettyDate(expMatch[1]) : "";
    const endD = expMatch ? formatPrettyDate(expMatch[2]) : "";
    const fileD = actMatch ? formatPrettyDate(actMatch[1]) : "";
    const driftD = actMatch ? `+${actMatch[2]}d drift` : "Drift";
    const targetLeaf = actMatch && actMatch[3] ? actMatch[3] : "";

    return `
      <div class="drift-timeline-bar pq-studio-timeline">
        <div class="dtb-node folder-node">
          <span class="dtb-tag">CURRENT ALBUM</span>
          <span class="dtb-title" title="${curFolderLeaf}">${curFolderLeaf}</span>
          <span class="dtb-dates">${startD ? startD + " – " + endD : ""}</span>
        </div>
        <div class="dtb-connector">
          <span class="dtb-drift-badge">${driftD}</span>
          <span class="dtb-drift-arrow">⟶</span>
        </div>
        <div class="dtb-node file-node">
          <span class="dtb-tag">FILE EXIF</span>
          <span class="dtb-title file-date">${fileD}</span>
          <span class="dtb-dates out-of-bounds">Out of bounds</span>
        </div>
        ${
          targetLeaf
            ? `
        <div class="dtb-connector target-conn">
          <span class="dtb-target-badge">MATCH</span>
          <span class="dtb-drift-arrow target-arrow">⟶</span>
        </div>
        <div class="dtb-node target-node">
          <span class="dtb-tag">TARGET ALBUM</span>
          <span class="dtb-title target-title" title="${targetLeaf}">${targetLeaf}</span>
          <span class="dtb-dates target-dates">Matched Event</span>
        </div>`
            : ""
        }
      </div>
    `;
  } else if (r.engine_id === "E2 Filename/EXIF Burst") {
    const isBurst =
      (r.description || "").toLowerCase().includes("burst") ||
      (r.evidence_actual || "").includes("files share");
    if (isBurst) {
      const allPaths = [
        r.filepath,
        ...(r.related_filepaths
          ? r.related_filepaths.split(";").filter((p) => p.trim())
          : []),
      ];
      const allThumbs = [
        r.thumbnail_path || "",
        ...(r.related_thumbnails || []),
      ];
      const count = allPaths.length;
      const filenames = allPaths.map((p) => p.split(/[\\/]/).pop());
      const framePillsHtml = filenames
        .map((fn, idx) => {
          const isPrimary = idx === 0;
          const displayLabel = fn.length > 22 ? fn.slice(-18) : fn;
          const fp = allPaths[idx] || "";
          const tb = allThumbs[idx] || "";
          return `
          <button type="button" class="burst-frame-pill ${isPrimary ? "primary" : ""}"
                  data-card-id="${cleanCardId}"
                  data-idx="${idx}"
                  data-filepath="${fp.replace(/"/g, "&quot;")}"
                  data-filename="${fn.replace(/"/g, "&quot;")}"
                  data-thumb="${tb.replace(/"/g, "&quot;")}"
                  title="Frame #${idx + 1}: ${fn}">
            <span class="burst-frame-idx">#${idx + 1}</span> ${displayLabel}
          </button>
        `;
        })
        .join("");

      return `
        <div class="burst-forensic-strip pq-studio-timeline">
          <div class="burst-header-row">
            <span class="burst-count-badge">
              <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M3 9a2 2 0 012-2h.93a2 2 0 001.664-.89l.812-1.22A2 2 0 0110.07 4h3.86a2 2 0 011.664.89l.812 1.22A2 2 0 0018.07 7H19a2 2 0 012 2v9a2 2 0 01-2 2H5a2 2 0 01-2-2V9z"></path><path stroke-linecap="round" stroke-linejoin="round" d="M15 13a3 3 0 11-6 0 3 3 0 016 0z"></path></svg>
              ${count}-Shot Camera Burst
            </span>
          </div>
          <div class="burst-frames-row">
            ${framePillsHtml}
          </div>
        </div>
      `;
    } else {
      const expDateM = (r.evidence_expected || "").match(/(\d{4}-\d{2}-\d{2})/);
      const actDateM = (r.evidence_actual || "").match(
        /(\d{4}-\d{2}-\d{2})\s+\(([+-]?\d+d?\s+difference)\)/,
      );
      if (expDateM && actDateM) {
        return `
          <div class="e2-date-drift-bar pq-studio-timeline">
            <div class="dtb-node">
              <span class="dtb-tag">FILENAME DATE</span>
              <span class="dtb-title">${formatPrettyDate(expDateM[1])}</span>
            </div>
            <div class="dtb-connector">
              <span class="dtb-drift-badge sev-med">${actDateM[2]}</span>
              <span class="dtb-drift-arrow sev-med">⟷</span>
            </div>
            <div class="dtb-node">
              <span class="dtb-tag">EXIF DATE</span>
              <span class="dtb-title file-date">${formatPrettyDate(actDateM[1])}</span>
            </div>
          </div>
        `;
      }
    }
  } else if (r.engine_id === "E3 Geolocation") {
    const geoMatch = (r.evidence_actual || "").match(/(-?\d+\.\d+),\s*(-?\d+\.\d+)/);
    if (geoMatch) {
      return `
        <div class="geo-context-box pq-studio-timeline">
          <div class="geo-coords-text">
            <svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M17.657 16.657L13.414 20.9a1.998 1.998 0 01-2.827 0l-4.244-4.243a8 8 0 1111.314 0z"></path><path stroke-linecap="round" stroke-linejoin="round" d="M15 11a3 3 0 11-6 0 3 3 0 016 0z"></path></svg>
            <span>Coordinates: <strong>${geoMatch[1]}, ${geoMatch[2]}</strong></span>
          </div>
          <a href="https://www.google.com/maps?q=${geoMatch[1]},${geoMatch[2]}" target="_blank" rel="noopener noreferrer" class="btn fc-btn action-gmaps">Google Maps ↗</a>
        </div>
      `;
    }
  } else if (r.engine_id === "E4 Folder Structure") {
    const matchOverlap = (r.evidence_actual || "").match(
      /Folder '([^']+)'\s+and\s+'([^']+)'\s+overlap by\s+(\d+)\s+days\s+\((\d{4}-\d{2}-\d{2})\s+to\s+(\d{4}-\d{2}-\d{2})\)/,
    );
    if (matchOverlap) {
      const leaf1 = matchOverlap[1];
      const leaf2 = matchOverlap[2];
      const overlapDays = matchOverlap[3];
      const overlapStartPretty = formatPrettyDate(matchOverlap[4]);
      const overlapEndPretty = formatPrettyDate(matchOverlap[5]);
      return `
        <div class="drift-timeline-bar folder-structure-bar overlap-timeline-bar pq-studio-timeline">
          <div class="dtb-node folder-node">
            <span class="dtb-tag">ALBUM A</span>
            <span class="dtb-title" title="${leaf1}">${leaf1}</span>
          </div>
          <div class="dtb-connector">
            <span class="dtb-drift-badge sev-med">${overlapDays}d OVERLAP</span>
            <span class="dtb-drift-arrow sev-med">⟷</span>
          </div>
          <div class="dtb-node overlap-window-node">
            <span class="dtb-tag">COLLISION WINDOW</span>
            <span class="dtb-title" style="color: #ff6b81; font-family: var(--mono); font-size: 12.5px;">${overlapStartPretty} – ${overlapEndPretty}</span>
          </div>
        </div>
      `;
    }
  }

  return "";
}

/**
 * Render the Forensic Intelligence & Command Console (Right Column)
 */
function renderStudioForensicStage(r, cleanCardId, extBadge) {
  const basename = r.filepath ? r.filepath.split(/[/\\]/).pop() : (r.filename || "");
  const folderPath = r.filepath
    ? r.filepath.substring(0, Math.max(r.filepath.lastIndexOf("\\"), r.filepath.lastIndexOf("/")))
    : (r.folder || "");

  // Path buttons
  const pathToolbarHtml = r.filepath
    ? renderPathWithButtons(r.filepath, r.related_filepaths, r.remediation_command, r.engine_id, r.evidence_actual)
    : renderFolderOnlyWithButtons(r.folder);

  // Problem statement
  const problemDesc = (r.description || "").replace(
    /\b(\d{4})-(\d{2})-(\d{2})\b/g,
    (m) => formatPrettyDate(m),
  );

  // Multi-file scrubber strip if related paths exist and not already in burst telemetry
  let relatedHtml = "";
  const isBurst =
    r.engine_id === "E2 Filename/EXIF Burst" &&
    ((r.description || "").toLowerCase().includes("burst") ||
      (r.evidence_actual || "").includes("files share"));
  if (r.related_filepaths && !isBurst) {
    const paths = r.related_filepaths.split(";").filter((p) => p.trim());
    if (paths.length > 0) {
      const allPaths = [r.filepath, ...paths].filter(Boolean);
      const allThumbs = [r.thumbnail_path || "", ...(r.related_thumbnails || [])];
      const pillsHtml = allPaths
        .map((fp, idx) => {
          const fn = fp.split(/[\\/]/).pop();
          const isPrimary = idx === 0;
          const displayLabel = fn.length > 20 ? fn.slice(0, 10) + "…" + fn.slice(-8) : fn;
          const tb = allThumbs[idx] || "";
          return `
          <button type="button" class="burst-frame-pill ${isPrimary ? "primary" : ""}"
                  data-card-id="${cleanCardId}"
                  data-idx="${idx}"
                  data-filepath="${fp.replace(/"/g, "&quot;")}"
                  data-filename="${fn.replace(/"/g, "&quot;")}"
                  data-thumb="${tb.replace(/"/g, "&quot;")}"
                  title="File #${idx + 1}: ${fn}">
            <span class="burst-frame-idx">#${idx + 1}</span> ${displayLabel}
          </button>
        `;
        })
        .join("");

      relatedHtml = `
        <div class="multi-file-strip">
          <div class="multi-file-label">
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
            INSPECT INVOLVED FILES (${allPaths.length}):
          </div>
          <div class="burst-frames-row">
            ${pillsHtml}
          </div>
        </div>
      `;
    }
  }

  // Evidence matrix
  let evidenceDiffHtml = "";
  if (r.evidence_expected || r.evidence_actual) {
    evidenceDiffHtml = `
      <div class="evidence-box pq-studio-evidence-box">
        <div class="evidence-col ev-expected">
          <span class="evidence-label">
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"></path><polyline points="22 4 12 14.01 9 11.01"></polyline></svg>
            Expected Window / Target
          </span>
          <span class="evidence-value">${formatEvidence(r.evidence_expected || "")}</span>
        </div>
        <div class="evidence-divider"></div>
        <div class="evidence-col ev-actual">
          <span class="evidence-label">
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="8" x2="12" y2="12"></line><line x1="12" y1="16" x2="12.01" y2="16"></line></svg>
            Actual Embedded Metadata
          </span>
          <span class="evidence-value">${formatEvidence(r.evidence_actual || "")}</span>
        </div>
      </div>
    `;
  }

  // Remediation Console
  const remediationHtml = renderStudioRemediationConsole(r, cleanCardId);

  return `
    <div class="pq-studio-forensic-flow">
      <!-- 1. Header Identity: Badges (NO trailing divider line!) -->
      <div class="pq-studio-header-strip">
        <div class="pq-studio-badges">
          <span class="badge ${r.severity}">${r.severity}</span>
          <span class="fc-engine-badge">${r.engine_id}</span>
          ${extBadge}
        </div>
      </div>

      <!-- 2. Path & File Identity Toolbar -->
      <div class="pq-studio-path-unit">
        ${pathToolbarHtml}
      </div>

      <!-- 3. Problem Diagnosis Callout -->
      <div class="pq-studio-problem-callout">
        <div class="pq-studio-problem-header">
          <span class="pq-studio-problem-pill">THE PROBLEM</span>
        </div>
        <div class="pq-studio-problem-text">
          ${problemDesc}
        </div>
      </div>

      <!-- 4. Evidence Diff Matrix -->
      ${evidenceDiffHtml}

      <!-- 5. Remediation Strategy & Terminal Window -->
      <div class="pq-studio-remediation-unit">
        <div class="pq-studio-rem-header">
          <span class="fc-wing-tag solution">Suggested Remediation</span>
        </div>
        ${remediationHtml}
      </div>
    </div>
  `;
}

/**
 * Render the Remediation Strategy Tabs and PowerShell Script Console
 */
function renderStudioRemediationConsole(r, cleanCardId) {
  if (!r.remediation_command) {
    return `
      <div class="remediation-group">
        <div class="remediation-item">
          <div class="remediation-label" style="color: var(--text-mid);">Manual Inspection Required</div>
          <div style="padding: 14px; background: rgba(255,255,255,0.03); border: 1px solid var(--border-soft); border-radius: var(--radius-sm); font-size: 12px; color: var(--text-mid); line-height: 1.5;">
            No automatic script needed. Review the context and mark as <strong>Reviewed</strong> or <strong>False-Positive</strong> using the action buttons in the command dock below.
          </div>
        </div>
      </div>
    `;
  }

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
        /^(exiftool|Move-Item|New-Item|Rename-Item|Remove-Item|Get-FileHash)(\s+)/i,
        '<span class="syn-cmd">$1</span>$2',
      );
      h = h.replace(/(\s-[\w]+)/g, '<span class="syn-arg">$1</span>');
      h = h.replace(/(&quot;.*?&quot;)/g, '<span class="syn-str">$1</span>');

      return `
        <div class="remediation-pane" id="pane-${cleanCardId}-${i}" style="${i > 0 && cmds.length > 1 ? "display:none;" : ""}">
          ${cmds.length === 1 ? label : ""}
          <div class="terminal-window">
            <button class="copy-btn" data-cmd="${cmd.replace(/"/g, "&quot;")}" title="Copy command to clipboard">Copy</button>
            <div class="terminal-body"><span class="syn-prompt">$</span> ${h}</div>
          </div>
        </div>
      `;
    })
    .join("");

  return `
    <div class="remediation-group">
      ${switcherBar}
      <div class="remediation-panes" id="panes-${cleanCardId}">
        ${panesHtml}
      </div>
    </div>
  `;
}
