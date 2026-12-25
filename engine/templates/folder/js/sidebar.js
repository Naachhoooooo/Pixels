function buildSidebarNavigation(rootNode, filterText = "") {
  const navMenu = document.getElementById("nav-menu");
  let html = `
    <div class="nav-item ${currentView === "home" ? "active" : ""}" data-target="home" title="Overview Dashboard" style="position: sticky; top: -1px; z-index: 10; background: var(--sidebar); box-shadow: 0 4px 10px rgba(0,0,0,0.1);">
        <svg class="nav-icon" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0a1 1 0 001-1v-4a1 1 0 011-1h2a1 1 0 011 1v4a1 1 0 001 1m-6 0h6"></path></svg>
        <span class="nav-label">Overview Dashboard</span>
    </div>
    <div class="nav-item ${currentView === "pending" ? "active" : ""}" data-target="pending" title="Pending Tasks">
        <svg class="nav-icon" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2"></path></svg>
        <span class="nav-label">Pending Tasks</span>
    </div>
    <div class="nav-item ${currentFolderId === "root" && currentView === "folder" ? "active" : ""}" data-target="root" title="Tree" style="border-bottom: 1px solid var(--border-soft); margin-bottom: 8px; padding-bottom: 12px;">
        <svg class="nav-icon" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="m17 14 3 3.3a1 1 0 0 1-.7 1.7H4.7a1 1 0 0 1-.7-1.7L7 14h-.3a1 1 0 0 1-.7-1.7L9 9h-.2a1 1 0 0 1-.8-1.6l3.2-4.3a1 1 0 0 1 1.6 0l3.2 4.3a1 1 0 0 1-.8 1.6H15l3 3.3a1 1 0 0 1-.7 1.7H17ZM12 19v3"></path></svg>
        <span class="nav-label">Tree</span>
    </div>
    `;

  const matchesFilter = (n, txt) => {
    if (!txt) return true;
    if (n.path.toLowerCase().includes(txt.toLowerCase())) return true;
    for (const key in n.childrenMap) {
      if (matchesFilter(n.childrenMap[key], txt)) return true;
    }

    return false;
  };

  function buildNavLevel(node, depth, maxDepth = 2) {
    if (depth > maxDepth) return "";
    let result = "";
    const children = Object.values(node.childrenMap).sort((a, b) =>
      ((a.nodeData && a.nodeData.name) || a.path).localeCompare(
        (b.nodeData && b.nodeData.name) || b.path,
      ),
    );
    for (const child of children) {
      if (!matchesFilter(child, filterText)) continue;
      const stats = child.computedStats;
      let progress = 100;
      if (stats.totalLeafs > 0) {
        progress = (stats.verifiedLeafs / stats.totalLeafs) * 100;
      } else if (!child.nodeData.is_leaf) {
        progress = 0;
      }

      const badgeHtml =
        progress === 100
          ? `<span class="nav-badge" style="background: rgba(46,160,67,0.15); color: #3fb950;"><svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.5" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M5 13l4 4L19 7"></path></svg></span>`
          : `<span class="nav-badge">${stats.totalLeafs - stats.verifiedLeafs}</span>`;
      const hasSubFolders = Object.keys(child.childrenMap).length > 0;
      const indent = (depth - 1) * 16;
      const targetId = child.path;

      // Render this item

      result += `
            <div class="nav-item nav-folder-item ${currentFolderId === targetId && currentView === "folder" ? "active" : ""}" data-target="${escapeHtml(targetId)}" style="padding-left: ${16 + indent}px;">
                <div class="nav-progress-bg" style="width: ${progress}%;"></div>
                <div style="display:flex; align-items:center; flex:1; overflow:hidden;">
                    ${hasSubFolders && depth < maxDepth ? `<div class="nav-chevron" style="margin-right: 4px; width:20px; height:20px; display:flex; align-items:center; justify-content:center; border-radius:4px;">${ICON_CHEVRON}</div>` : '<div style="width:24px;"></div>'}
                    <span style="color:var(--text-dim); margin-right:6px; display:flex;">${ICON_FOLDER}</span>
                    <span class="nav-label" title="${escapeHtml((child.nodeData && child.nodeData.name) || child.path)}" style="white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${escapeHtml((child.nodeData && child.nodeData.name) || child.path)}</span>
                </div>
                ${badgeHtml}
            </div>`;

      // Render children recursively

      if (hasSubFolders && depth < maxDepth) {
        // Determine if this folder should be expanded

        let isExpanded = false;
        if (filterText) {
          isExpanded = true;
        } else if (isFirstRender) {
          // On first load, expand level 1 and the active folder's path

          isExpanded =
            depth === 1 ||
            (currentFolderId && currentFolderId.startsWith(targetId));
          if (isExpanded) expandedFolders.add(targetId);
        } else {
          // On subsequent renders, use the preserved state or active path

          isExpanded =
            expandedFolders.has(targetId) ||
            (currentFolderId && currentFolderId.startsWith(targetId));
          if (isExpanded) expandedFolders.add(targetId);
        }

        const display = isExpanded ? "block" : "none";

        result += `<div class="nav-submenu" id="submenu-${btoa(unescape(encodeURIComponent(targetId))).replace(/[^a-zA-Z0-9]/g, "")}" style="display: ${display}; position: relative;">
                    <div style="position: absolute; left: ${16 + indent + 10}px; top: 0; bottom: 0; width: 1px; background: var(--border-soft); z-index: 0;"></div>
                    ${buildNavLevel(child, depth + 1, maxDepth)}
                </div>`;
      }
    }

    return result;
  }

  // Pass the root's children, which are the top level folders

  html += buildNavLevel(rootNode, 1, 1);
  navMenu.innerHTML = html;

  // Attach event listeners

  navMenu.querySelectorAll(".nav-item").forEach((item) => {
    // Toggle chevron click

    const chevron = item.querySelector(".nav-chevron");
    const toggleSubmenu = (e) => {
      if (e) e.stopPropagation();
      const targetId = item.dataset.target;
      const submenuId =
        "submenu-" +
        btoa(unescape(encodeURIComponent(targetId))).replace(
          /[^a-zA-Z0-9]/g,
          "",
        );
      const submenu = document.getElementById(submenuId);
      if (submenu) {
        const isExpanded = submenu.style.display === "block";
        submenu.style.display = isExpanded ? "none" : "block";
        if (chevron)
          chevron.style.transform = isExpanded
            ? "rotate(0deg)"
            : "rotate(90deg)";
        if (isExpanded) {
          expandedFolders.delete(targetId);
        } else {
          expandedFolders.add(targetId);
        }
      }
    };
    if (chevron) {
      chevron.addEventListener("click", toggleSubmenu);

      // Initial chevron state

      const targetId = item.dataset.target;
      const submenuId =
        "submenu-" +
        btoa(unescape(encodeURIComponent(targetId))).replace(
          /[^a-zA-Z0-9]/g,
          "",
        );
      const submenu = document.getElementById(submenuId);
      if (submenu && submenu.style.display === "block") {
        chevron.style.transform = "rotate(90deg)";
      }
    }

    item.addEventListener("click", () => {
      const target = item.dataset.target;
      if (target === "home") {
        navigateTo("home");
      } else if (target === "pending") {
        navigateTo("pending");
      } else {
        navigateTo("folder", target);
      }
    });

    item.addEventListener("dblclick", (e) => {
      if (item.dataset.target !== "home") {
        toggleSubmenu(e);
      }
    });
  });
  isFirstRender = false;
}

