/**
 * Project Pixels - Pending Tasks Analysis Studio v3
 * Dedicated full-stage forensic workstation module for curating memory anomalies.
 */

function dispatchEngineStudioContext(r, cleanCardId) {
  let res = {};
  if (r.engine_id === "E1 Temporal Drift" && typeof window.renderE1CardContext === "function") {
    res = window.renderE1CardContext(r);
  } else if (r.engine_id === "E2 Filename/EXIF Burst" && typeof window.renderE2CardContext === "function") {
    res = window.renderE2CardContext(r, cleanCardId);
  } else if (r.engine_id === "E3 Geolocation" && typeof window.renderE3CardContext === "function") {
    res = window.renderE3CardContext(r, cleanCardId);
  } else if (r.engine_id === "E4 Folder Structure" && typeof window.renderE4CardContext === "function") {
    res = window.renderE4CardContext(r, cleanCardId);
  } else if (r.engine_id === "E5 Metadata Integrity" && typeof window.renderE5CardContext === "function") {
    res = window.renderE5CardContext(r, cleanCardId);
  } else if (r.engine_id === "E6 Sequence Break" && typeof window.renderE6CardContext === "function") {
    res = window.renderE6CardContext(r, cleanCardId);
  } else if (r.engine_id === "E7 Scattered Dates" && typeof window.renderE7CardContext === "function") {
    res = window.renderE7CardContext(r, cleanCardId);
  }
  return {
    contextWidgetHtml: res.contextWidgetHtml || "",
    hideDuplicateEvidenceBox: !!res.hideDuplicateEvidenceBox,
    verdictHtml:
      res.e2BurstVerdictHtml ||
      res.e4VerdictHtml ||
      res.e5VerdictHtml ||
      res.e6VerdictHtml ||
      "",
  };
}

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

  // Dispatch E1–E7 modular forensic widgets FIRST (also derives E4/E6 remediation_command when applicable)
  const engineCtx = dispatchEngineStudioContext(r, cleanCardId);

  // 1. Left Stage: Hero Media Viewer
  const mediaStageHtml = renderStudioMediaStage(r, cleanCardId, ext);

  // 2. Right Stage: Forensic Intelligence & Remediation Console
  const forensicStageHtml = renderStudioForensicStage(r, cleanCardId, extBadge, engineCtx);

  // 3. Full-Width Bottom Telemetry & Interactive Scrubber Band
  const telemetryBandHtml = engineCtx.contextWidgetHtml
    ? `<div class="pq-studio-telemetry-band">${engineCtx.contextWidgetHtml}</div>`
    : "";

  return `
    <div class="pq-analysis-studio finding-card ${st || ""}" id="card-${cleanCardId}">
      <div class="pq-studio-stage-grid">
        <!-- LEFT: HERO MEDIA STAGE -->
        <div class="pq-studio-media-panel">
          ${mediaStageHtml}
        </div>

        <!-- RIGHT: FORENSIC INTELLIGENCE & REMEDIATION CONSOLE -->
        <div class="pq-studio-forensic-panel">
          ${forensicStageHtml}
        </div>

        ${telemetryBandHtml}
      </div>
    </div>
  `;
}

/**
 * Render the Hero Media Viewer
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
          <img src="${escapeHtml(initialThumb)}" class="pq-studio-hero-img" loading="lazy" alt="Media Preview" />
          <div class="pq-studio-media-overlay">
            <span class="pq-studio-format-pill">.${escapeHtml(ext || "MEDIA")}</span>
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
        <span class="pq-studio-format-pill large">.${escapeHtml(ext || "FILE")}</span>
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

  return `
    <div class="pq-studio-media-wrapper">
      ${mediaViewerHtml}
    </div>
  `;
}

/**
 * Render the Forensic Intelligence & Command Console (Right Column)
 */
function renderStudioForensicStage(r, cleanCardId, extBadge, engineCtx) {
  const pathToolbarHtml = r.filepath
    ? renderPathWithButtons(r.filepath, r.related_filepaths, r.remediation_command, r.engine_id, r.evidence_actual)
    : renderFolderOnlyWithButtons(r.folder);

  const problemDesc = escapeHtml(r.description || "").replace(
    /\b(\d{4})-(\d{2})-(\d{2})\b/g,
    (m) => formatPrettyDate(m),
  );

  // Show raw Evidence Matrix only when engine widget didn't already replace it visually
  let evidenceDiffHtml = "";
  if (!engineCtx.hideDuplicateEvidenceBox && (r.evidence_expected || r.evidence_actual)) {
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

  const manualFallback = `
    <div class="remediation-group">
      <div class="remediation-item">
        <div class="remediation-label" style="color: var(--text-mid);">Manual Inspection Required</div>
        <div style="padding: 14px; background: rgba(255,255,255,0.03); border: 1px solid var(--border-soft); border-radius: var(--radius-sm); font-size: 12px; color: var(--text-mid); line-height: 1.5;">
          No automatic script needed. Review the context and mark as <strong>Reviewed</strong> or <strong>False-Positive</strong> using the action buttons in the command dock below.
        </div>
      </div>
    </div>
  `;

  const remediationHtml = renderRemediationConsoleHtml(
    r,
    cleanCardId,
    engineCtx.verdictHtml || manualFallback,
  );

  return `
    <div class="pq-studio-forensic-flow">
      <!-- 1. Header Identity: Badges -->
      <div class="pq-studio-header-strip">
        <div class="pq-studio-badges">
          <span class="badge ${escapeHtml(r.severity)}">${escapeHtml(r.severity)}</span>
          <span class="fc-engine-badge">${escapeHtml(r.engine_id)}</span>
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

      <!-- 4. Evidence Diff Matrix (shown when not superseded by dedicated telemetry) -->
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
