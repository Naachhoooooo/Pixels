// Engine 5: Metadata Integrity Context Renderer
window.renderE5CardContext = function(r, cleanCardId) {
  let contextWidgetHtml = "";
  let hideDuplicateEvidenceBox = false;
  let e5VerdictHtml = "";
      hideDuplicateEvidenceBox = true;
      const isBatch =
        (r.description || "").toLowerCase().includes("batch-export") ||
        (r.evidence_actual || "").includes("files share");
      if (isBatch) {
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
        let seqStatus = `${count} files at exact same second`;
        if (hasSuffixes && suffixMatches.length > 1) {
          seqStatus = `Sequence: _${suffixMatches[0]} ──▶ _${suffixMatches[suffixMatches.length - 1]} (Contiguous)`;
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
                    title="File #${idx + 1}: ${fn} (Click to inspect file &amp; thumbnail)">
              <span class="burst-frame-idx">#${idx + 1}</span> ${displayLabel}
            </button>
          `;
          })
          .join("");
  
        contextWidgetHtml = `
          <div class="burst-forensic-strip batch-forensic-strip">
            <div class="burst-header-row">
              <span class="burst-count-badge batch-count-badge">
                <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M13 10V3L4 14h7v7l9-11h-7z"></path></svg>
                ${count}-Item Batch Export
              </span>
              <span class="burst-time-badge">
                <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" style="color: var(--text-dim);"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 16 14"></polyline></svg>
                ${datePretty ? `${datePretty} at ${formatPrettyTime(timeStr)}` : r.evidence_actual || ""}
              </span>
              <span class="burst-seq-badge batch-seq-badge">⚡ ${seqStatus}</span>
            </div>
            <div class="burst-frames-row">
              ${framePillsHtml}
            </div>
          </div>
        `;
  
        e5VerdictHtml = `
          <div class="remediation-group">
            <div class="burst-verdict-box batch-verdict-box">
              <div class="burst-verdict-header">
                <span class="burst-verdict-title" style="color: #ffa502;">
                  <svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M13 10V3L4 14h7v7l9-11h-7z"></path></svg>
                  Suspicious Batch-Export Fingerprint
                </span>
                <span class="batch-count-status">${count} / ${count} Identical Timestamp</span>
              </div>
              <div class="burst-verdict-desc">
                <strong>${count} consecutive media files</strong> share the exact second (<strong>${datePretty ? `${datePretty} at ${formatPrettyTime(timeStr)}` : r.evidence_actual || ""}</strong>). This indicates automated batch download (WhatsApp, Google Photos, cloud export) or camera burst lacking subsecond EXIF metadata.
              </div>
              <div class="burst-verdict-actions" style="display: flex; gap: 8px; flex-wrap: wrap;">
                <button class="btn fc-btn success action-reviewed" data-id="${r.id}" style="font-size: 11.5px; padding: 5px 12px; font-weight: 600;">
                  ✓ Confirm Batch Artifact (Mark Reviewed)
                </button>
                <button class="btn fc-btn warn action-fp" data-id="${r.id}" style="font-size: 11.5px; padding: 5px 12px; font-weight: 600;">
                  Mark False-Positive
                </button>
              </div>
            </div>
          </div>
        `;
      } else {
        // 3-Way Date Verification / Chronological Conflict
        const exifMatch = (r.evidence_actual || "").match(
          /EXIF is\s+(\d{4}-\d{2}-\d{2})/,
        );
        const folderMatch = (r.evidence_actual || "").match(
          /folder\s+\((\d{4}-\d{2}-\d{2})\s+to\s+(\d{4}-\d{2}-\d{2})\)/,
        );
        const fileMatch = (r.evidence_actual || "").match(
          /file\s+\((\d{4}-\d{2}-\d{2})\)/,
        );
        const curFolderLeaf =
          (r.folder || "").split(/[\\/]/).pop() || "Folder Window";
        const exifD = exifMatch ? formatPrettyDate(exifMatch[1]) : "";
        const folderD = folderMatch
          ? `${formatPrettyDate(folderMatch[1])} – ${formatPrettyDate(folderMatch[2])}`
          : "";
        const fileD = fileMatch ? formatPrettyDate(fileMatch[1]) : "";
  
        contextWidgetHtml = `
          <div class="drift-timeline-bar e5-tri-date-bar">
            ${
              fileD
                ? `
            <div class="dtb-node">
              <span class="dtb-tag">FILENAME DATE</span>
              <span class="dtb-title"><svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-right: 4px; vertical-align: -1px; color: var(--text-dim);"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline></svg>${fileD}</span>
              <span class="dtb-dates">Filename pattern</span>
            </div>
            <div class="dtb-connector">
              <span class="dtb-drift-badge sev-med">CONFLICT</span>
              <span class="dtb-drift-arrow sev-med">⟷</span>
            </div>`
                : ""
            }
            <div class="dtb-node folder-node">
              <span class="dtb-tag">FOLDER WINDOW</span>
              <span class="dtb-title" title="${curFolderLeaf}">${curFolderLeaf}</span>
              <span class="dtb-dates">${folderD || "Chronological span"}</span>
            </div>
            <div class="dtb-connector">
              <span class="dtb-drift-badge sev-high">OUT OF BOUNDS</span>
              <span class="dtb-drift-arrow sev-high">⟷</span>
            </div>
            <div class="dtb-node file-node">
              <span class="dtb-tag">EMBEDDED EXIF</span>
              <span class="dtb-title file-date"><svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-right: 4px; vertical-align: -1px; color: #ff6b81;"><rect x="3" y="4" width="18" height="18" rx="2" ry="2"></rect><line x1="16" y1="2" x2="16" y2="6"></line><line x1="8" y1="2" x2="8" y2="6"></line><line x1="3" y1="10" x2="21" y2="10"></line></svg>${exifD}</span>
              <span class="dtb-dates out-of-bounds">Conflict detected</span>
            </div>
          </div>
        `;
      }
  return { contextWidgetHtml, hideDuplicateEvidenceBox, e5VerdictHtml };
};
