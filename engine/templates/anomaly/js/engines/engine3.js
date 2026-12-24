// Engine 3: Geolocation Context Renderer
window.renderE3CardContext = function(r, cleanCardId) {
  let contextWidgetHtml = "";
  let hideDuplicateEvidenceBox = true;
  const safeId = cleanCardId || (r.id || "").replace(/[^a-zA-Z0-9_-]/g, "_");
  const isImpossibleTravel =
    (r.description || "").toLowerCase().includes("impossible travel") ||
    (r.evidence_actual || "").includes("km/h");

  if (isImpossibleTravel) {
    const travelMatch = (r.evidence_actual || "").match(
      /(\d+(?:\.\d+)?)\s*km\s+in\s+(\d+(?:\.\d+)?)\s*h\s+\((\d+(?:\.\d+)?)\s*km\/h\)\s+from\s+([^\s([]+)(?:\s+\[[^\]]+\])?(?:\s+\(([^)]+)\))?\s+to(?:\s+\[[^\]]+\])?\s+\(([^)]+)\)/i,
    );
    const dist = travelMatch ? travelMatch[1] : "";
    const deltaH = travelMatch ? travelMatch[2] : "";
    const speed = travelMatch ? travelMatch[3] : "";
    const prevFn = travelMatch
      ? travelMatch[4]
      : r.related_filepaths
        ? r.related_filepaths.split(/[\\/]/).pop()
        : "Origin Frame";
    const prevDtStr = travelMatch && travelMatch[5] ? travelMatch[5] : "";
    const currDtStr =
      travelMatch && travelMatch[6] ? travelMatch[6] : r.exif_date || "";
    const currFn = (r.filepath || "").split(/[\\/]/).pop() || "Current Frame";
    const prevTimeFormatted = formatDisplayDateTime(prevDtStr);
    const currTimeFormatted = formatDisplayDateTime(currDtStr);

    const allPaths = [
      r.filepath,
      ...(r.related_filepaths
        ? r.related_filepaths.split(";").filter((p) => p.trim())
        : []),
    ].filter(Boolean);
    const allThumbs = [r.thumbnail_path || "", ...(r.related_thumbnails || [])];
    let frameCompareStrip = "";
    if (allPaths.length > 1) {
      const pillsHtml = allPaths
        .map((fp, idx) => {
          const fn = fp.split(/[\\/]/).pop();
          const role = idx === 0 ? "Dest" : "Origin";
          const displayLabel =
            fn.length > 20 ? fn.slice(0, 10) + "…" + fn.slice(-8) : fn;
          const tb = allThumbs[idx] || "";
          return `
            <button type="button" class="burst-frame-pill ${idx === 0 ? "primary" : ""}"
                    data-card-id="${safeId}"
                    data-idx="${idx}"
                    data-filepath="${fp.replace(/"/g, "&quot;")}"
                    data-filename="${fn.replace(/"/g, "&quot;")}"
                    data-thumb="${tb.replace(/"/g, "&quot;")}"
                    title="${role}: ${fn} (Click to inspect frame)">
              <span class="burst-frame-idx">${role}</span> ${displayLabel}
            </button>
          `;
        })
        .join("");

      frameCompareStrip = `
        <div class="overlap-samples-strip" style="margin-top: 8px;">
          <span class="overlap-samples-label">COMPARE CONSECUTIVE FRAMES (${allPaths.length}):</span>
          <div class="burst-frames-row">${pillsHtml}</div>
        </div>
      `;
    }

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
          <span class="dtb-dates out-of-bounds">&gt; 900 km/h threshold</span>
        </div>
      </div>
      ${frameCompareStrip}
    `;
  } else {
    const geoMatch = (r.evidence_actual || "").match(
      /(-?\d+\.\d+),\s*(-?\d+\.\d+)/,
    );
    const majPlaceM = (r.evidence_expected || "").match(/\(Majority:\s*([^)]+)\)/i);
    const knownPlaceM =
      (r.evidence_actual || "").match(/known place\s+'([^']+)'/i) ||
      (r.description || "").match(/known place\s+'([^']+)'/i);
    const majPlace = majPlaceM ? majPlaceM[1] : "";
    const fileKnownPlace = knownPlaceM ? knownPlaceM[1] : "";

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
      const coordsPair = `${lat}, ${lon}`;

      contextWidgetHtml = `
        <div class="drift-timeline-bar geo-telemetry-bar">
          <div class="dtb-node folder-node">
            <span class="dtb-tag">${majPlace ? "MAJORITY PLACE" : "ALBUM CLUSTER"}</span>
            <span class="dtb-title" title="${majPlace || curFolderLeaf}">${majPlace || curFolderLeaf}</span>
            <span class="dtb-dates">${majPlace ? `${curFolderLeaf} (100km cluster)` : "Within 100km radius"}</span>
          </div>
          <div class="dtb-connector">
            <span class="dtb-drift-badge ${isHigh ? "sev-high" : "sev-med"}">${statusBadge}</span>
            <span class="dtb-drift-arrow ${isHigh ? "sev-high" : "sev-med"}">⟷</span>
          </div>
          <div class="dtb-node geo-node">
            <span class="dtb-tag">${fileKnownPlace ? `KNOWN PLACE: ${fileKnownPlace}` : "FILE GPS & CAPTURE"}</span>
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
            <span class="dtb-tag">VERIFY PIN</span>
            <div style="display: flex; gap: 6px; align-items: center; flex-wrap: wrap;">
              <a href="https://www.google.com/maps?q=${lat},${lon}" target="_blank" rel="noopener noreferrer" class="btn fc-btn action-gmaps dtb-gmaps-btn" title="Open GPS Coordinates in Google Maps">
                Google Maps ↗
              </a>
              <button type="button" class="btn fc-btn action-copy" data-copy="${coordsPair}" title="Copy coordinates (${coordsPair})">Coords</button>
            </div>
            <span class="dtb-dates target-dates" style="color: var(--text-dim); font-size: 10.5px;">Inspect pinned coordinates</span>
          </div>
        </div>
      `;
    } else {
      hideDuplicateEvidenceBox = false;
    }
  }
  return { contextWidgetHtml, hideDuplicateEvidenceBox };
};
