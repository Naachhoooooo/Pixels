/* ── add modal ─────────────────────────────────────────────── */
function openAddModal() {
  const wrap = document.getElementById("addModalWrap");
  wrap.classList.add("open");
  setTimeout(() => document.getElementById("addPathsInput").focus(), 60);
}

function closeAddModal(e) {
  if (e && e.target !== document.getElementById("addModalWrap")) return;
  document.getElementById("addModalWrap").classList.remove("open");
  document.getElementById("addPathsInput").value = "";
}

function addModalKeydown(e) {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); confirmAdd(); }
  if (e.key === "Escape") closeAddModal();
}

/* One path per line only — no comma splitting */
function parseMultiPaths(raw) {
  return raw
    .split(/\n/)
    .map(p => p.trim().replace(/^['"\s]+|['"\s]+$/g, ""))
    .filter(Boolean);
}

function confirmAdd() {
  const raw = document.getElementById("addPathsInput").value;
  const paths = parseMultiPaths(raw);
  if (!paths.length) {
    toast("Enter at least one path");
    return;
  }
  paths.forEach(p => addCardWithPath(p));
  document.getElementById("addModalWrap").classList.remove("open");
  document.getElementById("addPathsInput").value = "";
  // Auto-process if we now have at least 2 cards with paths
  if (paths.length && cards().length >= 2) {
    setTimeout(() => processGroup(), 10);
  }
}




