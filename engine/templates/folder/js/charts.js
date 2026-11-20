function renderCharts(globalStats) {
  if (typeof Chart === "undefined") return;
  const style = getComputedStyle(document.documentElement);
  const cHigh = style.getPropertyValue("--sev-high").trim();
  const cMed = style.getPropertyValue("--sev-medium").trim();
  const cResolved = style.getPropertyValue("--resolved").trim();
  const cPending = style.getPropertyValue("--text-dim").trim();

  // Verification Donut Chart

  if (charts.verification) charts.verification.destroy();
  const ctxVer = document.getElementById("chart-verification").getContext("2d");

  charts.verification = new Chart(ctxVer, {
    type: "doughnut",
    data: {
      labels: ["Verified", "Needs Re-verify", "Unverified"],
      datasets: [
        {
          data: [
            globalStats.verifiedLeafs,
            globalStats.reverifyLeafs,
            globalStats.unverifiedLeafs,
          ],
          backgroundColor: [cResolved, cMed, cPending],
          borderWidth: 2,
          borderColor: style.getPropertyValue("--bg").trim(),
          hoverOffset: 6,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          position: "bottom",
          labels: {
            color: style.getPropertyValue("--text-hi").trim(),
            usePointStyle: true,
            padding: 20,
          },
        },
        tooltip: tooltipOptions,
      },
      cutout: "82%",
    },
  });

  // Root Folders Progress Bar Chart

  if (charts.rootFolders) charts.rootFolders.destroy();

  const ctxRoot = document
    .getElementById("chart-root-folders")
    .getContext("2d");
  const rootFolders = Object.values(treeRoot.childrenMap);
  const labels = [];
  const verifiedData = [];
  const unverifiedData = [];

  rootFolders.forEach((folder) => {
    labels.push((folder.nodeData && folder.nodeData.name) || folder.path);
    verifiedData.push(folder.computedStats.verifiedLeafs);

    unverifiedData.push(
      folder.computedStats.totalLeafs - folder.computedStats.verifiedLeafs,
    );
  });

  charts.rootFolders = new Chart(ctxRoot, {
    type: "bar",
    data: {
      labels: labels,
      datasets: [
        {
          label: "Verified",
          data: verifiedData,
          backgroundColor: cResolved,
          borderRadius: 4,
        },
        {
          label: "Unverified / Re-verify",
          data: unverifiedData,
          backgroundColor: cPending,
          borderRadius: 4,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { tooltip: tooltipOptions },
      scales: {
        x: { stacked: true, grid: { display: false } },
        y: {
          stacked: true,
          grid: {
            color: style.getPropertyValue("--border-soft").trim(),
            drawBorder: false,
          },
        },
      },
    },
  });
}

// -------------------------------------------------------------------------------------------------

// Folder Specific View (Tree Rendering)

// -------------------------------------------------------------------------------------------------
