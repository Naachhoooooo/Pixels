function renderHomeView() {
  const g = treeRoot.computedStats;

  document.getElementById("stat-total").textContent =
    g.totalLeafs.toLocaleString();

  document.getElementById("stat-verified").textContent =
    g.verifiedLeafs.toLocaleString();

  document.getElementById("stat-reverify").textContent =
    g.reverifyLeafs.toLocaleString();

  document.getElementById("stat-unverified").textContent =
    g.unverifiedLeafs.toLocaleString();

  document.getElementById("stat-total-files").textContent =
    g.totalFiles.toLocaleString();

  document.getElementById("stat-verified-files").textContent =
    g.verifiedFiles.toLocaleString();
  updateGlobalProgress();
  const isEmpty = Object.keys(state).length === 0;

  document.getElementById("dashboard-grid").style.display = isEmpty
    ? "none"
    : "grid";

  document.getElementById("charts-grid").style.display = isEmpty
    ? "none"
    : "grid";

  document.getElementById("empty-state").style.display = isEmpty
    ? "block"
    : "none";
  if (!isEmpty) {
    renderCharts(g);
  }
}

function renderPendingView() {
  const pendingContainer = document.getElementById("pendingContainer");
  pendingContainer.innerHTML = "";

  // Collect all leaf folders that need work

  const pendingNodes = [];
  const traverse = (node) => {
    if (!node) return;
    const s = node.computedStats;
    if (node.nodeData && node.nodeData.is_leaf) {
      if (s && (s.reverifyLeafs > 0 || s.unverifiedLeafs > 0)) {
        pendingNodes.push(node);
      }
    }

    for (const k in node.childrenMap) {
      traverse(node.childrenMap[k]);
    }
  };
  traverse(treeRoot);
  if (pendingNodes.length === 0) {
    pendingContainer.innerHTML = `<div style="padding: 30px; text-align: center; color: var(--text-mid);">
            <svg width="48" height="48" fill="none" stroke="currentColor" stroke-width="1.5" viewBox="0 0 24 24" style="margin-bottom:16px; opacity: 0.5;"><path stroke-linecap="round" stroke-linejoin="round" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z"></path></svg>
            <div style="font-size: 16px; font-weight: 600; color: var(--text-hi);">All caught up!</div>
            <div style="margin-top: 8px;">No pending verification tasks remaining.</div>
        </div>`;
    return;
  }

  // Sort by path so it's ordered naturally

  pendingNodes.sort((a, b) => a.path.localeCompare(b.path));

  // Create a mock treeNode with these as direct children

  const mockRoot = { childrenMap: {} };

  pendingNodes.forEach((n, idx) => {
    // We inject it directly into the mock root so it renders flat!

    mockRoot.childrenMap["pending_" + idx] = n;
  });
  renderTree(mockRoot, pendingContainer, "", "all");
  setTimeout(updateFocusableElements, 100);
}

function renderFolderView(folderId) {
  const targetNode = findNodeByPath(treeRoot, folderId);
  if (!targetNode) return;
  treeContainer.innerHTML = "";
  const filterText = searchInput.value;
  const filterStatus = statusFilter.value;

  // If the selected node is a leaf (no child subdirectories), wrap it so it renders instead of staying blank
  if (Object.keys(targetNode.childrenMap).length === 0) {
    if (!window.expandedMainFolders) window.expandedMainFolders = new Set();
    window.expandedMainFolders.add(targetNode.nodeData.path);
    const leafWrapper = { childrenMap: { [targetNode.path]: targetNode } };
    renderTree(leafWrapper, treeContainer, filterText, filterStatus);
  } else {
    // Render the target folder's children subdirectories
    renderTree(targetNode, treeContainer, filterText, filterStatus);
  }
  setTimeout(updateFocusableElements, 100);
}

