/* ── card management ───────────────────────────────────────── */
function addCardWithPath(path) {
  const id = ++uid;
  const wrap = document.getElementById("cardsWrap");

  const card = document.createElement("div");
  card.className = "card";
  card.id = `card-${id}`;
  card.dataset.id = id;
  card.innerHTML = `
<div class="drag-handle" data-drag="${id}" title="Drag to reorder" ondblclick="openFile(${id})"></div>
<button class="card-x" onclick="removeCard(${id})" title="Remove"><span class="material-symbols-rounded">close</span></button>
<div class="thumb" id="thumb-${id}" ondblclick="openFile(${id})" title="Double-click to open">
  <div class="thumb-ph" id="ph-${id}">
    <div class="thumb-spinner"></div>
    <span class="thumb-ph-text material-symbols-rounded" style="font-size:32px;">image</span>
    <span class="thumb-ph-text">No image</span>
  </div>
</div>
<div class="path-row">
  <textarea class="path-input" id="pi-${id}"
       placeholder="File path..."
       rows="1" readonly
       onpaste="onPaste(event,${id})"></textarea>
  <div class="path-btn-grid">
    <div class="path-btn-row">
      <button class="action-chip open-btn" onclick="openFile(${id})" title="Open">Open</button>
      <button class="action-chip prop-btn" onclick="openProperties(${id})" title="View Properties">Properties</button>
      <button class="action-chip copy-btn" id="cp-path-${id}" onclick="copyPath(${id})" title="Copy full path">Copy Path</button>
    </div>
    <div class="path-btn-row">
      <button class="action-chip meta-btn" id="cp-meta-${id}" onclick="copyMetadata(${id})" title="Copy this file's Date Taken">Copy Metadata</button>
      <button class="action-chip replace-btn" onclick="initiateReplace(${id})" title="Use this file to overwrite others">Replace</button>
    </div>
  </div>
</div>
`;

  wrap.appendChild(card);
  card.style.animationDelay = (wrap.querySelectorAll('.card').length * 0.05) + 's';

  const inp = document.getElementById(`pi-${id}`);
  autoResizePath(inp);

  if (path) {
    inp.value = path;
    autoResizePath(inp);
    loadThumb(id, path);
  } else {
    inp.focus();
  }
  sync();
}

function removeCard(id) {
  const c = getCard(id);
  if (!c) return;
  c.style.transition = "opacity .15s ease, transform .15s ease";
  c.style.opacity = "0";
  c.style.transform = "scale(.96)";
  setTimeout(() => { c.remove(); clearResults(); sync(); processGroup(); }, 150);
}

function resetAll() {
  cards().forEach(c => c.remove());
  if (typeof extractorClear === "function") extractorClear();
  clearResults();
  sync();
}

function clearResults() {
  document.querySelectorAll(".meta-block,.score-block,.badge-block,.meta-sec-label").forEach(e => e.remove());
  cards().forEach(c => (c.className = "card"));
  const tBody = document.getElementById('metadataTableBody');
  if (tBody) tBody.innerHTML = '';
  setStatus("");
}

/* ── thumbnail ─────────────────────────────────────────────── */
// Track in-flight XHR per card so we can abort stale loads
const _thumbLoads = {};

