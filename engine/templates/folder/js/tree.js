function buildTree(flatState) {
  const root = {
    path: "root",
    childrenMap: {},
    nodeData: {
      name: "Root",
      path: "root",
      is_leaf: false,
      item_count: 0,
      children: [],
      verified: false,
      needs_reverification: false,
      removed: false,
    },
    isRoot: true,
  };
  const paths = Object.keys(flatState).sort();

  paths.forEach((path) => {
    const parts = path.split("/");
    let current = root;
    for (let i = 0; i < parts.length; i++) {
      const part = parts[i];
      if (!current.childrenMap[part]) {
        const subPath = parts.slice(0, i + 1).join("/");

        current.childrenMap[part] = {
          path: subPath,
          childrenMap: {},
          nodeData: flatState[subPath] || {
            name: part,
            path: subPath,
            is_leaf: false,
            item_count: 0,
            children: [],
            verified: false,
            needs_reverification: false,
            removed: false,
          },
        };
      }

      current = current.childrenMap[part];
    }

    current.nodeData = flatState[path];
  });
  return root;
}

// Compute aggregate status for folders

function computeStats(treeNode) {
  if (!treeNode)
    return {
      totalLeafs: 0,
      verifiedLeafs: 0,
      reverifyLeafs: 0,
      unverifiedLeafs: 0,
      removed: false,
      totalFiles: 0,
      verifiedFiles: 0,
    };
  if (treeNode.nodeData && treeNode.nodeData.is_leaf) {
    const isRemoved = treeNode.nodeData.removed;
    const needsRev = treeNode.nodeData.needs_reverification;
    const isVerified = treeNode.nodeData.verified && !needsRev;
    const fileCount =
      treeNode.nodeData.children && !isRemoved
        ? treeNode.nodeData.children.length
        : 0;

    treeNode.computedStats = {
      totalLeafs: isRemoved ? 0 : 1,
      verifiedLeafs: isVerified && !isRemoved ? 1 : 0,
      reverifyLeafs: !isRemoved && needsRev ? 1 : 0,
      unverifiedLeafs: !isRemoved && !isVerified && !needsRev ? 1 : 0,
      removed: isRemoved,
      totalFiles: fileCount,
      verifiedFiles: isVerified && !isRemoved ? fileCount : 0,
    };
    return treeNode.computedStats;
  }

  let stats = {
    totalLeafs: 0,
    verifiedLeafs: 0,
    reverifyLeafs: 0,
    unverifiedLeafs: 0,
    removed: true,
    totalFiles: 0,
    verifiedFiles: 0,
  };
  let hasChildren = false;

  // Count loose files directly in this non-leaf folder

  if (treeNode.nodeData && treeNode.nodeData.children) {
    stats.totalFiles += treeNode.nodeData.children.length;
    if (treeNode.nodeData.verified && !treeNode.nodeData.needs_reverification) {
      stats.verifiedFiles += treeNode.nodeData.children.length;
    }
  }

  for (const key in treeNode.childrenMap) {
    hasChildren = true;
    const childStats = computeStats(treeNode.childrenMap[key]);
    stats.totalLeafs += childStats.totalLeafs;
    stats.verifiedLeafs += childStats.verifiedLeafs;
    stats.reverifyLeafs += childStats.reverifyLeafs;
    stats.unverifiedLeafs += childStats.unverifiedLeafs;
    stats.totalFiles += childStats.totalFiles;
    stats.verifiedFiles += childStats.verifiedFiles;
    if (!childStats.removed) {
      stats.removed = false;
    }
  }

  if (!hasChildren) stats.removed = false;
  treeNode.computedStats = stats;
  return stats;
}

function getStatusBadge(nodeData, computedStats) {
  if (nodeData.removed || (computedStats && computedStats.removed)) {
    return `<span class="badge high">Removed</span>`;
  }

  if (nodeData.is_leaf) {
    if (nodeData.needs_reverification)
      return `<span class="badge medium">Re-verify</span>`;
    if (nodeData.verified)
      return `<span class="badge success" style="background:var(--resolved-dim); color:var(--resolved); border:1px solid rgba(46,213,115,0.3);">Verified</span>`;
    return `<span class="badge info" style="background:var(--text-dim); color:var(--text-hi);">Unverified</span>`;
  } else {
    const pct =
      computedStats.totalLeafs === 0
        ? 0
        : Math.round(
            (computedStats.verifiedLeafs / computedStats.totalLeafs) * 100,
          );
    if (pct === 100 && computedStats.totalLeafs > 0)
      return `<span class="badge success" style="background:var(--resolved-dim); color:var(--resolved); border:1px solid rgba(46,213,115,0.3);">Verified</span>`;
    if (pct > 0) return `<span class="badge medium">${pct}% Verified</span>`;
    return `<span class="badge info" style="background:var(--text-dim); color:var(--text-hi);">Unverified</span>`;
  }
}

// -------------------------------------------------------------------------------------------------

// Sidebar Navigation (Up to 3 levels deep)

// -------------------------------------------------------------------------------------------------

function findNodeByPath(rootNode, path) {
  if (path === "root") return rootNode;
  const parts = path.split("/");
  let current = rootNode;
  for (const part of parts) {
    if (!current.childrenMap[part]) return null;
    current = current.childrenMap[part];
  }

  return current;
}
