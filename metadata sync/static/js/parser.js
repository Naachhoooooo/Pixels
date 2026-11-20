/* ══════════════════════════════════════════════════════════════
   PATH EXTRACTOR — integrated duplicate navigator
══════════════════════════════════════════════════════════════ */
(function () {
  /* ── state ─────────────────────────────────────────────── */
  let extGroups = [];   // parsed groups: [{label, paths[]}]
  let extIndex = 0;    // current group index within filtered groups (0-based)
  let extOpen = false;

  /* ── DOM refs ───────────────────────────────────────────── */
  const fileInput = () => document.getElementById('extractorFileInput');
  const curEl = () => document.getElementById('extractorCur');
  const totEl = () => document.getElementById('extractorTot');

  /* ── file input wiring ──────────────────────────────────── */
  document.addEventListener('DOMContentLoaded', () => {
    const fi = fileInput();
    if (fi) fi.addEventListener('change', () => {
      if (fi.files[0]) {
        extOpen = true;
        handleExtractorFile(fi.files[0]);
      }
    });

    // Keyboard navigation
    document.addEventListener('keydown', e => {
      if (!extOpen || !extGroups.length) return;
      // Don't fire when user is typing in an input/textarea
      if (['INPUT', 'TEXTAREA'].includes(document.activeElement?.tagName)) return;
      if (e.key === 'ArrowLeft') { e.preventDefault(); extractorPrev(); }
      if (e.key === 'ArrowRight') { e.preventDefault(); extractorNext(); }
      if (e.key.toLowerCase() === 'd') { e.preventDefault(); toggleDiffs(); }
    });
  });

  /* ── drag-and-drop ─────────────────────────────── */
  let _dragEnterCount = 0;

  window.addEventListener('dragenter', e => {
    _dragEnterCount++;
    e.preventDefault();
  });

  window.addEventListener('dragleave', e => {
    _dragEnterCount--;
    if (_dragEnterCount <= 0) {
      _dragEnterCount = 0;
    }
  });

  window.addEventListener('dragover', e => { e.preventDefault(); });

  window.addEventListener('drop', e => {
    e.preventDefault();
    _dragEnterCount = 0;
    const file = e.dataTransfer?.files?.[0];
    if (file && (file.name.endsWith('.txt') || file.name.endsWith('.json'))) handleExtractorFile(file);
  });

  /* ── parse file ─────────────────────────────────────────── */
  function handleExtractorFile(file) {
    setStatus("Parsing duplicates file...");
    toast(`Loading ${file.name}...`);
    
    // Check if it's JSON from ExifTool
    if (file.name.endsWith('.json')) {
      const reader = new FileReader();
      reader.onload = e => {
        try {
          const data = JSON.parse(e.target.result);
          if (Array.isArray(data)) {
            extGroups = [{ label: 'JSON Import', paths: data.map(m => m.SourceFile || m.path).filter(Boolean) }];
            finishLoad();
          }
        } catch (err) { toast('Error parsing JSON'); }
      };
      reader.readAsText(file);
      return;
    }

    const reader = new FileReader();
    reader.onload = e => {
        extGroups = parseExtractorFile(e.target.result);
        finishLoad();
    };

    reader.onerror = () => {
      toast('Could not read file');
    };

    reader.readAsText(file);

    function finishLoad() {
          if (!extGroups.length) {
            extOpen = false;
            toast('No duplicate groups found in this file');
            return;
          }
          setStatus("File parsed successfully.");
          document.getElementById('actionBarNavControls').style.display = 'flex';
          renderNav();
          extractorLoadCurrent();
    }
  }

  /* ── format detection helpers ───────────────────────────── */
  function detectFileFormat(lines) {
    for (const line of lines) {
      const t = line.trim();
      // New format: "Name - <path> - N files"
      if (/^Name - .+ - \d+ files/.test(t)) return 'name-ref';
      // Original format: "Found N similar/duplicate files"
      if (/^Found \d+/.test(t) && t.includes('similar')) return 'found-similar';
    }
    return 'unknown';
  }

  function parseExtractorFile(text) {
    const lines = text.split('\n');
    const groups = [];
    let current = null;
    const fmt = detectFileFormat(lines);

    if (fmt === 'name-ref') {
      for (let line of lines) {
        line = line.trim();

        if (/^Name - .+ - \d+ files/.test(line)) {
          if (current && current.paths.length) groups.push(current);

          const m = line.match(/^Name - (.+?) - \d+ files/);
          const fullPath = m ? m[1] : line;

          const sep = fullPath.includes('/') ? '/' : '\\\\';
          const parts = fullPath.split(sep).filter(Boolean);
          const filename = parts[parts.length - 1] || fullPath;

          current = { label: `Name match: ${filename}`, paths: [] };

        } else if (current && line.startsWith('Reference file - ')) {
          const m = line.match(/^Reference file - "([^"]+)"/);
          if (m) current.paths.push(m[1]);

        } else if (current && line.startsWith('"')) {
          const m = line.match(/^"([^"]+)"/);
          if (m && !current.paths.includes(m[1])) current.paths.push(m[1]);
        }
      }
      if (current && current.paths.length) groups.push(current);

    } else {
      for (let line of lines) {
        line = line.trim();
        if (line.startsWith('Found ') && line.includes('similar')) {
          if (current && current.paths.length) groups.push(current);
          current = { label: line, paths: [] };
        } else if (current && line.startsWith('"')) {
          const m = line.match(/^"([^"]+)"/);
          if (m) current.paths.push(m[1]);
        }
      }
      if (current && current.paths.length) groups.push(current);
    }

    return groups;
  }

  /* ── navigation ─────────────────────────────────────────── */
  window.extractorPrev = function () {
    if (!extGroups.length) return;
    extIndex = (extIndex - 1 + extGroups.length) % extGroups.length;
    animateCounter();
    renderNav();
    extractorLoadCurrent();
  };

  window.extractorNext = function () {
    if (!extGroups.length) return;
    extIndex = (extIndex + 1) % extGroups.length;
    animateCounter();
    renderNav();
    extractorLoadCurrent();
  };

  function animateCounter() {
    const el = curEl();
    el.classList.remove('flip');
    void el.offsetWidth; // reflow
    el.classList.add('flip');
  }

  /* ── render nav bar ──────────────────────────────────────── */
  function renderNav() {
    if (!extGroups.length) {
      curEl().textContent = 0;
      totEl().textContent = 0;
      return;
    }

    const g = extGroups[extIndex];
    curEl().textContent = extIndex + 1;
    totEl().textContent = extGroups.length;
    
    // Label logic...v/next button states
    document.getElementById('extPrevBtn').disabled = false;
    document.getElementById('extNextBtn').disabled = false;
  }

  function escHtmlLocal(s) {
    return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  }

  /* ── load paths into main cards ─────────────────────────── */
  window.extractorLoadCurrent = function () {
    if (!extGroups.length) {
      cards().forEach(c => c.remove());
      sync();
      return;
    }
    const g = extGroups[extIndex];

    // Clear existing cards
    cards().forEach(c => c.remove());
    sync();
    window.sourceMetadataPath = null;
    if (typeof cancelTargetSelection === "function") {
      cancelTargetSelection();
    }

    // Use requestAnimationFrame for instant rendering
    requestAnimationFrame(() => {
      g.paths.forEach(p => addCardWithPath(p));

      // Auto-process if 2+ cards
      if (g.paths.length >= 2) {
        // Immediate process instead of 250ms delay
        processGroup();
      }
    });
  };

  /* ── clear ──────────────────────────────────────────────── */
  window.extractorClear = function () {
    extGroups = [];
    extIndex = 0;
    extOpen = false;
    document.getElementById('actionBarNavControls').style.display = 'none';
    // reset file input
    const fi = fileInput();
    if (fi) fi.value = '';
    setStatus("Cleared metadata groups.");
  };



})(); // end IIFE