function loadThumb(id, path) {
  const card = getCard(id);
  if (!card) return;
  const box = document.getElementById(`thumb-${id}`);
  const ph = document.getElementById(`ph-${id}`);

  const loadToken = Date.now() + Math.random();
  _thumbLoads[id] = loadToken;

  box.querySelectorAll("video").forEach(v => {
    v.removeAttribute("src");
    v.load();
    v.remove();
  });
  box.querySelectorAll("img").forEach(e => e.remove());
  if (ph) { ph.style.opacity = "1"; ph.classList.add("is-loading"); }
  if (!path) { if (ph) ph.classList.remove("is-loading"); return; }

  const extMatch = path.match(/\.([0-9a-z]+)(?:[\?#]|$)/i);
  const ext = extMatch ? extMatch[1].toLowerCase() : "";
  const isVideo = ["mp4", "mov", "webm", "avi", "mkv", "m4v"].includes(ext);

  if (isVideo) {
    const vid = document.createElement("video");
    vid.autoplay = true;
    vid.muted = true;
    vid.loop = true;
    vid.playsInline = true;
    vid.preload = "metadata";

    vid.onloadeddata = () => {
      if (_thumbLoads[id] !== loadToken) return;
      if (ph) { ph.style.opacity = "0"; ph.classList.remove("is-loading"); }
      vid.classList.add("loaded");
      box.querySelectorAll("video").forEach(v => {
        if (v !== vid) {
          v.removeAttribute("src");
          v.load();
          v.remove();
        }
      });
      box.querySelectorAll("img").forEach(e => e.remove()); // extra safety
      box.insertBefore(vid, box.firstChild);
    };

    vid.ontimeupdate = () => { if (vid.currentTime >= 5) vid.currentTime = 0; };
    const handle = card.querySelector(".drag-handle");
    if (handle) {
      handle.onmouseenter = () => { vid.muted = false; };
      handle.onmouseleave = () => { vid.muted = true; };
    }

    vid.onerror = () => {
      if (_thumbLoads[id] !== loadToken) return;
      if (ph) { ph.classList.remove("is-loading"); const texts = ph.querySelectorAll(".thumb-ph-text"); if (texts.length > 1) texts[1].textContent = "Cannot load video"; else if (texts.length) texts[0].textContent = "Cannot load video"; ph.style.opacity = "1"; }
    };

    vid.src = `/api/thumbnail?path=${encodeURIComponent(path)}&t=${Date.now()}`;

  } else {
    const img = new Image();
    
    const handle = card.querySelector(".drag-handle");
    if (handle) {
      handle.onmouseenter = null;
      handle.onmouseleave = null;
    }

    img.onload = () => {
      if (_thumbLoads[id] !== loadToken) return;
      if (ph) { ph.style.opacity = "0"; ph.classList.remove("is-loading"); }
      img.classList.add("loaded");
      box.querySelectorAll("video").forEach(v => {
        v.removeAttribute("src");
        v.load();
        v.remove();
      });
      box.querySelectorAll("img").forEach(e => {
        if (e !== img) e.remove();
      }); // extra safety
      box.insertBefore(img, box.firstChild);
    };

    img.onerror = () => {
      if (_thumbLoads[id] !== loadToken) return;
      if (ph) {
        ph.classList.remove("is-loading");
        const texts = ph.querySelectorAll(".thumb-ph-text"); if (texts.length > 1) texts[1].textContent = "Cannot load image"; else if (texts.length) texts[0].textContent = "Cannot load image";
        ph.style.opacity = "1";
      }
    };

    img.src = `/api/thumbnail?path=${encodeURIComponent(path)}&t=${Date.now()}`;
  }
}

/* Debounced path input — only fires after 300 ms of inactivity */
const _pathDebounce = {};

function onPathInput(id) {
  const el = document.getElementById(`pi-${id}`);
  autoResizePath(el);
  const val = el.value.trim();
  clearTimeout(_pathDebounce[id]);
  if (val.length > 2) {
    _pathDebounce[id] = setTimeout(() => loadThumb(id, val), 300);
  }
}

function onPaste(e, id) {
  setTimeout(() => {
    const el = document.getElementById(`pi-${id}`);
    const val = el.value.trim().replace(/^['"\s]+|['"\s]+$/g, "");
    el.value = val;
    autoResizePath(el);
    loadThumb(id, val);
    // Auto-process when all cards have paths and there are at least 2
    const cs = cards();
    if (cs.length >= 2 && cs.every(c => c.querySelector(".path-input")?.value?.trim())) {
      clearTimeout(onPaste._autoProcess);
      onPaste._autoProcess = setTimeout(() => processGroup(), 400);
    }
  }, 40);
}

/* ── copy and paste metadata ─────────────────────────────────── */
function flashCopy(btnId, txt = "copied") {
  const btn = document.getElementById(btnId);
  if (!btn) return;
  const orig = btn.textContent;
  btn.textContent = txt; btn.classList.add("ok");
  setTimeout(() => { btn.textContent = orig; btn.classList.remove("ok"); }, 1500);
}

function copyPath(id) {
  const val = document.getElementById(`pi-${id}`)?.value;
  if (!val) return;
  navigator.clipboard.writeText(val).then(() => flashCopy(`cp-path-${id}`));
}

window.selectedTargetPaths = new Set();
window.isTargetSelectionMode = false;

function copyMetadata(id) {
  const val = document.getElementById(`pi-${id}`)?.value?.trim().replace(/^['"\s]+|['"\s]+$/g, "");
  if (!val) { toast("No path set"); return; }
  
  if (window.sourceMetadataPath === val) {
    window.sourceMetadataPath = null;
    cards().forEach(c => {
      c.classList.remove('source-card');
      const btn = c.querySelector(`#cp-meta-${c.dataset.id}`);
      if (btn) {
        btn.textContent = "Copy Metadata";
        btn.onclick = () => copyMetadata(c.dataset.id);
        btn.classList.remove("ok");
      }
    });
    toast("Cancelled copy");
    return;
  }

  window.sourceMetadataPath = val;
  
  // Visual feedback for all cards
  cards().forEach(c => {
    c.classList.remove('source-card');
    const cId = c.dataset.id;
    const btn = c.querySelector(`#cp-meta-${cId}`);
    if (btn) {
      if (cId == id) {
        btn.textContent = "Cancel Copy";
        btn.onclick = () => copyMetadata(cId);
        btn.classList.add("ok");
      } else {
        btn.textContent = "Paste Metadata";
        btn.onclick = () => pasteMetadata(cId);
        btn.classList.remove("ok");
      }
    }
  });

  const card = getCard(id);
  if (card) {
    card.classList.add('source-card');
  }
}

function pasteMetadata(targetId) {
  const targetPath = document.getElementById(`pi-${targetId}`)?.value?.trim().replace(/^['"\s]+|['"\s]+$/g, "");
  if (!targetPath) { toast("No target path"); return; }
  if (!window.sourceMetadataPath) { toast("No source copied"); return; }

  const payload = {
    source: window.sourceMetadataPath,
    targets: [targetPath],
    fields: ["DateTimeOriginal", "CreateDate", "MediaCreateDate"]
  };

  const btn = document.getElementById(`cp-meta-${targetId}`);
  btn.textContent = "Pasting...";
  btn.disabled = true;

  fetch("/api/metadata/sync", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  }).then(async res => {
    const reader = res.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";
    let success = true;
    
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      
      buffer += decoder.decode(value, { stream: true });
      let boundary = buffer.indexOf('\n\n');
      while (boundary !== -1) {
        const chunk = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        const lines = chunk.split('\n');
        for (const line of lines) {
          if (line.startsWith('data: ')) {
            const dataStr = line.replace('data: ', '').trim();
            if (!dataStr) continue;
            try {
              const data = JSON.parse(dataStr);
              if (data.error) success = false;
            } catch (err) {}
          }
        }
        boundary = buffer.indexOf('\n\n');
      }
    }
    btn.disabled = false;
    if (success) {
      btn.textContent = "Pasted ✓";
      btn.classList.add("ok");
      toast("Date taken pasted successfully!");
      setTimeout(() => processGroup(), 300);
    } else {
      btn.textContent = "Error";
      toast("Failed to paste metadata");
      setTimeout(() => { btn.textContent = "Paste Metadata"; }, 2000);
    }
  }).catch(err => {
    btn.disabled = false;
    btn.textContent = "Error";
    toast("Network error during paste");
    setTimeout(() => { btn.textContent = "Paste Metadata"; }, 2000);
  });
}

window.targetSelectionAction = 'replace';

function initiateReplace(id) {
  const val = document.getElementById(`pi-${id}`)?.value?.trim().replace(/^['"\s]+|['"\s]+$/g, "");
  if (!val) { toast("No path set"); return; }
  window.sourceMetadataPath = val;
  cards().forEach(c => c.classList.remove('source-card'));
  const card = getCard(id);
  if (card) card.classList.add('source-card');
  
  enterTargetSelectionMode('replace');
}

function enterTargetSelectionMode() {
  window.isTargetSelectionMode = true;
  window.targetSelectionAction = 'replace';
  window.selectedTargetPaths = new Set();
  
  document.getElementById('targetSelectionBar').style.display = 'flex';
  
  const textEl = document.getElementById('targetSelectionText');
  textEl.textContent = 'Click on cards to overwrite them with the source file';
  document.getElementById('targetSelectionBar').classList.add('replace-mode');
  document.body.classList.add('replace-mode');
  
  cards().forEach(c => {
    const path = c.querySelector(".path-input")?.value?.trim().replace(/^['"\s]+|['"\s]+$/g, "");
    if (path !== window.sourceMetadataPath) {
      c.classList.add('target-selectable');
      c.onclick = () => toggleTargetSelection(c, path);
    }
  });
  updateTargetBtn();
}

function toggleTargetSelection(card, path) {
  if (!window.isTargetSelectionMode) return;
  if (window.selectedTargetPaths.has(path)) {
    window.selectedTargetPaths.delete(path);
    card.classList.remove('selected-target');
  } else {
    window.selectedTargetPaths.add(path);
    card.classList.add('selected-target');
  }
  updateTargetBtn();
}

function updateTargetBtn() {
  const btn = document.getElementById('confirmTargetBtn');
  if (!btn) return;
  btn.textContent = `Replace ${window.selectedTargetPaths.size} targets`;
  btn.disabled = window.selectedTargetPaths.size === 0;
}

function cancelTargetSelection() {
  window.isTargetSelectionMode = false;
  document.getElementById('targetSelectionBar').style.display = 'none';
  document.body.classList.remove('replace-mode');
  cards().forEach(c => {
    c.classList.remove('target-selectable');
    c.classList.remove('selected-target');
    c.onclick = null;
    
    // Reset copy metadata buttons and source state
    c.classList.remove('source-card');
    const btn = c.querySelector(`#cp-meta-${c.dataset.id}`);
    if (btn) {
      btn.textContent = "Copy Metadata";
      btn.onclick = () => copyMetadata(c.dataset.id);
      btn.classList.remove("ok");
    }
  });
  window.sourceMetadataPath = null;
}

/* ── open/delete file ─────────────────────────────────────────────── */
function openFile(id) {
  const val = document.getElementById(`pi-${id}`)?.value?.trim();
  if (!val) { toast("No path set"); return; }
  fetch(`/api/open?path=${encodeURIComponent(val)}`)
    .then(r => r.json())
    .then(d => { if (d.error) toast(d.error); })
    .catch(() => toast("Could not open file"));
}

function openProperties(id) {
  const val = document.getElementById(`pi-${id}`)?.value?.trim();
  if (!val) { toast("No path set"); return; }
  fetch(`/api/properties?path=${encodeURIComponent(val)}`)
    .then(r => r.json())
    .then(d => { if (d.error) toast(d.error); })
    .catch(() => toast("Could not open properties"));
}




/* ── drag-to-reorder cards ─────────────────────────────────── */
(function initDrag() {
  const wrap = document.getElementById("cardsWrap");
  let dragging = null;    // the real card being dragged
  let ghost = null;    // fixed clone following the cursor
  let indicator = null;   // drop indicator line
  let startX = 0, startY = 0, offX = 0, offY = 0;

  function getDropTarget(clientX) {
    /* Returns { before: cardElement | null }
       'null' means append at the end */
    const cs = [...wrap.querySelectorAll(".card:not(.card--dragging)")];
    for (const c of cs) {
      const r = c.getBoundingClientRect();
      if (clientX < r.left + r.width / 2) return { before: c };
    }
    return { before: null };
  }

  function placeIndicator(target) {
    if (!indicator) {
      indicator = document.createElement("div");
      indicator.className = "drop-indicator";
    }
    if (target.before) {
      wrap.insertBefore(indicator, target.before);
    } else {
      wrap.appendChild(indicator);
    }
  }

  function removeIndicator() {
    if (indicator && indicator.parentNode) indicator.parentNode.removeChild(indicator);
    indicator = null;
  }

  // Pointer down — only on drag handles
  wrap.addEventListener("pointerdown", e => {
    const handle = e.target.closest(".drag-handle");
    if (!handle) return;
    const card = handle.closest(".card");
    if (!card) return;
    e.preventDefault();

    dragging = card;
    const rect = card.getBoundingClientRect();
    offX = e.clientX - rect.left;
    offY = e.clientY - rect.top;

    // Build ghost clone
    ghost = card.cloneNode(true);
    ghost.classList.add("card--ghost");
    ghost.style.width = rect.width + "px";
    ghost.style.height = rect.height + "px";
    ghost.style.left = rect.left + "px";
    ghost.style.top = rect.top + "px";
    ghost.style.opacity = "0.88";
    document.body.appendChild(ghost);

    card.classList.add("card--dragging");

    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  });

  function onMove(e) {
    if (!dragging) return;
    const nx = e.clientX - offX;
    const ny = e.clientY - offY;
    ghost.style.left = nx + "px";
    ghost.style.top = ny + "px";
    placeIndicator(getDropTarget(e.clientX));
  }

  function onUp(e) {
    if (!dragging) return;

    // Perform the reorder
    const target = getDropTarget(e.clientX);
    if (target.before) {
      wrap.insertBefore(dragging, target.before);
    } else {
      // Don't append after the indicator itself
      wrap.appendChild(dragging);
    }

    // Cleanup
    dragging.classList.remove("card--dragging");
    if (ghost && ghost.parentNode) ghost.parentNode.removeChild(ghost);
    removeIndicator();
    dragging = null;
    ghost = null;

    window.removeEventListener("pointermove", onMove);
    window.removeEventListener("pointerup", onUp);
  }
})();

/* ── scoring ───────────────────────────────────────────────── */


function diffFields(all) {
  const out = new Set();
  FIELDS.forEach(({ key }) => {
    if (key === "ParentFolder") return;
    
    let vals = all.map(m => String(m[key] ?? ""));
    
    if (key === "_DateTakenComposite") {
      vals = vals.map(v => v.split(" ")[0]); // Extract just the date part, e.g., "YYYY:MM:DD"
    }
    
    if (new Set(vals).size > 1) out.add(key);
  });
  return out;
}

/* ── render sub-components ─────────────────────────────────── */
function buildErrorBlock(errorMsg) {
  const blk = document.createElement("div");
  blk.className = "meta-block";
  const row = document.createElement("div");
  row.className = "meta-row";
  const span = document.createElement("span");
  span.className = "meta-val none";
  span.textContent = errorMsg;
  row.appendChild(span);
  blk.appendChild(row);
  return blk;
}


function escHtml(s) {
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function buildMetaBlock(meta, diffs, section, cardId) {
  const metaBlk = document.createElement("div");
  metaBlk.className = "meta-block";
  let mHtml = "";
  let visibleRows = 0;
  const extMatch = (meta.path || "").match(/\.([0-9a-z]+)(?:[\?#]|$)/i);
  const ext = extMatch ? extMatch[1].toLowerCase() : "";
  const isVideo = ["mp4", "mov", "webm", "avi", "mkv", "m4v"].includes(ext);

  FIELDS.filter(f => f.section === section).forEach(({ key, label }) => {
    const isDiff = diffs.has(key);
    if (window.diffsOnly && !isDiff) return;

    if (!isVideo && (key === "Duration" || key === "AvgBitrate")) return;

    let raw = meta[key], rawDisp = "", disp = "", cls = "meta-val";
    let hasValue = false;
    visibleRows++;
    if (raw === undefined || raw === null || raw === "") {
      disp = "—"; cls += " none";
    } else {
      hasValue = true;
      rawDisp = key === "FileSizeBytes" ? fmtBytes(raw) : String(raw);
      disp = escHtml(rawDisp);
      if (key === "Software") {
        const t = swType(meta);
        if (t === "edit") cls += " sw-edit";
        else if (t === "cam") cls += " sw-cam";
        else if (t === "unk") cls += " sw-unk";
      }
    }
    // diff = red border, same value present across all = green border
    let rowCls = isDiff ? " diff" : (hasValue ? " same" : "");
    if (key === "ParentFolder") rowCls += " meta-pf";

      let onClickHtml = "";
      if (key === "GPSCoordinates" && hasValue) {
        cls += " copyable"; 
        // Convert "12 deg 56' 27.00" N, 77 deg 38' 0.00" E" to decimal
        const r = /(\d+)\s*deg\s*(\d+)'\s*([\d\.]+)"\s*([NS])\s*,\s*(\d+)\s*deg\s*(\d+)'\s*([\d\.]+)"\s*([EW])/i;
        const m = rawDisp.match(r);
        let query = encodeURIComponent(rawDisp).replace(/'/g, "%27");
        if (m) {
          let lat = parseInt(m[1]) + parseInt(m[2])/60 + parseFloat(m[3])/3600;
          if (m[4].toUpperCase() === 'S') lat = -lat;
          let lon = parseInt(m[5]) + parseInt(m[6])/60 + parseFloat(m[7])/3600;
          if (m[8].toUpperCase() === 'W') lon = -lon;
          query = `${lat.toFixed(6)},${lon.toFixed(6)}`;
        }
        onClickHtml = ` onclick="window.open('https://www.google.com/maps/search/?api=1&query=' + '${query}', '_blank');" title="View on Google Maps"`;
      }

    let actualLabel = label;
    let isFallback = false;
    if (key === "_DateTakenComposite" && meta._DateTakenLabel) {
      actualLabel = meta._DateTakenLabel;
      if (meta._DateTakenLabel !== "Date taken") {
        isFallback = true;
      }
    }

    let labelHtml = isFallback 
      ? `<span class="meta-label"><span class="fallback-label">${actualLabel}</span></span>` 
      : `<span class="meta-label">${actualLabel}</span>`;

    let actionHtml = "";
    if (key === "_DateTakenComposite" && cardId && hasValue) {
      actionHtml += `<button class="inline-edit-btn" onclick="startEditDate(${cardId}, '${rawDisp}', event)" title="Edit Date"><span class="material-symbols-rounded">edit</span></button>`;
    }

    if (isFallback && cardId) {
       const fieldMap = {
         "Create Date": "CreateDate",
         "Media Create Date": "MediaCreateDate"
       };
       const fallbackField = fieldMap[actualLabel];
       if (fallbackField) {
         actionHtml += `<button class="inline-promote-btn" onclick="promoteDate(${cardId}, '${fallbackField}', event)" title="Promote to Date taken"><span class="material-symbols-rounded">publish</span></button>`;
       }
    }

    mHtml += `<div class="meta-row${rowCls}">
    ${labelHtml}
    <span class="${cls}"${onClickHtml} style="display:flex; align-items:center;">
      <span style="flex:1;">${disp}</span>
      ${actionHtml}
    </span>
  </div>`;
  });
  if (window.diffsOnly && visibleRows === 0) return null;
  metaBlk.innerHTML = mHtml;
  return metaBlk;
}



/* ── render ────────────────────────────────────────────────── */
function renderResults(list) {
  const tBody = document.getElementById('metadataTableBody');
  if (tBody) tBody.innerHTML = '';

  const valid = list.filter(m => !m.error);
  if (!valid.length) { toast("No valid metadata found"); return; }

  const byPath = Object.fromEntries(list.map(m => [m.path, m]));
  const cs = cards();
  const metas = cs.map(card => {
    const path = card.querySelector(".path-input")?.value?.trim().replace(/^['"\s]+|['"\s]+$/g, "") ?? "";
    let m = byPath[path];
    if (m && !m.error) {
      const parts = path.split(/[\\/]/).filter(Boolean);
      if (parts.length > 1) {
        const parentDir = parts[parts.length - 2];
        m.ParentFolder = parentDir.replace(/\w\S*/g, w => w.charAt(0).toUpperCase() + w.slice(1).toLowerCase());
      } else {
        m.ParentFolder = "—";
      }

      // Date Taken Fallback Logic
      if (m.DateTimeOriginal) {
        m._DateTakenComposite = m.DateTimeOriginal;
        m._DateTakenLabel = "Date taken";
      } else if (m.CreateDate) {
        m._DateTakenComposite = m.CreateDate;
        m._DateTakenLabel = "Create Date";
      } else if (m.MediaCreateDate) {
        m._DateTakenComposite = m.MediaCreateDate;
        m._DateTakenLabel = "Media Create Date";
      } else {
        m._DateTakenComposite = null;
        m._DateTakenLabel = "Date taken";
      }

      if (m.ImageWidth && m.ImageHeight) {
        m.Resolution = `${m.ImageWidth} × ${m.ImageHeight}`;
      } else {
        m.Resolution = "—";
      }

      // Bit Depth merging
      const bd = m.BitDepth || m.BitsPerSample;
      if (bd) {
        const val = parseInt(String(bd).split(' ')[0]);
        m.BitDepth = `${val}-bit`;
      } else {
        m.BitDepth = null;
      }

      // Merge GPS
      if (m.GPSLatitude && m.GPSLongitude) {
        m.GPSCoordinates = `${m.GPSLatitude}, ${m.GPSLongitude}`;
      } else {
        m.GPSCoordinates = null;
      }

      // Merge Duration
      if (!m.Duration) {
        m.Duration = m.MediaDuration || m.TrackDuration || m.PlayTime || null;
      }
    }
    return m ?? { path, error: "File not found or unreadable by ExifTool" };
  });

  const diffs = diffFields(valid);

  cs.forEach((card, i) => {
    const meta = metas[i];

    if (meta.error) {
      card.appendChild(buildErrorBlock(meta.error));
      card.classList.add("st-worst");
      return;
    }

    const mBlk = buildMetaBlock(meta, diffs, "meta", card.dataset.id);
    if (mBlk) card.appendChild(mBlk);

    const qBlk = buildMetaBlock(meta, diffs, "quality", card.dataset.id);
    if (qBlk) card.appendChild(qBlk);
    
    // Build Table Row
    const tBody = document.getElementById('metadataTableBody');
    if (tBody && !meta.error) {
      const tr = document.createElement('tr');
      if (diffs.size > 0) tr.classList.add('row-has-diffs');
      
      const fileName = meta.path.split(/[\\/]/).pop();
      const getCellHtml = (key, val) => {
        const isDiff = diffs.has(key);
        const cellCls = isDiff ? 'cell-diff' : 'cell-same';
        
        let onClickHtml = "";
        let inlineStyle = "";
        
        if (key === "GPSCoordinates" && val) {
          inlineStyle = "cursor: pointer; text-decoration: underline; color: var(--md-sys-color-primary);";
          const r = /(\d+)\s*deg\s*(\d+)'\s*([\d\.]+)"\s*([NS])\s*,\s*(\d+)\s*deg\s*(\d+)'\s*([\d\.]+)"\s*([EW])/i;
          const m = val.match(r);
          let query = encodeURIComponent(val).replace(/'/g, "%27");
          if (m) {
            let lat = parseInt(m[1]) + parseInt(m[2])/60 + parseFloat(m[3])/3600;
            if (m[4].toUpperCase() === 'S') lat = -lat;
            let lon = parseInt(m[5]) + parseInt(m[6])/60 + parseFloat(m[7])/3600;
            if (m[8].toUpperCase() === 'W') lon = -lon;
            query = `${lat.toFixed(6)},${lon.toFixed(6)}`;
          }
          onClickHtml = ` onclick="window.open('https://www.google.com/maps/search/?api=1&query=' + '${query}', '_blank');" title="View on Google Maps"`;
        }
        
        if (key === "_DateTakenComposite" && val && card.dataset.id) {
           inlineStyle = "cursor: pointer;";
           onClickHtml = ` onclick="startEditDate(${card.dataset.id}, '${escHtml(val)}', event)" title="Edit Date"`;
        }
        
        return `<td class="${cellCls}"><span style="${inlineStyle}"${onClickHtml}>${val ? escHtml(val) : '<span style="opacity:0.5">—</span>'}</span></td>`;
      };
      
      tr.innerHTML = `
        <td>
          <div class="thumb-container" style="width:48px; height:48px; border-radius:4px; overflow:hidden; background:var(--md-sys-color-surface-variant); position:relative;">
             <img src="/api/thumbnail?path=${encodeURIComponent(meta.path)}&t=${Date.now()}" class="lazy-thumb" style="width:100%; height:100%; object-fit:cover;">
          </div>
        </td>
        <td style="font-weight: 500;">${escHtml(fileName)}</td>
        ${getCellHtml("_DateTakenComposite", meta._DateTakenComposite)}
        ${getCellHtml("GPSCoordinates", meta.GPSCoordinates)}
        ${getCellHtml("Make", meta.Make)}
        ${getCellHtml("Model", meta.Model)}
        ${getCellHtml("Resolution", meta.Resolution)}
        ${getCellHtml("FileSizeBytes", fmtBytes(meta.FileSizeBytes))}
        <td>
          <div style="display:flex; gap:4px; align-items: center;">
            <button class="action-chip open-btn" style="padding: 0 8px; height: 28px;" onclick="openFile(${card.dataset.id})" title="Open">Open</button>
            <button class="action-chip copy-btn" style="padding: 0 8px; height: 28px;" onclick="copyPath(${card.dataset.id})" title="Copy Path">Copy Path</button>
            <button class="action-chip prop-btn" style="padding: 0 8px; height: 28px;" onclick="openProperties(${card.dataset.id})" title="Properties">Properties</button>
            <button class="md-icon-button" style="width: 28px; height: 28px; margin-left: 4px;" onclick="removeCard(${card.dataset.id})" title="Remove"><span class="material-symbols-rounded" style="font-size: 18px;">close</span></button>
          </div>
        </td>
      `;
      tBody.appendChild(tr);
    }
  });
}

/* ── process ───────────────────────────────────────────────── */
let _processGroupTimer = null;
let _isProcessing = false;

function processGroup() {
  clearTimeout(_processGroupTimer);
  _processGroupTimer = setTimeout(_doProcessGroup, 10);
}

async function _doProcessGroup() {
  try {
    const cs = cards();
    if (cs.length < 2) { toast("Add at least 2 images to compare"); return; }

    const paths = cs.map(c => {
      const pi = c.querySelector(".path-input");
      return pi ? pi.value.trim().replace(/^['"\s]+|['"\s]+$/g, "") : "";
    });
    if (paths.some(p => !p)) { toast("All cards need a file path"); return; }

    clearResults();
    setStatus("Extracting metadata…");

    cs.forEach(c => {
      const skel = document.createElement("div");
      skel.className = "meta-block skeleton-block";
      skel.innerHTML = `<div class="skeleton-line"></div><div class="skeleton-line" style="width:70%"></div><div class="skeleton-line" style="width:85%"></div>`;
      c.appendChild(skel);
    });

    try {
      if (window.currentSyncController) window.currentSyncController.abort();
      window.currentSyncController = new AbortController();

      const res = await fetch("/api/metadata", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ paths }),
        signal: window.currentSyncController.signal
      });
      const text = await res.text();
      let list;
      try {
        list = JSON.parse(text);
      } catch (err) {
        console.error("Backend Error:", text);
        toast("Backend returned non-JSON error. Check console!");
        setStatus("Failed to parse backend response");
        return;
      }

      cs.forEach((c, i) => {
        const skel = c.querySelector('.skeleton-block');
        if (skel) skel.remove();
        if (paths[i]) loadThumb(c.dataset.id, paths[i]);
      });

      renderResults(list);
      setStatus(`Processed ${list.length} image${list.length > 1 ? "s" : ""}`);
    } catch (err) {
      if (err.name === 'AbortError') {
        console.log('Metadata extraction cancelled');
        return;
      }
      console.error("Runtime exception:", err);
      toast("Application runtime error. Check console.");
      setStatus("Error");
    }
  } catch (err) {
    console.error("Critical error in _doProcessGroup:", err);
  }
}

window.cancelSync = function() {
  if (window.currentSyncController) {
    window.currentSyncController.abort();
    window.currentSyncController = null;
  }
  toast("Operation cancelled by user");
  const scrim = document.getElementById('progressScrim');
  if (scrim) scrim.classList.remove('open');
};

/* ── paste metadata ────────────────────────────────────────── */
function executeTargetAction() {
  executeReplace();
}

async function executeReplace() {
  if (window.selectedTargetPaths.size === 0) return;
  
  window.isTargetSelectionMode = false;
  document.getElementById('targetSelectionBar').style.display = 'none';
  document.body.classList.remove('replace-mode');
  
  cards().forEach(c => {
    c.classList.remove('target-selectable');
    c.onclick = null;
  });

  const targets = Array.from(window.selectedTargetPaths);
  const scrim = document.getElementById('progressScrim');
  const pHeadline = document.getElementById('progressHeadline');
  const pText = document.getElementById('progressText');
  const pFill = document.getElementById('progressFill');
  
  if (pHeadline) pHeadline.textContent = "Replacing Media";
  pText.textContent = `Starting replacement of ${targets.length} files...`;
  pFill.style.width = `0%`;
  scrim.classList.add('open');

  try {
    const res = await fetch("/api/file/replace", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source: window.sourceMetadataPath, targets })
    });
    
    const reader = res.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";
    let successCount = 0;
    let errors = [];
    
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      
      buffer += decoder.decode(value, { stream: true });
      let boundary = buffer.indexOf('\n\n');
      while (boundary !== -1) {
        const chunk = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        const lines = chunk.split('\n');
        for (const line of lines) {
          if (line.startsWith('data: ')) {
            const dataStr = line.replace('data: ', '').trim();
            if (!dataStr) continue;
            try {
              const data = JSON.parse(dataStr);
              if (data.error) {
                toast("Error: " + data.error);
                scrim.classList.remove('open');
                return;
              }
              if (data.current_error) {
                errors.push(data.current_error);
                toast("Issue: " + data.current_error.substring(0, 50) + "...");
              }
              if (data.progress !== undefined && data.total) {
                successCount = data.progress;
                const pct = Math.round((data.progress / data.total) * 100);
                pFill.style.width = `${pct}%`;
                pText.textContent = `Replacing... ${data.progress}/${data.total}`;
              }
              if (data.done) {
                pFill.style.width = `100%`;
                pText.textContent = `Replacement Complete!`;
                toast(data.message || "Files replaced successfully");
                if (errors.length > 0) {
                   setTimeout(() => alert(`Some files failed to replace:\n${errors.join('\\n')}`), 500);
                }
                
                setTimeout(() => {
                  scrim.classList.remove('open');
                  
                  // The source file was deleted by the backend, so remove its card from the UI
                  const sourceCard = cards().find(c => {
                    const path = c.querySelector(".path-input")?.value?.trim().replace(/^['"\s]+|['"\s]+$/g, "");
                    return path === window.sourceMetadataPath;
                  });
                  if (sourceCard) {
                    sourceCard.remove();
                  }
                  
                  window.sourceMetadataPath = null;
                  cards().forEach(c => {
                    c.classList.remove('source-card');
                    const btn = c.querySelector(`#cp-meta-${c.dataset.id}`);
                    if (btn) {
                      btn.textContent = "Copy Metadata";
                      btn.onclick = () => copyMetadata(c.dataset.id);
                      btn.classList.remove("ok");
                    }
                  });
                  
                  processGroup(); // Re-scan the remaining duplicate group
                  window.sourceMetadataPath = null;
                }, 1500);
              }
            } catch (err) {}
          }
        }
        boundary = buffer.indexOf('\n\n');
      }
    }
  } catch (e) {
    toast("Network error during replacement");
    scrim.classList.remove('open');
  }
}

function promoteDate(id, fallbackField, event) {
  if (event) event.stopPropagation();
  const card = getCard(id);
  if (!card) return;
  const path = card.querySelector(".path-input")?.value?.trim().replace(/^['"\s]+|['"\s]+$/g, "");
  if (!path) return;
  
  const btn = event ? event.currentTarget : card.querySelector(".inline-promote-btn");
  let originalHtml = "";
  if (btn) {
    originalHtml = btn.innerHTML;
    btn.innerHTML = `<span class="material-symbols-rounded" style="animation: spin 1s linear infinite;">sync</span>`;
    btn.disabled = true;
  }
  
  fetch("/api/metadata/promote_date", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path, fallback_field: fallbackField })
  }).then(r => r.json()).then(data => {
    if (data.error) {
      toast("Error: " + data.error);
      if (btn) { btn.innerHTML = `<span class="material-symbols-rounded" style="color:var(--md-sys-color-error);">error</span>`; btn.disabled = false; }
      setTimeout(() => { if (btn) { btn.innerHTML = originalHtml; btn.disabled = false; } }, 2000);
    } else {
      toast(data.message || "Date promoted successfully");
      if (btn) { btn.innerHTML = `<span class="material-symbols-rounded">check</span>`; btn.classList.add("ok"); }
      setTimeout(() => processGroup(), 800);
    }
  }).catch(e => {
    toast("Network error");
    if (btn) { btn.innerHTML = `<span class="material-symbols-rounded" style="color:var(--md-sys-color-error);">error</span>`; btn.disabled = false; }
    setTimeout(() => { if (btn) { btn.innerHTML = originalHtml; btn.disabled = false; } }, 2000);
  });
}

function exifToHtmlDate(exifDate) {
  if (!exifDate) return "";
  return exifDate.replace(/^(\d{4}):(\d{2}):(\d{2}) /, "$1-$2-$3T");
}

function htmlToExifDate(htmlDate) {
  if (!htmlDate) return "";
  let d = htmlDate.replace("T", " ");
  if (d.length === 16) d += ":00";
  return d.replace(/-/g, ":");
}

function startEditDate(id, rawDisp, event) {
  if (event) event.stopPropagation();
  const card = getCard(id);
  if (!card) return;
  
  const btn = event.currentTarget;
  const valSpan = btn.closest(".meta-val");
  
  if (valSpan.classList.contains("is-editing")) return;
  valSpan.classList.add("is-editing");
  
  valSpan.dataset.originalHtml = valSpan.innerHTML;
  const htmlDate = exifToHtmlDate(rawDisp);
  
  valSpan.innerHTML = `
    <div class="date-edit-container" onclick="event.stopPropagation()">
      <input type="datetime-local" class="date-edit-input" value="${htmlDate}" step="1" id="date-edit-${id}" onkeydown="if(event.key==='Enter') saveEditDate(${id}, event); if(event.key==='Escape') cancelEditDate(${id}, event);">
      <div class="date-edit-actions">
        <button class="md-text-button edit-cancel-btn" onclick="cancelEditDate(${id}, event)">Cancel</button>
        <button class="md-filled-button edit-save-btn" onclick="saveEditDate(${id}, event)">Save</button>
      </div>
    </div>
  `;
  setTimeout(() => {
    const inp = document.getElementById(`date-edit-${id}`);
    if (inp) inp.focus();
  }, 10);
}

function cancelEditDate(id, event) {
  if (event) event.stopPropagation();
  const card = getCard(id);
  if (!card) return;
  const input = card.querySelector(`#date-edit-${id}`);
  if (!input) return;
  
  const valSpan = input.closest(".meta-val");
  valSpan.innerHTML = valSpan.dataset.originalHtml;
  valSpan.classList.remove("is-editing");
}

function saveEditDate(id, event) {
  if (event) event.stopPropagation();
  const card = getCard(id);
  if (!card) return;
  const input = card.querySelector(`#date-edit-${id}`);
  if (!input) return;
  
  const valSpan = input.closest(".meta-val");
  
  const newHtmlDate = input.value;
  if (!newHtmlDate) {
    toast("Date cannot be empty");
    return;
  }
  
  const newExifDate = htmlToExifDate(newHtmlDate);
  const path = card.querySelector(".path-input")?.value?.trim().replace(/^['"\s]+|['"\s]+$/g, "");
  if (!path) return;
  
  const saveBtn = valSpan.querySelector('.edit-save-btn');
  const originalSaveHtml = saveBtn.innerHTML;
  saveBtn.innerHTML = `Saving...`;
  saveBtn.disabled = true;
  valSpan.querySelector('.edit-cancel-btn').disabled = true;
  input.disabled = true;
  
  fetch("/api/metadata/edit_date", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path, date: newExifDate })
  }).then(r => r.json()).then(data => {
    if (data.error) {
      toast("Error: " + data.error);
      saveBtn.innerHTML = originalSaveHtml;
      saveBtn.disabled = false;
      valSpan.querySelector('.edit-cancel-btn').disabled = false;
      input.disabled = false;
    } else {
      toast(data.message || "Date updated successfully");
      saveBtn.innerHTML = `Saved!`;
      saveBtn.classList.add("ok");
      setTimeout(() => processGroup(), 500);
    }
  }).catch(e => {
    toast("Network error");
    saveBtn.innerHTML = originalSaveHtml;
    saveBtn.disabled = false;
    valSpan.querySelector('.edit-cancel-btn').disabled = false;
    input.disabled = false;
  });
}

/* ── init ──────────────────────────────────────────────────── */
sync();