function updateGlobalProgress() {
  const g = treeRoot.computedStats;
  const total = g.totalLeafs;
  const verified = g.verifiedLeafs;
  const reverify = g.reverifyLeafs;
  const unverified = g.unverifiedLeafs;
  const pctVerified = total === 0 ? 0 : (verified / total) * 100;
  const pctReverify = total === 0 ? 0 : (reverify / total) * 100;
  const pctUnverified = total === 0 ? 0 : (unverified / total) * 100;
  const progText = document.getElementById("sidebar-progress-text");
  if (progText) progText.textContent = Math.round(pctVerified) + "%";
  const countVer = document.getElementById("sidebar-count-verified");
  if (countVer) countVer.textContent = verified;
  const countRev = document.getElementById("sidebar-count-reverify");
  if (countRev) countRev.textContent = reverify;
  const countTot = document.getElementById("sidebar-count-total");
  if (countTot) countTot.textContent = total;

  // Sidebar multi-segmented bar
  const barVer = document.getElementById("sidebar-prog-verified");
  if (barVer) barVer.style.width = pctVerified + "%";
  const barRev = document.getElementById("sidebar-prog-reverify");
  if (barRev) barRev.style.width = pctReverify + "%";
  const barUnver = document.getElementById("sidebar-prog-unverified");
  if (barUnver) barUnver.style.width = pctUnverified + "%";

  // Top glowing multi-segmented bar
  const topVer = document.getElementById("top-prog-verified");
  if (topVer) topVer.style.width = pctVerified + "%";
  const topRev = document.getElementById("top-prog-reverify");
  if (topRev) topRev.style.width = pctReverify + "%";
  const topUnver = document.getElementById("top-prog-unverified");
  if (topUnver) topUnver.style.width = pctUnverified + "%";
}
