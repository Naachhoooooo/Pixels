/* ── theme toggle ──────────────────────────────────────────── */
function toggleTheme() {
  const isDark = document.body.getAttribute('data-theme') === 'dark';
  const newTheme = isDark ? 'light' : 'dark';
  document.body.setAttribute('data-theme', newTheme);
  localStorage.setItem('theme', newTheme);
  updateThemeIcon(newTheme);
}

function updateThemeIcon(theme) {
  const icon = document.getElementById('themeIcon');
  if (!icon) return;
  if (theme === 'light') {
    icon.textContent = 'light_mode';
  } else {
    icon.textContent = 'dark_mode';
  }
}

function toggleSettingsPopover(e) {
  e.stopPropagation();
  const pop = document.getElementById('settingsPopover');
  pop.classList.toggle('show');
}

document.addEventListener('click', (e) => {
  const pop = document.getElementById('settingsPopover');
  const btn = document.getElementById('settingsBtn');
  if (pop && pop.classList.contains('show') && !pop.contains(e.target) && e.target !== btn) {
    pop.classList.remove('show');
  }
});

function toggleDiffs() {
  window.diffsOnly = document.getElementById('diffToggleCheckbox').checked;
  document.body.classList.toggle('diffs-only', window.diffsOnly);
  if (typeof processGroup === 'function') processGroup();
}

let currentViewMode = 'cards';
function setViewMode(mode) {
  currentViewMode = mode;
  document.getElementById('viewModeCards').classList.toggle('active', mode === 'cards');
  document.getElementById('viewModeTable').classList.toggle('active', mode === 'table');
  
  if (mode === 'cards') {
    document.getElementById('cardsWrap').style.display = 'flex';
    document.getElementById('tableWrap').style.display = 'none';
  } else {
    document.getElementById('cardsWrap').style.display = 'none';
    document.getElementById('tableWrap').style.display = 'block';
  }
  sync();
}

(function () {
  const saved = localStorage.getItem('theme') || (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
  document.body.setAttribute('data-theme', saved);
  window.addEventListener('DOMContentLoaded', () => {
    updateThemeIcon(saved);
    
    // Centralized Card Selection Listener (Event Delegation)
    const wrap = document.getElementById('cardsWrap');
  });
})();

/* ── constants ─────────────────────────────────────────────── */
const FIELDS = [
  { key: "ParentFolder", label: "Parent folder", section: "meta" },
  { key: "_DateTakenComposite", label: "Date taken", section: "meta" },
  { key: "GPSCoordinates", label: "GPS", section: "meta" },
  { key: "Make", label: "Make", section: "meta" },
  { key: "Model", label: "Model", section: "meta" },
  { key: "Resolution", label: "Resolution", section: "quality" },
  { key: "Duration", label: "Duration", section: "quality" },
  { key: "BitDepth", label: "Bit depth", section: "quality" },
  { key: "AvgBitrate", label: "Bitrate", section: "quality" },
  { key: "FileSizeBytes", label: "File size", section: "quality" },
];

// Maps frontend field keys to actual exiftool tag names for sync operations.
// Fields that are derived client-side (ParentFolder, Resolution, FileSizeBytes) are excluded.
const FIELD_TO_EXIF_MAP = {
  "_DateTakenComposite": ["DateTimeOriginal", "CreateDate", "MediaCreateDate"],
  "GPSCoordinates": ["GPSLatitude", "GPSLatitudeRef", "GPSLongitude", "GPSLongitudeRef"],
  "Make": ["Make"],
  "Model": ["Model"],
  "Duration": ["Duration", "MediaDuration", "TrackDuration", "PlayTime"],
  "BitDepth": ["BitDepth", "BitsPerSample"],
  "AvgBitrate": ["AvgBitrate"],
};

// Fields that cannot be synced (derived or read-only)
const NON_SYNCABLE_FIELDS = new Set(["ParentFolder", "Resolution", "FileSizeBytes"]);

/* ── state ────────────────────────────────────────────────── */
let uid = 0;
window.sourceMetadataPath = null;
window.diffsOnly = false;
window.currentSyncController = null;

/* ── helpers ───────────────────────────────────────────────── */
const cards = () => [...document.querySelectorAll(".card")];
const getCard = id => document.querySelector(`.card[data-id="${id}"]`);
const setStatus = t => document.getElementById("status").textContent = t;

function toast(msg, ms = 2200) {
  const el = document.getElementById("toast");
  el.textContent = msg; el.classList.add("show");
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.remove("show"), ms);
}

function sync() {
  const n = cards().length;
  if (n === 0) {
    document.getElementById("emptyState").style.display = "flex";
    document.getElementById("cardsWrap").style.display = "flex";
    document.getElementById("tableWrap").style.display = "none";
  } else {
    document.getElementById("emptyState").style.display = "none";
    if (currentViewMode === 'cards') {
      document.getElementById("cardsWrap").style.display = "flex";
      document.getElementById("tableWrap").style.display = "none";
    } else {
      document.getElementById("cardsWrap").style.display = "none";
      document.getElementById("tableWrap").style.display = "block";
    }
  }
  setStatus(n ? `Processed ${n} image${n > 1 ? "s" : ""}` : "");
}

function fmtBytes(b) {
  if (b === null || b === undefined) return null;
  if (b === 0) return "0 B";
  if (b >= 1048576) return (b / 1048576).toFixed(2) + " MB";
  if (b >= 1024) return (b / 1024).toFixed(1) + " KB";
  return b + " B";
}

function swType(meta) { return meta._swType || "none"; }

/* ── path auto-resize (up to 3 lines) ─────────────────────── */
const LINE_H_PX = 13 * 1.4;   // font-size × line-height
const MAX_LINES = 3;
const PATH_PAD_V = 0;             // textarea has no extra padding beyond line-height

function autoResizePath(el) {
  el.style.height = "auto";
  const maxH = Math.ceil(LINE_H_PX * MAX_LINES);
  const needed = el.scrollHeight;
  el.style.height = Math.min(needed, maxH) + "px";
  el.style.overflowY = needed > maxH ? "auto" : "hidden";
}

