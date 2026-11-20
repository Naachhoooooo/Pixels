// Engine 3: Geolocation Context Renderer
window.renderE3CardContext = function(r) {
  let contextWidgetHtml = "";
  let hideDuplicateEvidenceBox = false;
      hideDuplicateEvidenceBox = true;
      const isImpossibleTravel =
        (r.description || "").toLowerCase().includes("impossible travel") ||
        (r.evidence_actual || "").includes("km/h");
      if (isImpossibleTravel) {
        const travelMatch = (r.evidence_actual || "").match(
          /(\d+(?:\.\d+)?)\s*km\s+in\s+(\d+(?:\.\d+)?)\s*h\s+\((\d+(?:\.\d+)?)\s*km\/h\)\s+from\s+([^\s(]+)(?:\s+\(([^)]+)\)\s+to\s+\(([^)]+)\))?/,
        );
        const dist = travelMatch ? travelMatch[1] : "";
        const deltaH = travelMatch ? travelMatch[2] : "";
        const speed = travelMatch ? travelMatch[3] : "";
        const prevFn = travelMatch
          ? travelMatch[4]
          : r.related_filepaths
            ? r.related_filepaths.split(/[\\/]/).pop()
            : "Previous Frame";
        const prevDtStr = travelMatch && travelMatch[5] ? travelMatch[5] : "";
        const currDtStr =
          travelMatch && travelMatch[6] ? travelMatch[6] : r.exif_date || "";
        const currFn = (r.filepath || "").split(/[\\/]/).pop() || "Current Frame";
        const prevTimeFormatted = formatDisplayDateTime(prevDtStr);
        const currTimeFormatted = formatDisplayDateTime(currDtStr);
  
        contextWidgetHtml = `
          <div class="drift-timeline-bar geo-telemetry-bar impossible-travel-bar">
            <div class="dtb-node folder-node">
              <span class="dtb-tag">ORIGIN FRAME</span>
              <span class="dtb-title" title="${prevFn}">${prevFn}</span>
              <span class="dtb-dates">${prevTimeFormatted || "Previous capture"}</span>
            </div>
            <div class="dtb-connector">
              <span class="dtb-drift-badge sev-high">${speed ? `${speed} km/h` : "Impossible"}</span>
              <span class="dtb-drift-arrow sev-high">⚡ ⟶</span>
            </div>
            <div class="dtb-node geo-node">
              <span class="dtb-tag">DESTINATION FRAME</span>
              <span class="dtb-title" title="${currFn}">${currFn}</span>
              <span class="dtb-dates geo-time">
                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="color: var(--text-dim); margin-right: 4px; vertical-align: -1px; flex-shrink: 0;"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 16 14"></polyline></svg>
                ${currTimeFormatted || "Current capture"}
              </span>
            </div>
            <div class="dtb-connector target-conn">
              <span class="dtb-target-badge" style="background: rgba(255, 71, 87, 0.18); color: var(--sev-high); border-color: rgba(255, 71, 87, 0.35);">EXCEEDED</span>
              <span class="dtb-drift-arrow target-arrow" style="color: var(--sev-high);">⟶</span>
            </div>
            <div class="dtb-node target-node">
              <span class="dtb-tag" style="color: var(--sev-high);">VELOCITY DRIFT</span>
              <span class="dtb-title" style="color: var(--sev-high); font-family: var(--mono); font-size: 12.5px;">${dist}km in ${deltaH}h</span>
              <span class="dtb-dates out-of-bounds">&gt; 900 km/h flight speed</span>
            </div>
          </div>
        `;
      } else {
        const geoMatch = (r.evidence_actual || "").match(
          /(-?\d+\.\d+),\s*(-?\d+\.\d+)/,
        );
        const isNoise =
          (r.description || "").toLowerCase().includes("isolated") ||
          (r.evidence_actual || "").toLowerCase().includes("noise");
        const isHigh = r.severity === "high" || isNoise;
        const statusBadge = isNoise ? "ISOLATED GPS" : "MINORITY CLUSTER";
        const curFolderLeaf =
          (r.folder || "").split(/[\\/]/).pop() || "Current Album";
        let rawDt = r.exif_date || "";
        if (!rawDt) {
          const evDtMatch = (r.evidence_actual || "").match(
            /(\d{4}[-:/]\d{2}[-:/]\d{2}(?:\s+\d{2}:\d{2}(?::\d{2})?)?)/,
          );
          if (evDtMatch) rawDt = evDtMatch[1];
        }
        if (!rawDt && r.filepath) {
          const fnMatch = r.filepath.match(
            /(?:IMG|PXL|VID|DSC)_?(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})/i,
          );
          if (fnMatch) {
            rawDt = `${fnMatch[1]}-${fnMatch[2]}-${fnMatch[3]} ${fnMatch[4]}:${fnMatch[5]}:${fnMatch[6]}`;
          }
        }
  
        const capturedFormatted = formatDisplayDateTime(rawDt);
        if (geoMatch) {
          const lat = geoMatch[1];
          const lon = geoMatch[2];
  
          contextWidgetHtml = `
            <div class="drift-timeline-bar geo-telemetry-bar">
              <div class="dtb-node folder-node">
                <span class="dtb-tag">ALBUM CLUSTER</span>
                <span class="dtb-title" title="${curFolderLeaf}">${curFolderLeaf}</span>
                <span class="dtb-dates">Within 100km radius</span>
              </div>
              <div class="dtb-connector">
                <span class="dtb-drift-badge ${isHigh ? "sev-high" : "sev-med"}">${statusBadge}</span>
                <span class="dtb-drift-arrow ${isHigh ? "sev-high" : "sev-med"}">⟷</span>
              </div>
              <div class="dtb-node geo-node">
                <span class="dtb-tag">FILE GPS &amp; CAPTURE</span>
                <span class="dtb-title geo-coords" title="${lat}° N, ${lon}° E">
                  <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="color: #00d2d3; margin-right: 4px; vertical-align: -1px; flex-shrink: 0;"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"></path><circle cx="12" cy="10" r="3"></circle></svg>
                  ${lat}° N, ${lon}° E
                </span>
                <span class="dtb-dates geo-time">
                  <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="color: var(--text-dim); margin-right: 4px; vertical-align: -1px; flex-shrink: 0;"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 16 14"></polyline></svg>
                  ${capturedFormatted || "Capture timestamp verified"}
                </span>
              </div>
              <div class="dtb-connector target-conn">
                <span class="dtb-target-badge maps-badge">MAPS</span>
                <span class="dtb-drift-arrow maps-arrow">⟶</span>
              </div>
              <div class="dtb-node action-node">
                <span class="dtb-tag">SATELLITE &amp; PIN</span>
                <a href="https://www.google.com/maps?q=${lat},${lon}" target="_blank" rel="noopener noreferrer" class="btn fc-btn action-gmaps dtb-gmaps-btn" title="Open GPS Coordinates in Google Maps">
                  <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="margin-right: 4px;"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"></path><polyline points="15 3 21 3 21 9"></polyline><line x1="10" y1="14" x2="21" y2="3"></line></svg>
                  Google Maps ↗
                </a>
                <span class="dtb-dates target-dates" style="color: var(--text-dim); font-size: 10.5px;">Inspect pinned coordinates</span>
              </div>
            </div>
          `;
        }
      }
  return { contextWidgetHtml, hideDuplicateEvidenceBox };
};
