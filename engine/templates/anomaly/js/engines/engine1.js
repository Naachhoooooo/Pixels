// Engine 1: Temporal Drift Context Renderer
window.renderE1CardContext = function(r) {
  let contextWidgetHtml = "";
  let hideDuplicateEvidenceBox = true;
      hideDuplicateEvidenceBox = true;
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
      const targetStageHtml = targetLeaf
        ? `
          <div class="dtb-connector target-conn">
            <span class="dtb-target-badge">MATCH</span>
            <span class="dtb-drift-arrow target-arrow">⟶</span>
          </div>
          <div class="dtb-node target-node">
            <span class="dtb-tag">TARGET FOLDER</span>
            <span class="dtb-title target-title" title="${targetLeaf}"><svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-right: 4px; vertical-align: -1px; color: #2ed573;"><circle cx="12" cy="12" r="10"></circle><circle cx="12" cy="12" r="6"></circle><circle cx="12" cy="12" r="2"></circle></svg>${targetLeaf}</span>
            <span class="dtb-dates target-dates">Suggested Album</span>
          </div>
      `
        : "";
  
      contextWidgetHtml = `
        <div class="drift-timeline-bar">
          <div class="dtb-node folder-node">
            <span class="dtb-tag">FOLDER WINDOW</span>
            <span class="dtb-title" title="${curFolderLeaf}">${curFolderLeaf}</span>
            <span class="dtb-dates">${startD ? startD + " – " + endD : ""}</span>
          </div>
          <div class="dtb-connector">
            <span class="dtb-drift-badge">${driftD}</span>
            <span class="dtb-drift-arrow">⟶</span>
          </div>
          <div class="dtb-node file-node">
            <span class="dtb-tag">FILE EXIF</span>
            <span class="dtb-title file-date"><svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-right: 4px; vertical-align: -1px; color: #ff6b81;"><rect x="3" y="4" width="18" height="18" rx="2" ry="2"></rect><line x1="16" y1="2" x2="16" y2="6"></line><line x1="8" y1="2" x2="8" y2="6"></line><line x1="3" y1="10" x2="21" y2="10"></line></svg>${fileD}</span>
            <span class="dtb-dates out-of-bounds">Out of bounds</span>
          </div>
          ${targetStageHtml}
        </div>
      `;
  return { contextWidgetHtml, hideDuplicateEvidenceBox };
};
