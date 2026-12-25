function showDiff(path) {
  const folder = state[path];
  if (!folder) return;
  const oldFiles = folder.last_verified_children || [];
  const newFiles = folder.children || [];
  const oldMap = {};
  oldFiles.forEach((f) => (oldMap[f.name] = f));
  const changes = [];

  newFiles.forEach((f) => {
    if (!oldMap[f.name]) {
      changes.push({ type: "added", name: f.name, desc: "New file added." });
    } else if (oldMap[f.name].hash !== f.hash) {
      changes.push({
        type: "changed",
        name: f.name,
        desc: "Hash mismatch",
        oldHash: oldMap[f.name].hash,
        newHash: f.hash,
        oldSize: oldMap[f.name].size,
        newSize: f.size,
      });
    }

    delete oldMap[f.name];
  });
  for (const name in oldMap) {
    changes.push({
      type: "removed",
      name: name,
      desc: "File missing or removed.",
    });
  }

  if (changes.length === 0) {
    diffContent.innerHTML = `<p style="color:var(--text-mid);">No structural file changes detected.</p>`;
  } else {
    let html = `<table class="diff-table">
            <thead><tr><th>File</th><th>Change</th><th>Details</th></tr></thead>
            <tbody>`;

    changes.forEach((c) => {
      let className = "";
      let typeLabel = "";
      if (c.type === "added") {
        className = "diff-added";
        typeLabel = "Added";
      }

      if (c.type === "removed") {
        className = "diff-removed";
        typeLabel = "Removed";
      }

      if (c.type === "changed") {
        className = "diff-changed";
        typeLabel = "Modified";
      }

      let detailsHtml = `<span style="opacity: 0.7;">${escapeHtml(c.desc)}</span>`;
      if (c.type === "changed" && c.oldHash && c.newHash) {
        const oH = c.oldHash.substring(0, 8) + "...";
        const nH = c.newHash.substring(0, 8) + "...";
        const oS = (c.oldSize / 1024 / 1024).toFixed(2) + " MB";
        const nS = (c.newSize / 1024 / 1024).toFixed(2) + " MB";

        detailsHtml = `
                    <div style="font-family: var(--mono); font-size: 11px; margin-top: 4px; display: flex; flex-direction: column; gap: 2px;">
                        <div><span style="color: var(--sev-medium);">Expected:</span> ${oH} (${oS})</div>
                        <div><span style="color: var(--sev-high);">Found:</span> ${nH} (${nS})</div>
                    </div>
                `;
      }

      html += `<tr>
                <td><strong>${escapeHtml(c.name)}</strong></td>
                <td class="${className}">${typeLabel}</td>
                <td>${detailsHtml}</td>
            </tr>`;
    });
    html += `</tbody></table>`;
    diffContent.innerHTML = html;
  }

  diffModal.classList.add("active");
}

// Event Listeners

searchInput.addEventListener("input", () => {
  clearTimeout(window.searchTimeout);

  window.searchTimeout = setTimeout(() => {
    buildSidebarNavigation(treeRoot, searchInput.value);
    if (currentView === "folder") renderFolderView(currentFolderId);
  }, 300);
});

statusFilter.addEventListener("change", () => {
  if (currentView === "folder") renderFolderView(currentFolderId);
});

document.getElementById("btn-expand-all")?.addEventListener("click", () => {
  if (!window.expandedMainFolders) window.expandedMainFolders = new Set();

  document.querySelectorAll(".node").forEach((n) => {
    const childrenEl = n.querySelector(":scope > .node-children");
    const hasSubFolders = childrenEl && childrenEl.querySelector(".node");
    if (hasSubFolders) {
      n.classList.add("expanded");
      if (n.dataset.path) window.expandedMainFolders.add(n.dataset.path);
    }
  });
});

document.getElementById("btn-collapse-all")?.addEventListener("click", () => {
  if (!window.expandedMainFolders) window.expandedMainFolders = new Set();

  document.querySelectorAll(".node").forEach((n) => {
    n.classList.remove("expanded");
    if (n.dataset.path) window.expandedMainFolders.delete(n.dataset.path);
  });
});

document.getElementById("btn-reset-session")?.addEventListener("click", () => {
  if (
    confirm(
      "Are you sure you want to revert all unsaved verification progress and reload the cache?",
    )
  ) {
    location.reload();
  }
});

// Keyboard Navigation State

let currentFocusIndex = -1;
let focusableElements = [];
