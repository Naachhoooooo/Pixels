function computeGlobalStats(rows) {
  const sev = { high: 0, medium: 0, low: 0, info: 0 };
  const engineCounts = {};
  let pending = 0;
  let reviewedInRows = 0;

  rows.forEach((r) => {
    if (sev[r.severity] !== undefined) sev[r.severity]++;
    engineCounts[r.engine_id] = (engineCounts[r.engine_id] || 0) + 1;
    if (!STATUS[r.id]) {
      pending++;
    } else {
      reviewedInRows++;
    }
  });

  // Total reviewed is the total historical records (both present in CSV and filtered out)

  const reviewed = Object.keys(GLOBAL_STATE).length;

  // Total flagged = pending (unreviewed in CSV) + everything historically reviewed

  const total = pending + reviewed;
  return { total, sev, engineCounts, pending, reviewed };
}

function renderCharts(stats) {
  if (typeof Chart === "undefined") return;
  const style = getComputedStyle(document.documentElement);
  const cHigh = style.getPropertyValue("--sev-high").trim();
  const cMed = style.getPropertyValue("--sev-medium").trim();
  const cLow = style.getPropertyValue("--sev-low").trim();
  const cResolved = style.getPropertyValue("--resolved").trim();
  const cPending = style.getPropertyValue("--text-dim").trim();
  const textHi = style.getPropertyValue("--text-hi").trim();
  const textMid = style.getPropertyValue("--text-mid").trim();
  const borderSoft = style.getPropertyValue("--border-soft").trim();
  Chart.defaults.color = textMid;
  Chart.defaults.font.family = style.getPropertyValue("--sans");

  // Sleek tooltip styling

  const tooltipOptions = {
    backgroundColor: "rgba(15, 18, 25, 0.95)",
    titleColor: textHi,
    bodyColor: "#A0B0C0",
    borderColor: "rgba(255, 255, 255, 0.1)",
    borderWidth: 1,
    padding: 14,
    cornerRadius: 8,
    boxPadding: 6,
    usePointStyle: true,
    titleFont: { size: 14, weight: "bold" },
  };
  if (charts.progress) charts.progress.destroy();
  const ctxProg = document.getElementById("chart-progress").getContext("2d");

  charts.progress = new Chart(ctxProg, {
    type: "doughnut",
    data: {
      labels: ["Pending", "Reviewed/FP"],
      datasets: [
        {
          data: [stats.pending, stats.reviewed],
          backgroundColor: [cPending, cResolved],
          borderWidth: 2,
          borderColor: "#0A0D12",
          hoverOffset: 6,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          position: "right",
          labels: { color: textHi, usePointStyle: true, padding: 20 },
        },
        tooltip: tooltipOptions,
      },
      cutout: "82%",
    },
  });
  if (charts.severity) charts.severity.destroy();
  const ctxSev = document.getElementById("chart-severity").getContext("2d");

  charts.severity = new Chart(ctxSev, {
    type: "doughnut",
    data: {
      labels: ["High", "Medium", "Low/Info"],
      datasets: [
        {
          data: [
            stats.sev.high,
            stats.sev.medium,
            stats.sev.low + stats.sev.info,
          ],
          backgroundColor: [cHigh, cMed, cLow],
          borderWidth: 2,
          borderColor: "#0A0D12",
          hoverOffset: 6,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          position: "right",
          labels: { color: textHi, usePointStyle: true, padding: 20 },
        },
        tooltip: tooltipOptions,
      },
      cutout: "82%",
    },
  });
  if (charts.engines) charts.engines.destroy();
  const ctxEng = document.getElementById("chart-engines").getContext("2d");

  // Create gradient for bars

  const barGradient = ctxEng.createLinearGradient(0, 0, 0, 400);
  barGradient.addColorStop(0, style.getPropertyValue("--accent").trim());
  barGradient.addColorStop(1, "rgba(59, 130, 246, 0.1)");

  const sortedEngines = Object.entries(stats.engineCounts).sort(
    (a, b) => b[1] - a[1],
  );

  charts.engines = new Chart(ctxEng, {
    type: "bar",
    data: {
      labels: sortedEngines.map((x) => x[0].split(" ")[0]),
      datasets: [
        {
          label: "Findings",
          data: sortedEngines.map((x) => x[1]),
          backgroundColor: barGradient,
          borderRadius: 6,
          borderWidth: 1,
          borderColor: style.getPropertyValue("--border-glow").trim(),
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false }, tooltip: tooltipOptions },
      scales: {
        y: {
          beginAtZero: true,
          grid: { color: borderSoft, drawBorder: false },
          ticks: { precision: 0, padding: 10 },
        },
        x: {
          grid: { display: false, drawBorder: false },
          ticks: { padding: 10 },
        },
      },
    },
  });
}