function renderTree(treeNode, container, filterText, filterStatus) {
  for (const key in treeNode.childrenMap) {
    const childNode = treeNode.childrenMap[key];
    const data = childNode.nodeData;
    const stats = childNode.computedStats;
    let show = true;
    if (filterText) {
      show = data.path.toLowerCase().includes(filterText.toLowerCase());
    }

    if (show && filterStatus !== "all") {
      if (data.is_leaf) {
        if (
          filterStatus === "needs_reverification" &&
          !data.needs_reverification
        )
          show = false;
        if (
          filterStatus === "unverified" &&
          (data.verified || data.needs_reverification)
        )
          show = false;
        if (
          filterStatus === "verified" &&
          (!data.verified || data.needs_reverification)
        )
          show = false;
      } else {
        if (
          filterStatus === "needs_reverification" &&
          stats.reverifyLeafs === 0
        )
          show = false;
        if (
          filterStatus === "verified" &&
          (stats.verifiedLeafs !== stats.totalLeafs || stats.totalLeafs === 0)
        )
          show = false;
        if (filterStatus === "unverified" && stats.unverifiedLeafs === 0)
          show = false;
      }
    }

    const nodeEl = document.createElement("div");
    nodeEl.className = "node";
    nodeEl.dataset.path = data.path;

    // Remove left margin to allow indentation guide css to work correctly

    nodeEl.style.margin = "2px 0";

    let toggleHtml =
      Object.keys(childNode.childrenMap).length === 0
        ? `<div class="node-toggle" style="opacity:0; width:16px;"></div>`
        : `<div class="node-toggle">${ICON_CHEVRON}</div>`;
    let iconHtml = `<span style="color:var(--text-mid); margin-right:8px; display:flex;">${ICON_FOLDER}</span>`;
    let pct = 0;
    if (stats.totalLeafs > 0) {
      pct = (stats.verifiedLeafs / stats.totalLeafs) * 100;
    }

    let actionsHtml = "";
    const scanDir = "__SCAN_DIR__";
    const baseDir =
      scanDir === "__SCAN_DIR__"
        ? "D:\\RClone - Active"
        : scanDir.replace(/\//g, "\\");

    const folderRelPath =
      data.path === "root" ? "" : data.path.replace(/\//g, "\\");

    let folderAbsPath = folderRelPath
      ? `${baseDir}\\${folderRelPath}`
      : baseDir;
    folderAbsPath = folderAbsPath.replace(/\\\\/g, "\\");
    const escapedFolderPath = encodeURIComponent(folderAbsPath);
    actionsHtml += `<button class="btn fc-btn action-copy" data-copy="${escapeHtml(folderAbsPath)}" title="Copy Path" style="color:var(--text-mid); border: 1px solid var(--border-soft);">Path</button>`;
    actionsHtml += `<a href="pixels://open/?${escapedFolderPath}" class="btn fc-btn action-open-link" title="Open Folder" style="color:var(--text-mid); border: 1px solid var(--border-soft); display:flex; align-items:center; justify-content:center;">Folder</a>`;
    if (data.needs_reverification) {
      actionsHtml += `<button class="btn fc-btn warn diff-btn" data-path="${escapeHtml(data.path)}">View Changes</button>`;
    }

    if (data.verified && !data.needs_reverification) {
      actionsHtml += `<button class="btn fc-btn undo-btn" data-path="${escapeHtml(data.path)}" style="background:var(--bg-mid); color:var(--text-mid); border: 1px solid var(--border-soft);">Undo</button>`;
    } else {
      actionsHtml += `<button class="btn fc-btn primary mark-btn" data-path="${escapeHtml(data.path)}">Mark Verified</button>`;
    }

    let countText = "";
    if (Object.keys(childNode.childrenMap).length > 0) {
      const remaining = stats.totalLeafs - stats.verifiedLeafs;

      countText = `<span style="display:flex; align-items:center; gap:4px; padding: 2px 6px; background: rgba(255,255,255,0.05); color: var(--text-mid); border-radius: 4px; font-weight: 500;">
                <svg width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z"></path></svg>
                ${remaining} remaining
            </span>`;
    } else {
      countText = `<span style="display:flex; align-items:center; gap:4px; padding: 2px 6px; background: rgba(255,255,255,0.05); color: var(--text-mid); border-radius: 4px; font-weight: 500;">
                <svg width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M7 21h10a2 2 0 002-2V9.414a1 1 0 00-.293-.707l-5.414-5.414A1 1 0 0012.586 3H7a2 2 0 00-2 2v14a2 2 0 002 2z"></path></svg>
                ${data.item_count} files
            </span>`;
    }

    nodeEl.innerHTML = `
            <div class="node-content">
                <div class="nav-progress-bg" style="width: ${pct}%;"></div>
                ${toggleHtml}

                ${iconHtml}
                <div class="node-info">
                    <span class="node-name">${escapeHtml(data.name)}</span>
                    <span class="node-count">${countText}</span>
                    ${getStatusBadge(data, stats)}
                </div>
                <div class="node-actions">
                    ${actionsHtml}
                </div>
            </div>
            <div class="node-children"></div>
        `;
    const childrenContainer = nodeEl.querySelector(".node-children");

    // Render files if this node contains loose files (only when show is true)

    if (show && data.children && data.children.length > 0) {
      let filesHtml =
        '<div class="folder-files" style="padding-left: 24px; display: flex; flex-direction: column; gap: 4px; margin-top: 8px;">';

      data.children.forEach((f) => {
        const scanDir = "__SCAN_DIR__";
        const baseDir =
          scanDir === "__SCAN_DIR__"
            ? "D:\\RClone - Active"
            : scanDir.replace(/\//g, "\\");

        const filePath =
          data.path === "root" ? f.name : `${data.path}\\${f.name}`;

        // Construct the absolute path

        let absPath = `${baseDir}\\${filePath}`.replace(/\\\\/g, "\\");
        const escapedPath = encodeURIComponent(absPath);

        filesHtml += `
                    <div class="file-path-row">
                        <div style="display:flex; align-items:center; gap:8px;">
                            <span style="color:var(--text-dim);">${ICON_FILE}</span>
                            <span class="file-path-text">${escapeHtml(f.name)}</span>
                        </div>
                        <div class="file-path-actions">
                            <button class="btn fc-btn action-copy" data-copy="${escapeHtml(f.name)}" title="Copy Filename" style="font-size: 11px; padding: 2px 8px; color:var(--text-mid); border: 1px solid var(--border-soft);">Filename</button>
                            <button class="btn fc-btn action-copy" data-copy="${escapeHtml(absPath)}" title="Copy Path" style="font-size: 11px; padding: 2px 8px; color:var(--text-mid); border: 1px solid var(--border-soft);">Path</button>
                            <a href="pixels://open/?${escapedPath}" class="btn action-open-link" title="Open File">Open</a>
                        </div>
                    </div>
                `;
      });
      filesHtml += "</div>";
      childrenContainer.innerHTML += filesHtml;
    }

    if (
      Object.keys(childNode.childrenMap).length > 0 ||
      (data.children && data.children.length > 0)
    ) {
      const content = nodeEl.querySelector(".node-content");

      // Restore expanded state from cache

      if (
        window.expandedMainFolders &&
        window.expandedMainFolders.has(data.path)
      ) {
        nodeEl.classList.add("expanded");
      }

      content.addEventListener("click", (e) => {
        if (e.target.closest("button") || e.target.closest("a")) return;
        nodeEl.classList.toggle("expanded");

        // Save expanded state to cache

        if (!window.expandedMainFolders) window.expandedMainFolders = new Set();
        if (nodeEl.classList.contains("expanded")) {
          window.expandedMainFolders.add(data.path);
        } else {
          window.expandedMainFolders.delete(data.path);
        }
      });
    }

    nodeEl.querySelectorAll(".action-copy").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        if (btn.dataset.copy !== undefined) {
          copyInline(btn, btn.dataset.copy);
        }
      });
    });
    nodeEl.querySelectorAll(".action-open-link").forEach((link) => {
      link.addEventListener("click", (e) => e.stopPropagation());
    });
    const markBtn = nodeEl.querySelector(".mark-btn");
    if (markBtn)
      markBtn.addEventListener("click", () => markVerified(data.path));
    const undoBtn = nodeEl.querySelector(".undo-btn");
    if (undoBtn)
      undoBtn.addEventListener("click", () => undoVerified(data.path));
    const diffBtn = nodeEl.querySelector(".diff-btn");
    if (diffBtn) diffBtn.addEventListener("click", () => showDiff(data.path));
    let hasRecursiveChildren = false;
    if (Object.keys(childNode.childrenMap).length > 0) {
      renderTree(childNode, childrenContainer, filterText, filterStatus);
      if (childrenContainer.children.length > 0) {
        hasRecursiveChildren = true;
      }

      if (filterText && childrenContainer.innerHTML !== "") {
        nodeEl.classList.add("expanded");
      }
    }

    if (show || hasRecursiveChildren) {
      container.appendChild(nodeEl);
    }
  }
}
