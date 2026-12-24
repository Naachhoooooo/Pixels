// Engine 7: Scattered Dates Context Renderer
window.renderE7CardContext = function(r, cleanCardId) {
  let contextWidgetHtml = "";
  let hideDuplicateEvidenceBox = false;
      hideDuplicateEvidenceBox = true;
      const curFolderLeaf =
        (r.folder || "").split(/[\\/]/).pop() || "Current Album";
  
      // Parse description: "Files from 22 Dec 2019 are scattered across 2 folders. Recommend moving files to Ameerathatha Weddings"
      const descMatch = (r.description || "").match(
        /Files from (.*?) are scattered across (\d+) folders(?:\.\s+Recommend (?:moving files to|creating new folder) ([^\r\n]+?)(?:\s+and consolidating)?)?$/i,
      );
      const dateStr = descMatch ? descMatch[1] : "";
      const folderCount = descMatch ? descMatch[2] : "";
      const targetFolder =
        descMatch && descMatch[3] ? descMatch[3] : "Consolidation Target";
  
      // Parse evidence actual: "303 files across 2 folders"
      const actMatch = (r.evidence_actual || "").match(
        /(\d+)\s+files\s+across\s+(\d+)\s+folders/i,
      );
      const totalFiles = actMatch ? actMatch[1] : "";
      const allPaths = [
        r.filepath,
        ...(r.related_filepaths
          ? r.related_filepaths.split(";").filter((p) => p.trim())
          : []),
      ].filter(Boolean);
      const allThumbs = [r.thumbnail_path || "", ...(r.related_thumbnails || [])];

      const folderGroups = {};
      allPaths.forEach((fp) => {
        const fl = fp.split(/[\\/]/).slice(-2, -1)[0] || "Unknown";
        folderGroups[fl] = (folderGroups[fl] || 0) + 1;
      });
      const sourceChipsHtml = Object.entries(folderGroups)
        .sort((a, b) => b[1] - a[1])
        .map(([fl, cnt]) => {
          const isTarget = fl.toLowerCase() === targetFolder.toLowerCase();
          return `<span class="gap-detail-chip ${isTarget ? "is-target" : ""}"><strong>${cnt}</strong><span>${fl}${isTarget ? " (Target)" : ""}</span></span>`;
        })
        .join("");

      const filenames = allPaths.map((p) => p.split(/[\\/]/).pop());
      const framePillsHtml = filenames
        .map((fn, idx) => {
          const isPrimary = idx === 0;
          const displayLabel =
            fn.length > 20 ? fn.slice(0, 10) + "…" + fn.slice(-8) : fn;
          const fp = allPaths[idx] || "";
          const tb = allThumbs[idx] || "";
          const folderLeaf = fp.split(/[\\/]/).slice(-2, -1)[0] || "";
          return `
          <button type="button" class="burst-frame-pill ${isPrimary ? "primary" : ""}"
                  data-card-id="${cleanCardId}"
                  data-idx="${idx}"
                  data-filepath="${fp.replace(/"/g, "&quot;")}"
                  data-filename="${fn.replace(/"/g, "&quot;")}"
                  data-thumb="${tb.replace(/"/g, "&quot;")}"
                  title="File #${idx + 1} in [${folderLeaf}]: ${fn} (Click to inspect file &amp; thumbnail)">
            <span class="burst-frame-idx">#${idx + 1}</span> ${folderLeaf ? `<span class="scattered-folder-pill-tag" title="Source: ${folderLeaf}">${folderLeaf}</span>` : ""}${displayLabel}
          </button>
        `;
        })
        .join("");
  
      contextWidgetHtml = `
        <div class="drift-timeline-bar folder-structure-bar scattered-consolidation-bar">
          <div class="dtb-node folder-node">
            <span class="dtb-tag">SCATTERED SOURCES</span>
            <span class="dtb-title" title="${curFolderLeaf}">${curFolderLeaf}</span>
            <span class="dtb-dates" style="color: #ffa502;">${folderCount || "Multiple"} Disparate Folders</span>
          </div>
          <div class="dtb-connector">
            <span class="dtb-drift-badge sev-med">🔀 ${totalFiles || allPaths.length} SCATTERED</span>
            <span class="dtb-drift-arrow sev-med">⟷</span>
          </div>
          <div class="dtb-node date-node">
            <span class="dtb-tag">EVENT CAPTURE DATE</span>
            <span class="dtb-title" style="color: #38bdf8; font-family: var(--mono); font-size: 12.5px;">
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-right: 4px; vertical-align: -1px; color: #38bdf8;"><rect x="3" y="4" width="18" height="18" rx="2" ry="2"></rect><line x1="16" y1="2" x2="16" y2="6"></line><line x1="8" y1="2" x2="8" y2="6"></line><line x1="3" y1="10" x2="21" y2="10"></line></svg>
              ${dateStr || "Shared Day"}
            </span>
            <span class="dtb-dates" style="color: var(--text-dim); font-size: 10.5px;">Same-day event memory</span>
          </div>
          <div class="dtb-connector target-conn">
            <span class="dtb-target-badge" style="background: rgba(46, 213, 115, 0.18); color: #2ed573; border-color: rgba(46, 213, 115, 0.35);">CONSOLIDATE</span>
            <span class="dtb-drift-arrow target-arrow" style="color: #2ed573;">⟶</span>
          </div>
          <div class="dtb-node action-node">
            <span class="dtb-tag">RECOMMENDED TARGET</span>
            <span class="dtb-title" title="${targetFolder}" style="color: #2ed573; font-size: 12px;">
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-right: 4px; vertical-align: -1px; color: #2ed573;"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path></svg>
              ${targetFolder}
            </span>
            <span class="dtb-dates" style="color: var(--text-dim); font-size: 10.5px;">Target Event Album</span>
          </div>
        </div>
        <div class="burst-forensic-strip scattered-forensic-strip" style="margin-top: 6px;">
          <div class="burst-header-row">
            <span class="burst-count-badge scattered-count-badge">
              <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M8 7h12m0 0l-4-4m4 4l-4 4m0 6H4m0 0l4 4m-4-4l4-4"></path></svg>
              ${totalFiles || allPaths.length} Scattered Files Across ${folderCount || 2} Folders
            </span>
            <span class="burst-time-badge">
              <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" style="color: var(--text-dim);"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 16 14"></polyline></svg>
              Event Day: ${dateStr}
            </span>
            <span class="burst-seq-badge scattered-seq-badge">✓ Previewing ${allPaths.length} Samples</span>
          </div>
          <div class="gap-chips-row">${sourceChipsHtml}</div>
          <div class="burst-frames-row">
            ${framePillsHtml}
          </div>
        </div>
      `;

    // Thumbnails
  return { contextWidgetHtml, hideDuplicateEvidenceBox };
};
