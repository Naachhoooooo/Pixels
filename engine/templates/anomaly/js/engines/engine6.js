// Engine 6: Sequence Break & Catch-All Gaps Context Renderer
window.renderE6CardContext = function(r, cleanCardId) {
  let contextWidgetHtml = "";
  let hideDuplicateEvidenceBox = false;
  let e6VerdictHtml = "";
      hideDuplicateEvidenceBox = true;
      const isCatchAll =
        (r.description || "").toLowerCase().includes("gap") ||
        (r.evidence_actual || "").includes("gaps");
      const isScreenshot = (r.description || "")
        .toLowerCase()
        .includes("screenshot");
      const curFolderLeaf = (r.folder || "").split(/[\\/]/).pop() || "Folder";
      if (isCatchAll) {
        const allPaths = [
          r.filepath,
          ...(r.related_filepaths
            ? r.related_filepaths.split(";").filter((p) => p.trim())
            : []),
        ].filter(Boolean);
        const allThumbs = [
          r.thumbnail_path || "",
          ...(r.related_thumbnails || []),
        ];
        const count = allPaths.length;
        const match = (r.evidence_actual || "").match(
          /(\d+)\s+files\s+span\s+(\d+)d\s+with\s+(\d+)\s+gaps(?:\s+\[(.*)\])?/i,
        );
        const totalFiles = match ? match[1] : count;
        const spanDays = match ? match[2] : "";
        const gapCount = match ? match[3] : "";
        const rawGapsStr = match && match[4] ? match[4] : "";
        const spanYears = spanDays
          ? (parseInt(spanDays, 10) / 365.25).toFixed(1)
          : "";

        // Parse gap chips: "17d gap (2020-10-14 to 2020-11-01)"
        const parsedGaps = [];
        const gapRegex = /(\d+d)\s+gap\s+\((\d{4}-\d{2}-\d{2})\s+to\s+(\d{4}-\d{2}-\d{2})\)/gi;
        let gm;
        while ((gm = gapRegex.exec(rawGapsStr)) !== null) {
          parsedGaps.push({
            dur: gm[1],
            start: formatPrettyDate(gm[2]),
            end: formatPrettyDate(gm[3]),
          });
        }
        const gapsChipHtml = parsedGaps.length
          ? `
          <div class="gap-chips-row">
            ${parsedGaps
              .map(
                (g) => `
              <span class="gap-detail-chip">
                <strong>${g.dur}</strong>
                <span>${g.start} &rarr; ${g.end}</span>
              </span>
            `,
              )
              .join("")}
            ${
              gapCount && parseInt(gapCount, 10) > parsedGaps.length
                ? `<span class="gap-detail-chip muted">+${parseInt(gapCount, 10) - parsedGaps.length} more gaps</span>`
                : ""
            }
          </div>
        `
          : "";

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
                    title="Boundary Frame #${idx + 1}: ${fn} (Click to inspect file &amp; thumbnail)">
              <span class="burst-frame-idx">#${idx + 1}</span> ${displayLabel}
            </button>
          `;
          })
          .join("");
  
        contextWidgetHtml = `
          <div class="burst-forensic-strip gap-forensic-strip">
            <div class="burst-header-row">
              <span class="burst-count-badge gap-count-badge">
                <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z"></path></svg>
                Catch-All Album (${totalFiles} Files)
              </span>
              <span class="burst-time-badge">
                <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" style="color: var(--text-dim);"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 16 14"></polyline></svg>
                ${spanDays ? `${spanDays} Days Span (${spanYears} Years)` : r.evidence_actual || ""}
              </span>
              <span class="burst-seq-badge gap-seq-badge">⚡ ${gapCount || count} Major Timeline Gaps (&gt;14d)</span>
            </div>
            ${gapsChipHtml}
            <div class="burst-frames-row">
              ${framePillsHtml}
            </div>
          </div>
        `;
  
        e6VerdictHtml = `
          <div class="remediation-group">
            <div class="burst-verdict-box gap-verdict-box">
              <div class="burst-verdict-header">
                <span class="burst-verdict-title" style="color: #ffa502;">
                  <svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z"></path></svg>
                  Discontinuous Catch-All Timeline
                </span>
                <span class="gap-count-status">${gapCount || "Multiple"} Gaps Detected</span>
              </div>
              <div class="burst-verdict-desc">
                Album <strong>${curFolderLeaf}</strong> contains <strong>${totalFiles} files</strong> spanning <strong>${spanDays ? `${spanDays} days` : "multiple years"}</strong> with <strong>${gapCount || "multiple"} chronological breaks (&gt;14 days)</strong>. Event albums should represent a contiguous memory window. Consider splitting this catch-all folder into discrete event folders.
              </div>
              <div class="burst-verdict-actions" style="display: flex; gap: 8px; flex-wrap: wrap;">
                <button class="btn fc-btn success action-reviewed" data-id="${r.id}" style="font-size: 11.5px; padding: 5px 12px; font-weight: 600;">
                  ✓ Confirm Catch-All Album (Mark Reviewed)
                </button>
                <button class="btn fc-btn warn action-fp" data-id="${r.id}" style="font-size: 11.5px; padding: 5px 12px; font-weight: 600;">
                  Mark False-Positive
                </button>
              </div>
            </div>
          </div>
        `;
      } else if (isScreenshot) {
        const ext = (r.filepath || "").split(".").pop() || "PNG";
        const shotSub = r.folder
          ? `${r.folder.replace(/[\\/]$/, "")}\\Screenshots`
          : "Screenshots";
        if (!r.remediation_command && r.filepath) {
          r.remediation_command = `[Option A: Move to Screenshots subfolder] New-Item -ItemType Directory -Force -Path "${shotSub}" ; Move-Item -LiteralPath "${r.filepath}" -Destination "${shotSub}\\"`;
        }
  
        contextWidgetHtml = `
          <div class="drift-timeline-bar folder-structure-bar screenshot-leak-bar">
            <div class="dtb-node folder-node">
              <span class="dtb-tag">HOST CAMERA ROLL</span>
              <span class="dtb-title" title="${curFolderLeaf}">${curFolderLeaf}</span>
              <span class="dtb-dates" style="color: #2ed573;">Camera media timeline</span>
            </div>
            <div class="dtb-connector">
              <span class="dtb-drift-badge sev-low">LEAK DETECTED</span>
              <span class="dtb-drift-arrow sev-low">⟷</span>
            </div>
            <div class="dtb-node intruder-node">
              <span class="dtb-tag">SCREENSHOT INTRUDER</span>
              <span class="dtb-title" style="color: #38bdf8; font-family: var(--mono); font-size: 12.5px;">
                <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-right: 4px; vertical-align: -1px; color: #38bdf8;"><rect x="2" y="3" width="20" height="14" rx="2" ry="2"></rect><line x1="8" y1="21" x2="16" y2="21"></line><line x1="12" y1="17" x2="12" y2="21"></line></svg>
                Screenshot (.${ext.toUpperCase()})
              </span>
              <span class="dtb-dates" style="color: var(--text-dim); font-size: 10.5px;">Non-camera media</span>
            </div>
            <div class="dtb-connector target-conn">
              <span class="dtb-target-badge" style="background: rgba(56, 189, 248, 0.18); color: #38bdf8; border-color: rgba(56, 189, 248, 0.35);">ISOLATE</span>
              <span class="dtb-drift-arrow target-arrow" style="color: #38bdf8;">⟶</span>
            </div>
            <div class="dtb-node action-node">
              <span class="dtb-tag">RECOMMENDED ACTION</span>
              <span class="dtb-title" style="color: #38bdf8; font-size: 12px;">Move to Screenshots</span>
              <span class="dtb-dates" style="color: var(--text-dim); font-size: 10.5px;">Keep camera roll pure</span>
            </div>
          </div>
        `;
      }
  return { contextWidgetHtml, hideDuplicateEvidenceBox, e6VerdictHtml };
};
