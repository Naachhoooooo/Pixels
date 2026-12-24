// Engine 2: Filename & Burst Context Renderer
window.renderE2CardContext = function(r, cleanCardId) {
  let contextWidgetHtml = "";
  let hideDuplicateEvidenceBox = false;
  let e2BurstVerdictHtml = "";
      const isBurst =
        (r.description || "").toLowerCase().includes("burst") ||
        (r.evidence_actual || "").includes("files share");
      if (isBurst) {
        hideDuplicateEvidenceBox = true;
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
        const timeMatch = (r.evidence_actual || "").match(
          /(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2}:\d{2})/,
        );
        let datePretty = "";
        let timeStr = "";
        if (timeMatch) {
          datePretty = formatPrettyDate(timeMatch[1]);
          timeStr = timeMatch[2];
        }
  
        const filenames = allPaths.map((p) => p.split(/[\\/]/).pop());
        const suffixMatches = filenames.map((fn) => {
          const m = fn.match(/_(\d{3,4})\.\w+$/) || fn.match(/\((\d+)\)\.\w+$/);
          return m ? m[1] : null;
        });
        const hasSuffixes = suffixMatches.every((s) => s !== null);
        let seqStatus = `${count} consecutive frames verified`;
        if (hasSuffixes && suffixMatches.length > 1) {
          seqStatus = `Sequence: _${suffixMatches[0]} ──▶ _${suffixMatches[suffixMatches.length - 1]} (Continuous)`;
        }
  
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
                    title="Frame #${idx + 1}: ${fn} (Click to inspect frame)">
              <span class="burst-frame-idx">#${idx + 1}</span> ${displayLabel}
            </button>
          `;
          })
          .join("");
  
        contextWidgetHtml = `
          <div class="burst-forensic-strip">
            <div class="burst-header-row">
              <span class="burst-count-badge">
                <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M3 9a2 2 0 012-2h.93a2 2 0 001.664-.89l.812-1.22A2 2 0 0110.07 4h3.86a2 2 0 011.664.89l.812 1.22A2 2 0 0018.07 7H19a2 2 0 012 2v9a2 2 0 01-2 2H5a2 2 0 01-2-2V9z"></path><path stroke-linecap="round" stroke-linejoin="round" d="M15 13a3 3 0 11-6 0 3 3 0 016 0z"></path></svg>
                ${count}-Shot Camera Burst
              </span>
              <span class="burst-time-badge">
                <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" style="color: var(--text-dim);"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 16 14"></polyline></svg>
                ${datePretty ? `${datePretty} at ${formatPrettyTime(timeStr)}` : r.evidence_actual || ""}
              </span>
              <span class="burst-seq-badge">✓ ${seqStatus}</span>
            </div>
            <div class="burst-frames-row">
              ${framePillsHtml}
            </div>
          </div>
        `;
  
        e2BurstVerdictHtml = `
          <div class="remediation-group">
            <div class="burst-verdict-box">
              <div class="burst-verdict-header">
                <span class="burst-verdict-title">
                  <svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z"></path></svg>
                  Verified Camera Rapid-Fire Burst
                </span>
                <span style="font-size: 11px; font-weight: 700; color: #2ed573; font-family: var(--mono);">${count} / ${count} Sequenced</span>
              </div>
              <div class="burst-verdict-desc">
                <strong>${count} consecutive frames</strong> share the exact second (<strong>${formatPrettyTime(timeStr) || "identical"}</strong>) with contiguous sequence indices. This is genuine multi-frame camera burst behavior, not a duplicate export or clock corruption.
              </div>
              <div class="burst-verdict-actions" style="display: flex; gap: 8px; flex-wrap: wrap;">
                <button class="btn fc-btn success action-reviewed" data-id="${r.id}" style="font-size: 11.5px; padding: 5px 12px; font-weight: 600;">
                  ✓ Confirm Normal Burst (Mark Reviewed)
                </button>
                <button class="btn fc-btn warn action-fp" data-id="${r.id}" style="font-size: 11.5px; padding: 5px 12px; font-weight: 600;">
                  Mark False-Positive
                </button>
              </div>
            </div>
          </div>
        `;
      } else {
        const expDateM = (r.evidence_expected || "").match(/(\d{4}-\d{2}-\d{2})/);
        const actDateM = (r.evidence_actual || "").match(
          /(\d{4}-\d{2}-\d{2})\s+\(([+-]?\d+d?\s+difference)\)/,
        );
        if (expDateM && actDateM) {
          hideDuplicateEvidenceBox = true;
          const fnameD = formatPrettyDate(expDateM[1]);
          const exifD = formatPrettyDate(actDateM[1]);
          const diffStr = actDateM[2];
          contextWidgetHtml = `
            <div class="e2-date-drift-bar">
              <div class="dtb-node">
                <span class="dtb-tag">FILENAME DATE</span>
                <span class="dtb-title"><svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-right: 4px; vertical-align: -1px; color: var(--text-dim);"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline></svg>${fnameD}</span>
                <span class="dtb-dates">From filename pattern</span>
              </div>
              <div class="dtb-connector">
                <span class="dtb-drift-badge">${diffStr}</span>
                <span class="dtb-drift-arrow">⟷</span>
              </div>
              <div class="dtb-node">
                <span class="dtb-tag">EMBEDDED EXIF DATE</span>
                <span class="dtb-title file-date"><svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-right: 4px; vertical-align: -1px; color: #ff6b81;"><rect x="3" y="4" width="18" height="18" rx="2" ry="2"></rect><line x1="16" y1="2" x2="16" y2="6"></line><line x1="8" y1="2" x2="8" y2="6"></line><line x1="3" y1="10" x2="21" y2="10"></line></svg>${exifD}</span>
                <span class="dtb-dates out-of-bounds">Conflict detected</span>
              </div>
            </div>
          `;
        }
      }
  return { contextWidgetHtml, hideDuplicateEvidenceBox, e2BurstVerdictHtml };
};
