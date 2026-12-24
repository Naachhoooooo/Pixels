// Engine 4: Folder Structure Context Renderer
window.renderE4CardContext = function(r, cleanCardId) {
  let contextWidgetHtml = "";
  let hideDuplicateEvidenceBox = false;
  let e4VerdictHtml = "";
      hideDuplicateEvidenceBox = true;
      const matchMix = (r.evidence_actual || "").match(
        /(document|archive|audio|other)\s+mixed into\s+(\d+)\s+media files/i,
      );
      const matchOverlap = (r.evidence_actual || "").match(
        /'(.*?)'\s+and\s+'(.*?)'\s+overlap\s+by\s+(\d+)d\s+\((.*?)\s+to\s+(.*?)\)/i,
      );
      const matchThin = (r.evidence_actual || "").match(
        /Only\s+(\d+)\s+files\s+\(log-z=([-\d.]+)\)/i,
      );
      const isDeep =
        (r.description || "").toLowerCase().includes("deep nesting") ||
        (r.evidence_actual || "").toLowerCase().includes("deep structure");
      const curFolderLeaf = (r.folder || "").split(/[\\/]/).pop() || "Album";
      const parentFolder =
        (r.folder || "").replace(/\\/g, "/").split("/").slice(0, -1).pop() ||
        "Parent Directory";
      if (matchMix) {
        const cat = matchMix[1];
        const mediaCount = parseInt(matchMix[2], 10);
        const total = mediaCount + 1;
        const mediaPct = Math.round((mediaCount / total) * 100);
        const ext = (r.filepath || "").split(".").pop() || cat;
        if (!r.remediation_command && r.filepath) {
          const docSub = r.folder
            ? `${r.folder.replace(/[\/\\]$/, "")}\\Documents`
            : "Documents";
          r.remediation_command = `[Option A: Move to Documents subfolder] New-Item -ItemType Directory -Force -Path "${docSub}" ; Move-Item -LiteralPath "${r.filepath}" -Destination "${docSub}\\"`;
        }
  
        contextWidgetHtml = `
          <div class="drift-timeline-bar folder-structure-bar mixed-content-bar">
            <div class="dtb-node folder-node">
              <span class="dtb-tag">HOST ALBUM</span>
              <span class="dtb-title" title="${curFolderLeaf}">${curFolderLeaf}</span>
              <span class="dtb-dates" style="color: #2ed573;">
                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-right: 4px; vertical-align: -1px;"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"></rect><circle cx="8.5" cy="8.5" r="1.5"></circle><polyline points="21 15 16 10 5 21"></polyline></svg>
                ${mediaCount} Media Files (${mediaPct}%)
              </span>
            </div>
            <div class="dtb-connector">
              <span class="dtb-drift-badge sev-med">MIXED CONTENT</span>
              <span class="dtb-drift-arrow sev-med">⟷</span>
            </div>
            <div class="dtb-node intruder-node">
              <span class="dtb-tag">NON-MEDIA INTRUDER</span>
              <span class="dtb-title" style="color: #ffa502; font-family: var(--mono); font-size: 12.5px;">
                <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-right: 4px; vertical-align: -1px; color: #ffa502;"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="9" y1="15" x2="15" y2="15"></line></svg>
                1 ${cat.toUpperCase()} (.${ext.toUpperCase()})
              </span>
              <div class="cb-track" style="margin-top: 4px; width: 140px;">
                <div class="cb-fill-media" style="width: ${mediaPct}%;"></div>
                <div class="cb-fill-intruder" style="width: ${100 - mediaPct}%;"></div>
              </div>
            </div>
            <div class="dtb-connector target-conn">
              <span class="dtb-target-badge" style="background: rgba(255, 165, 2, 0.18); color: #ffa502; border-color: rgba(255, 165, 2, 0.35);">ISOLATE</span>
              <span class="dtb-drift-arrow target-arrow" style="color: #ffa502;">⟶</span>
            </div>
            <div class="dtb-node action-node">
              <span class="dtb-tag">RECOMMENDED ACTION</span>
              <span class="dtb-title" style="color: #ffa502; font-size: 12px;">Move to Documents</span>
              <span class="dtb-dates" style="color: var(--text-dim); font-size: 10.5px;">Keep photo album clean</span>
            </div>
          </div>
        `;
      } else if (matchOverlap) {
        const leaf1 = matchOverlap[1];
        const leaf2 = matchOverlap[2];
        const overlapDays = matchOverlap[3];
        const overlapStartPretty = formatPrettyDate(matchOverlap[4]);
        const overlapEndPretty = formatPrettyDate(matchOverlap[5]);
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
        let overlapPillsHtml = "";
        if (allPaths.length > 1) {
          overlapPillsHtml = allPaths
            .map((fp, idx) => {
              const fn = fp.split(/[\\/]/).pop();
              const isPrimary = idx === 0;
              const folderLeaf =
                fp.split(/[\\/]/).slice(-2, -1)[0] || (idx === 0 ? leaf1 : leaf2);
              const displayLabel =
                fn.length > 20 ? fn.slice(0, 10) + "…" + fn.slice(-8) : fn;
              const tb = allThumbs[idx] || "";
              return `
              <button type="button" class="burst-frame-pill ${isPrimary ? "primary" : ""}"
                      data-card-id="${cleanCardId}"
                      data-idx="${idx}"
                      data-filepath="${fp.replace(/"/g, "&quot;")}"
                      data-filename="${fn.replace(/"/g, "&quot;")}"
                      data-thumb="${tb.replace(/"/g, "&quot;")}"
                      title="Sample #${idx + 1} from ${folderLeaf}: ${fn} (Click to inspect file &amp; thumbnail)">
                <span class="burst-frame-idx">#${idx + 1} ${folderLeaf}</span> ${displayLabel}
              </button>
            `;
            })
            .join("");
        }
  
        contextWidgetHtml = `
          <div class="drift-timeline-bar folder-structure-bar overlap-timeline-bar">
            <div class="dtb-node folder-node">
              <span class="dtb-tag">ALBUM A</span>
              <span class="dtb-title" title="${leaf1}">${leaf1}</span>
              <span class="dtb-dates">Chronological Album</span>
            </div>
            <div class="dtb-connector">
              <span class="dtb-drift-badge sev-med">${overlapDays}d OVERLAP</span>
              <span class="dtb-drift-arrow sev-med">⟷</span>
            </div>
            <div class="dtb-node overlap-window-node">
              <span class="dtb-tag">COLLISION WINDOW</span>
              <span class="dtb-title" style="color: #ff6b81; font-family: var(--mono); font-size: 12.5px;">
                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-right: 4px; vertical-align: -1px; color: #ff6b81;"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 16 14"></polyline></svg>
                ${overlapStartPretty} – ${overlapEndPretty}
              </span>
              <span class="dtb-dates out-of-bounds">Chronological span conflict</span>
            </div>
            <div class="dtb-connector target-conn">
              <span class="dtb-target-badge" style="background: rgba(255, 107, 129, 0.18); color: #ff6b81; border-color: rgba(255, 107, 129, 0.35);">COLLISION</span>
              <span class="dtb-drift-arrow target-arrow" style="color: #ff6b81;">⟶</span>
            </div>
            <div class="dtb-node folder-node">
              <span class="dtb-tag">ALBUM B</span>
              <span class="dtb-title" title="${leaf2}">${leaf2}</span>
              <span class="dtb-dates">Sibling Album</span>
            </div>
          </div>
          ${
            overlapPillsHtml
              ? `
          <div class="overlap-samples-strip">
            <span class="overlap-samples-label">
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-right: 4px; vertical-align: -1px; color: #38bdf8;"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"></rect><circle cx="8.5" cy="8.5" r="1.5"></circle><polyline points="21 15 16 10 5 21"></polyline></svg>
              SAMPLE MEDIA INSPECTION (${allPaths.length} SIBLING SAMPLES):
            </span>
            <div class="burst-frames-row">
              ${overlapPillsHtml}
            </div>
          </div>`
              : ""
          }
        `;
  
        e4VerdictHtml = `
          <div class="remediation-group">
            <div class="burst-verdict-box" style="border-left: 3px solid var(--sev-medium);">
              <div class="burst-verdict-header">
                <span class="burst-verdict-title" style="color: #ffa502;">
                  <svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z"></path></svg>
                  Chronological Window Collision
                </span>
                <span style="font-size: 11px; font-weight: 700; color: #ffa502; font-family: var(--mono);">${overlapDays} Days Overlap</span>
              </div>
              <div class="burst-verdict-desc">
                <strong>${leaf1}</strong> and <strong>${leaf2}</strong> share active capture timestamps across <strong>${overlapDays} days</strong> (${overlapStartPretty} to ${overlapEndPretty}). Event boundaries should be distinct to ensure clean gallery chronological timeline grouping.
              </div>
              <div class="burst-verdict-actions" style="margin-top: 8px; display: flex; gap: 8px; flex-wrap: wrap;">
                <button class="btn fc-btn success action-reviewed" data-id="${r.id}" style="font-size: 11.5px; padding: 5px 12px; font-weight: 600;">
                  ✓ Confirm Sibling Albums (Mark Reviewed)
                </button>
                <button class="btn fc-btn warn action-fp" data-id="${r.id}" style="font-size: 11.5px; padding: 5px 12px; font-weight: 600;">
                  Mark False-Positive
                </button>
              </div>
            </div>
          </div>
        `;
      } else if (matchThin) {
        const fileCount = matchThin[1];
        const zScore = matchThin[2];
  
        contextWidgetHtml = `
          <div class="drift-timeline-bar folder-structure-bar thin-folder-bar">
            <div class="dtb-node folder-node">
              <span class="dtb-tag">PARENT DIRECTORY</span>
              <span class="dtb-title" title="${parentFolder}">${parentFolder}</span>
              <span class="dtb-dates">Library branch</span>
            </div>
            <div class="dtb-connector">
              <span class="dtb-drift-badge" style="background: rgba(56, 189, 248, 0.16); color: #38bdf8; border-color: rgba(56, 189, 248, 0.35);">THIN FOLDER</span>
              <span class="dtb-drift-arrow" style="color: #38bdf8;">⟶</span>
            </div>
            <div class="dtb-node">
              <span class="dtb-tag">ITEM DENSITY</span>
              <span class="dtb-title" style="color: #38bdf8; font-family: var(--mono); font-size: 12.5px;">
                <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-right: 4px; vertical-align: -1px;"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path></svg>
                Only ${fileCount} files
              </span>
              <span class="dtb-dates" style="color: var(--text-dim);">Density log-z: ${zScore}</span>
            </div>
            <div class="dtb-connector target-conn">
              <span class="dtb-target-badge" style="background: rgba(56, 189, 248, 0.18); color: #38bdf8; border-color: rgba(56, 189, 248, 0.35);">CONSOLIDATE</span>
              <span class="dtb-drift-arrow target-arrow" style="color: #38bdf8;">⟶</span>
            </div>
            <div class="dtb-node action-node">
              <span class="dtb-tag">RECOMMENDED ACTION</span>
              <span class="dtb-title" style="color: #38bdf8; font-size: 12px;">Merge with Parent</span>
              <span class="dtb-dates" style="color: var(--text-dim); font-size: 10.5px;">Eliminate folder fragmentation</span>
            </div>
          </div>
        `;
  
        e4VerdictHtml = `
          <div class="remediation-group">
            <div class="burst-verdict-box" style="border-left: 3px solid #38bdf8;">
              <div class="burst-verdict-header">
                <span class="burst-verdict-title" style="color: #38bdf8;">
                  <svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z"></path></svg>
                  Sparse / Near-Empty Folder
                </span>
                <span style="font-size: 11px; font-weight: 700; color: #38bdf8; font-family: var(--mono);">${fileCount} Files (z=${zScore})</span>
              </div>
              <div class="burst-verdict-desc">
                Folder <strong>${curFolderLeaf}</strong> contains only <strong>${fileCount} items</strong> (log-normal density score <strong>${zScore}</strong>). Consider merging its contents into parent directory <strong>${parentFolder}</strong> or consolidating with adjacent albums.
              </div>
              <div class="burst-verdict-actions" style="margin-top: 8px; display: flex; gap: 8px; flex-wrap: wrap;">
                <button class="btn fc-btn success action-reviewed" data-id="${r.id}" style="font-size: 11.5px; padding: 5px 12px; font-weight: 600;">
                  ✓ Confirm Thin Album (Mark Reviewed)
                </button>
                <button class="btn fc-btn warn action-fp" data-id="${r.id}" style="font-size: 11.5px; padding: 5px 12px; font-weight: 600;">
                  Mark False-Positive
                </button>
              </div>
            </div>
          </div>
        `;
      } else if (isDeep) {
        contextWidgetHtml = `
          <div class="drift-timeline-bar folder-structure-bar deep-leaf-bar">
            <div class="dtb-node folder-node">
              <span class="dtb-tag">FOLDER DEPTH</span>
              <span class="dtb-title">Depth &gt; 4 Levels</span>
              <span class="dtb-dates">Unusually deep path nesting</span>
            </div>
            <div class="dtb-connector">
              <span class="dtb-drift-badge sev-med">DEEP LEAF</span>
              <span class="dtb-drift-arrow sev-med">⟶</span>
            </div>
            <div class="dtb-node">
              <span class="dtb-tag">ISOLATED ITEM</span>
              <span class="dtb-title" style="color: #ffa502; font-family: var(--mono); font-size: 12.5px;">1 Solitary File</span>
              <span class="dtb-dates" style="color: var(--text-dim);">No sibling media in leaf</span>
            </div>
            <div class="dtb-connector target-conn">
              <span class="dtb-target-badge" style="background: rgba(255, 165, 2, 0.18); color: #ffa502; border-color: rgba(255, 165, 2, 0.35);">FLATTEN</span>
              <span class="dtb-drift-arrow target-arrow" style="color: #ffa502;">⟶</span>
            </div>
            <div class="dtb-node action-node">
              <span class="dtb-tag">RECOMMENDED ACTION</span>
              <span class="dtb-title" style="color: #ffa502; font-size: 12px;">Promote to Parent</span>
              <span class="dtb-dates" style="color: var(--text-dim); font-size: 10.5px;">Flatten hierarchy structure</span>
            </div>
          </div>
        `;
  
        e4VerdictHtml = `
          <div class="remediation-group">
            <div class="burst-verdict-box" style="border-left: 3px solid var(--sev-medium);">
              <div class="burst-verdict-header">
                <span class="burst-verdict-title" style="color: #ffa502;">
                  <svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M19 11H5m14 0a2 2 0 012 2v6a2 2 0 01-2 2H5a2 2 0 01-2-2v-6a2 2 0 012-2m14 0V9a2 2 0 00-2-2M5 11V9a2 2 0 012-2m0 0V5a2 2 0 012-2h6a2 2 0 012 2v2M7 7h10"></path></svg>
                  Deep Nesting Disambiguation
                </span>
                <span style="font-size: 11px; font-weight: 700; color: #ffa502; font-family: var(--mono);">Depth &gt; 4</span>
              </div>
              <div class="burst-verdict-desc">
                Solitary media file isolated in a deep directory hierarchy with no sibling items. Promote file to parent album to simplify memory navigation.
              </div>
              <div class="burst-verdict-actions" style="margin-top: 8px; display: flex; gap: 8px; flex-wrap: wrap;">
                <button class="btn fc-btn success action-reviewed" data-id="${r.id}" style="font-size: 11.5px; padding: 5px 12px; font-weight: 600;">
                  ✓ Confirm Deep Structure (Mark Reviewed)
                </button>
                <button class="btn fc-btn warn action-fp" data-id="${r.id}" style="font-size: 11.5px; padding: 5px 12px; font-weight: 600;">
                  Mark False-Positive
                </button>
              </div>
            </div>
          </div>
        `;
      }
  return { contextWidgetHtml, hideDuplicateEvidenceBox, e4VerdictHtml };
};
