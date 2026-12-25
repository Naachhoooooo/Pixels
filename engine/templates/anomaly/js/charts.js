function computeGlobalStats(rows) {
  const sev = { high: 0, medium: 0, low: 0, info: 0 };
  const engineCounts = {};
  let pending = 0;
  let reviewedInRows = 0;

  rows.forEach((r) => {
    if (sev[r.severity] !== undefined) sev[r.severity]++;
    if (!STATUS[r.id]) {
      pending++;
      engineCounts[r.engine_id] = (engineCounts[r.engine_id] || 0) + 1;
    } else {
      reviewedInRows++;
    }
  });

  // Total reviewed is the total historical records (both present in CSV and filtered out)
  const decisions = Object.values(GLOBAL_STATE || {});
  const reviewed = decisions.length;
  const reviewedActionCount = decisions.filter((d) => d.status === "reviewed").length;
  const fpActionCount = decisions.filter((d) => d.status === "false-positive").length;
  const autoFixed = Number((window.AUTO_FIXED_STATS && window.AUTO_FIXED_STATS.total_auto_fixed) || 0);
  const resolved = reviewed + autoFixed;

  // Total flagged = pending (unreviewed in CSV) + HTML-triaged + auto-fixed on disk
  const total = pending + resolved;
  return {
    total,
    sev,
    engineCounts,
    pending,
    reviewed,
    autoFixed,
    resolved,
    reviewedActionCount,
    fpActionCount,
  };
}

function createDonutCenterPlugin(valueText, labelText, color) {
  return {
    id: "donutCenterText",
    afterDraw(chart) {
      const meta = chart.getDatasetMeta(0);
      if (!meta || !meta.data || !meta.data[0]) return;
      const { x, y } = meta.data[0];
      const ctx = chart.ctx;
      ctx.save();
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillStyle = color;
      ctx.font = "700 22px " + (Chart.defaults.font.family || "sans-serif");
      ctx.fillText(valueText, x, y - 7);
      ctx.font = "600 10px " + (Chart.defaults.font.family || "sans-serif");
      ctx.globalAlpha = 0.65;
      ctx.fillText(labelText, x, y + 13);
      ctx.restore();
    },
  };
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
  const panelBg = style.getPropertyValue("--bg").trim() || "#0A0D12";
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

  // --- Card 1: Triage Progress ---
  const resolvedTotal = stats.resolved !== undefined ? stats.resolved : stats.reviewed;
  const autoFixedCount = stats.autoFixed || 0;
  const triagedPct =
    stats.total > 0 ? ((resolvedTotal / stats.total) * 100).toFixed(1) : "100.0";
  const pendingPct =
    stats.total > 0 ? ((stats.pending / stats.total) * 100).toFixed(1) : "0.0";

  const progSub = document.getElementById("prog-subtitle");
  if (progSub) {
    progSub.textContent = `${resolvedTotal.toLocaleString()} of ${stats.total.toLocaleString()} anomalies resolved`;
  }
  const progBadge = document.getElementById("prog-pct-badge");
  if (progBadge) {
    progBadge.textContent = `${triagedPct}% Done`;
    progBadge.classList.toggle("is-zero", resolvedTotal === 0);
  }
  const progPills = document.getElementById("prog-summary-pills");
  if (progPills) {
    progPills.innerHTML = `
      <span class="media-pill fixed">${autoFixedCount.toLocaleString()} Auto-Fixed</span>
      <span class="media-pill aud">${stats.reviewedActionCount.toLocaleString()} Reviewed</span>
      <span class="media-pill img">${stats.fpActionCount.toLocaleString()} FP</span>
      <span class="media-pill amber">${stats.pending.toLocaleString()} Pending (${pendingPct}%)</span>
    `;
  }

  if (charts.progress) charts.progress.destroy();
  const ctxProg = document.getElementById("chart-progress").getContext("2d");
  const cAutoFixed = style.getPropertyValue("--e3-color").trim() || "#00d2d3";

  charts.progress = new Chart(ctxProg, {
    type: "doughnut",
    data: {
      labels: ["Pending", "Auto-Fixed", "Reviewed/FP"],
      datasets: [
        {
          data: [stats.pending, autoFixedCount, stats.reviewed],
          backgroundColor: [cPending, cAutoFixed, cResolved],
          borderWidth: 2,
          borderColor: panelBg,
          hoverOffset: 6,
        },
      ],
    },
    plugins: [createDonutCenterPlugin(`${triagedPct}%`, "RESOLVED", textHi)],
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          position: "bottom",
          labels: { color: textHi, usePointStyle: true, padding: 14 },
        },
        tooltip: {
          ...tooltipOptions,
          callbacks: {
            label: (ctx) => {
              const v = ctx.parsed || 0;
              const p = stats.total > 0 ? ((v / stats.total) * 100).toFixed(1) : "0.0";
              return ` ${ctx.label}: ${v.toLocaleString()} (${p}%)`;
            },
          },
        },
      },
      cutout: "78%",
    },
  });

  // --- Card 2: Severity Distribution ---
  const lowInfoCount = stats.sev.low + stats.sev.info;
  const sevTotal = stats.sev.high + stats.sev.medium + lowInfoCount;
  const pctOfSev = (n) => (sevTotal > 0 ? ((n / sevTotal) * 100).toFixed(1) : "0.0");

  const sevSub = document.getElementById("sev-subtitle");
  if (sevSub) {
    sevSub.textContent = `${sevTotal.toLocaleString()} anomalies in current scan`;
  }
  const sevBadge = document.getElementById("sev-high-badge");
  if (sevBadge) {
    sevBadge.textContent = `${stats.sev.high.toLocaleString()} High Risk`;
    sevBadge.classList.toggle("is-zero", stats.sev.high === 0);
  }
  const sevPills = document.getElementById("sev-summary-pills");
  if (sevPills) {
    sevPills.innerHTML = `
      <span class="media-pill warn">${stats.sev.high.toLocaleString()} High (${pctOfSev(stats.sev.high)}%)</span>
      <span class="media-pill amber">${stats.sev.medium.toLocaleString()} Med (${pctOfSev(stats.sev.medium)}%)</span>
      <span class="media-pill img">${lowInfoCount.toLocaleString()} Low (${pctOfSev(lowInfoCount)}%)</span>
    `;
  }

  if (charts.severity) charts.severity.destroy();
  const ctxSev = document.getElementById("chart-severity").getContext("2d");

  charts.severity = new Chart(ctxSev, {
    type: "doughnut",
    data: {
      labels: ["High", "Medium", "Low/Info"],
      datasets: [
        {
          data: [stats.sev.high, stats.sev.medium, lowInfoCount],
          backgroundColor: [cHigh, cMed, cLow],
          borderWidth: 2,
          borderColor: panelBg,
          hoverOffset: 6,
        },
      ],
    },
    plugins: [createDonutCenterPlugin(sevTotal.toLocaleString(), "IN SCAN", textHi)],
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          position: "bottom",
          labels: { color: textHi, usePointStyle: true, padding: 14 },
        },
        tooltip: {
          ...tooltipOptions,
          callbacks: {
            label: (ctx) => {
              const v = ctx.parsed || 0;
              return ` ${ctx.label}: ${v.toLocaleString()} (${pctOfSev(v)}%)`;
            },
          },
        },
      },
      cutout: "78%",
    },
  });

  // --- Card 3: Findings By Engine ---
  if (charts.engines) charts.engines.destroy();
  const ctxEng = document.getElementById("chart-engines").getContext("2d");

  const barGradient = ctxEng.createLinearGradient(0, 0, 0, 400);
  barGradient.addColorStop(0, style.getPropertyValue("--accent").trim());
  barGradient.addColorStop(1, "rgba(59, 130, 246, 0.58)");

  const sortedEngines = Object.entries(stats.engineCounts).sort(
    (a, b) => b[1] - a[1],
  );
  const allEnginesCount = Object.keys(window.ENGINE_META_PY || {}).length || 7;
  const activeCount = sortedEngines.length;
  const clearedCount = Math.max(0, allEnginesCount - activeCount);

  const engSub = document.getElementById("eng-subtitle");
  if (engSub) {
    engSub.textContent = `${activeCount} active · ${clearedCount} cleared across ${allEnginesCount} engines`;
  }
  const engBadge = document.getElementById("eng-active-badge");
  if (engBadge) {
    engBadge.textContent = `${stats.pending.toLocaleString()} Pending`;
  }
  const engPills = document.getElementById("eng-summary-pills");
  if (engPills) {
    let html = sortedEngines
      .map(([name, cnt]) => {
        const code = name.split(" ")[0];
        const pct = stats.pending > 0 ? ((cnt / stats.pending) * 100).toFixed(0) : "0";
        return `<span class="media-pill img">${code}: ${cnt.toLocaleString()} (${pct}%)</span>`;
      })
      .join("");
    if (clearedCount > 0) {
      html += `<span class="media-pill aud">${clearedCount} Cleared ✓</span>`;
    }
    engPills.innerHTML = html;
  }

  charts.engines = new Chart(ctxEng, {
    type: "bar",
    data: {
      labels: sortedEngines.map((x) => x[0].split(" ")[0]),
      datasets: [
        {
          label: "Pending",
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
      plugins: {
        legend: { display: false },
        tooltip: {
          ...tooltipOptions,
          callbacks: {
            label: (ctx) => {
              const v = ctx.parsed.y || 0;
              const p = stats.pending > 0 ? ((v / stats.pending) * 100).toFixed(1) : "0.0";
              return ` Pending: ${v.toLocaleString()} (${p}%)`;
            },
          },
        },
      },
      scales: {
        y: {
          beginAtZero: true,
          grid: { color: borderSoft, drawBorder: false },
          ticks: { precision: 0, padding: 8 },
        },
        x: {
          grid: { display: false, drawBorder: false },
          ticks: { padding: 8 },
        },
      },
    },
  });

  renderMetadataCoverageChart(style, tooltipOptions);
  renderVerificationCoverageChart(style, tooltipOptions);
  renderCardHistoryBackgrounds(stats, typeof historyPeriod !== "undefined" ? historyPeriod : "all");
}

function formatHistoryDateLabel(ts) {
  if (!ts) return "";
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return String(ts).slice(0, 10);
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return `${d.getDate()} ${months[d.getMonth()]}`;
}

function filterHistoryByPeriod(snapshots, periodKey) {
  const list = Array.isArray(snapshots) ? snapshots : [];
  if (list.length === 0 || periodKey === "all") return list;
  const daysMap = { "7d": 7, "30d": 30, "90d": 90 };
  const days = daysMap[periodKey];
  if (!days) return list;
  const cutoff = Date.now() - days * 86400 * 1000;
  const filtered = list.filter((s) => {
    const t = Date.parse(s.timestamp || "");
    return !Number.isNaN(t) && t >= cutoff;
  });
  return filtered.length > 0 ? filtered : list.slice(-1);
}

function buildTriageHistorySeries(snapshots, stats, periodKey) {
  const resolvedNow = stats.resolved !== undefined ? stats.resolved : stats.reviewed;
  const livePct = stats.total > 0 ? Number(((resolvedNow / stats.total) * 100).toFixed(1)) : 100.0;
  const baseList = filterHistoryByPeriod(snapshots, periodKey);

  // When fewer than 2 pipeline snapshots exist, backfill from decided_at + auto-fixed resolved_at dates
  if (baseList.length < 2) {
    const autoDates = (window.AUTO_FIXED_STATS && Array.isArray(window.AUTO_FIXED_STATS.resolved_dates))
      ? window.AUTO_FIXED_STATS.resolved_dates
      : [];
    const stateDates = (typeof GLOBAL_STATE === "object" && GLOBAL_STATE)
      ? Object.values(GLOBAL_STATE).filter((d) => d && d.decided_at).map((d) => d.decided_at)
      : [];
    const dated = [...stateDates, ...autoDates]
      .map((ts) => Date.parse(ts))
      .filter((t) => !Number.isNaN(t))
      .sort((a, b) => a - b);

    if (dated.length >= 2) {
      const daysMap = { "7d": 7, "30d": 30, "90d": 90 };
      const days = daysMap[periodKey];
      const cutoff = days ? Date.now() - days * 86400 * 1000 : null;
      const byDay = new Map();
      let cumCount = 0;

      dated.forEach((t) => {
        cumCount++;
        if (cutoff !== null && t < cutoff) return;
        const isoDay = new Date(t).toISOString().slice(0, 10);
        byDay.set(isoDay, { timestamp: new Date(t).toISOString(), count: cumCount });
      });

      const points = Array.from(byDay.values()).map((pt) => ({
        timestamp: pt.timestamp,
        value: stats.total > 0 ? Number(((pt.count / stats.total) * 100).toFixed(1)) : 100.0,
      }));
      const todayIso = new Date().toISOString();
      if (points.length === 0) {
        return [{ timestamp: todayIso, value: livePct }];
      }
      if (points[points.length - 1].value !== livePct) {
        points.push({ timestamp: todayIso, value: livePct });
      }
      return points;
    }
  }

  const pts = baseList.map((s) => ({
    timestamp: s.timestamp,
    value: typeof s.triage_pct === "number" ? s.triage_pct : livePct,
  }));
  if (pts.length === 0) {
    return [{ timestamp: new Date().toISOString(), value: livePct }];
  }
  pts[pts.length - 1] = { timestamp: pts[pts.length - 1].timestamp, value: livePct };
  return pts;
}

function buildSmoothAreaSvg(values, color, gradId, forceZeroLine = false) {
  const w = 400;
  const h = 140;
  const padTop = 22;
  const padBottom = 14;
  const innerH = h - padTop - padBottom;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min;

  if (values.length <= 1) {
    const y = forceZeroLine && values[0] === 0 ? h - padBottom - 4 : padTop + innerH * 0.55;
    return `
      <svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">
        <defs>
          <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="${color}" stop-opacity="0.14" />
            <stop offset="100%" stop-color="${color}" stop-opacity="0" />
          </linearGradient>
        </defs>
        <path d="M 0,${y} L ${w},${y} L ${w},${h} L 0,${h} Z" fill="url(#${gradId})" />
      </svg>
    `;
  }

  const pts = values.map((v, i) => {
    const x = (i / (values.length - 1)) * w;
    let y;
    if (span === 0) {
      y = forceZeroLine ? h - padBottom - 4 : padTop + innerH * 0.5;
    } else {
      const norm = (v - min) / span;
      y = padTop + innerH * (1 - (0.12 + norm * 0.78));
    }
    return [Number(x.toFixed(1)), Number(y.toFixed(1))];
  });

  let lineD = `M ${pts[0][0]},${pts[0][1]}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const [x0, y0] = pts[i];
    const [x1, y1] = pts[i + 1];
    const cx = ((x0 + x1) / 2).toFixed(1);
    lineD += ` C ${cx},${y0} ${cx},${y1} ${x1},${y1}`;
  }
  const areaD = `${lineD} L ${w},${h} L 0,${h} Z`;

  return `
    <svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">
      <defs>
        <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="${color}" stop-opacity="0.18" />
          <stop offset="75%" stop-color="${color}" stop-opacity="0.04" />
          <stop offset="100%" stop-color="${color}" stop-opacity="0" />
        </linearGradient>
      </defs>
      <path d="${areaD}" fill="url(#${gradId})" />
    </svg>
  `;
}

function renderCardHistoryBackgrounds(stats, periodKey = "all") {
  const snapshots = Array.isArray(window.METRICS_HISTORY) ? window.METRICS_HISTORY : [];
  const filtered = filterHistoryByPeriod(snapshots, periodKey);
  const style = getComputedStyle(document.documentElement);
  const cGreen = style.getPropertyValue("--resolved").trim();
  const cHigh = style.getPropertyValue("--sev-high").trim();
  const cAccent = style.getPropertyValue("--accent").trim();
  const cAmber = style.getPropertyValue("--sev-medium").trim();
  const cPurple = style.getPropertyValue("--e6-color").trim();

  const lib = window.LIBRARY_STATS || {};
  const psNow = (lib.pending_sorting && lib.pending_sorting.total) || 0;
  const metaDateNow = (lib.metadata && lib.metadata.no_date) || 0;
  const metaGpsNow = (lib.metadata && lib.metadata.no_gps) || 0;
  const verNow = Number((lib.verification && lib.verification.files && lib.verification.files.pct) || 0);
  const scanTotalNow = (stats.sev.high || 0) + (stats.sev.medium || 0) + (stats.sev.low || 0) + (stats.sev.info || 0);

  const extractSeries = (field, liveVal) => {
    const pts = filtered
      .filter((s) => typeof s[field] === "number")
      .map((s) => ({ timestamp: s.timestamp, value: s[field] }));
    if (pts.length === 0) {
      return [{ timestamp: new Date().toISOString(), value: liveVal }];
    }
    pts[pts.length - 1] = { timestamp: pts[pts.length - 1].timestamp, value: liveVal };
    return pts;
  };

  const formatSigned = (diff, suffix = "") => {
    if (diff === 0) return `— 0${suffix}`;
    const isUp = diff > 0;
    const arrow = isUp ? "▲ +" : "▼ ";
    const formatted = Number.isInteger(diff) ? diff.toLocaleString() : diff.toFixed(1);
    return `${arrow}${formatted}${suffix}`;
  };

  const formatTooltipDiff = (diff, suffix = "") => {
    if (diff === 0) return `0${suffix}`;
    const sign = diff > 0 ? "+" : "";
    const formatted = Number.isInteger(diff) ? diff.toLocaleString() : diff.toFixed(1);
    return `${sign}${formatted}${suffix}`;
  };

  const triagePts = buildTriageHistorySeries(snapshots, stats, periodKey);
  const highPts = extractSeries("high", stats.sev.high || 0);
  const sevTotalPts = extractSeries("pending", scanTotalNow);
  const engPts = extractSeries("pending", stats.pending || 0);
  const sortPts = extractSeries("organize_total", psNow);
  const datePts = extractSeries("missing_date", metaDateNow);
  const gpsPts = extractSeries("missing_gps", metaGpsNow);
  const verPts = extractSeries("verified_files_pct", verNow);

  const specs = [
    {
      bgId: "bg-graph-progress", capId: "bg-cap-progress", deltaId: "delta-progress",
      pts: triagePts, color: cGreen, goodWhenDown: false, suffix: "%",
      metricName: "Triaged ratio",
    },
    {
      bgId: "bg-graph-severity", capId: "bg-cap-severity", deltaId: "delta-severity",
      pts: highPts, secondaryPts: sevTotalPts, color: cHigh, goodWhenDown: true,
      suffix: " high", secondarySuffix: " total",
      metricName: "Severity items",
    },
    {
      bgId: "bg-graph-engines", capId: "bg-cap-engines", deltaId: "delta-engines",
      pts: engPts, color: cAccent, goodWhenDown: true, suffix: " pending",
      metricName: "Pending anomalies",
    },
    {
      bgId: "bg-graph-sorting", capId: "bg-cap-sorting", deltaId: "delta-sorting",
      pts: sortPts, color: cAmber, goodWhenDown: true, suffix: " files",
      metricName: "Organize queue",
    },
    {
      bgId: "bg-graph-metadata", capId: "bg-cap-metadata", deltaId: "delta-metadata",
      pts: datePts, color: cPurple, goodWhenDown: true, suffix: " date",
      metricName: "Missing EXIF date",
    },
    {
      bgId: "bg-graph-verification", capId: "bg-cap-verification", deltaId: "delta-verification",
      pts: verPts, color: cGreen, goodWhenDown: false, suffix: "%",
      forceZeroLine: true,
      metricName: "Verified files",
    },
  ];

  specs.forEach((s, idx) => {
    const bgEl = document.getElementById(s.bgId);
    const capEl = document.getElementById(s.capId);
    const deltaEl = document.getElementById(s.deltaId);
    const values = s.pts.map((p) => p.value);

    if (bgEl) {
      bgEl.innerHTML = buildSmoothAreaSvg(values, s.color, `bg-grad-${periodKey}-${idx}`, !!s.forceZeroLine);
    }
    const startLbl = formatHistoryDateLabel(s.pts[0] && s.pts[0].timestamp);
    const endLbl = formatHistoryDateLabel(s.pts[s.pts.length - 1] && s.pts[s.pts.length - 1].timestamp);
    if (capEl) {
      if (s.pts.length <= 1) {
        capEl.textContent = startLbl || "Baseline";
      } else {
        capEl.textContent = startLbl === endLbl
          ? `${endLbl} · ${s.pts.length} pts`
          : `${startLbl} → ${endLbl}`;
      }
    }
    if (deltaEl) {
      if (values.length <= 1) {
        deltaEl.className = "delta-chip neutral";
        deltaEl.textContent = "Baseline";
        deltaEl.title = `${s.metricName}: Initial baseline recorded (${startLbl || "today"}). Run pipeline again (>15m later) to show changes.`;
        return;
      }

      let activeVals = values;
      let activeSuffix = s.suffix;
      const primaryDiff = Number((values[values.length - 1] - values[0]).toFixed(1));

      // On Card 2 (Severity), if High Risk is unchanged, surface total-scan change instead
      if (primaryDiff === 0 && s.secondaryPts && s.secondaryPts.length > 1) {
        const secVals = s.secondaryPts.map((p) => p.value);
        const secDiff = Number((secVals[secVals.length - 1] - secVals[0]).toFixed(1));
        if (secDiff !== 0) {
          activeVals = secVals;
          activeSuffix = s.secondarySuffix || "";
        }
      }

      const diff = Number((activeVals[activeVals.length - 1] - activeVals[0]).toFixed(1));
      if (diff === 0) {
        deltaEl.className = "delta-chip neutral";
        deltaEl.textContent = `— 0${activeSuffix}`;
      } else {
        const isUp = diff > 0;
        const isGood = s.goodWhenDown ? !isUp : isUp;
        deltaEl.className = `delta-chip ${isGood ? "good" : "warn"}`;
        deltaEl.textContent = formatSigned(diff, activeSuffix);
      }
      const lastDiff = Number((activeVals[activeVals.length - 1] - activeVals[activeVals.length - 2]).toFixed(1));
      deltaEl.title = `${s.metricName} (${startLbl} → ${endLbl}): ${formatTooltipDiff(diff, activeSuffix)} | Last run: ${formatTooltipDiff(lastDiff, activeSuffix)}`;
    }
  });
}

function renderVerificationCoverageChart(style, tooltipOptions) {
  const verCanvas = document.getElementById("chart-verification");
  if (!verCanvas) return;

  const v = (window.LIBRARY_STATS && window.LIBRARY_STATS.verification) || {
    folders: { total: 0, verified: 0, needs_reverification: 0, unverified: 0, pct: 0 },
    files: { total: 0, verified: 0, needs_reverification: 0, unverified: 0, pct: 0 },
  };
  const f = v.folders || { total: 0, verified: 0, needs_reverification: 0, unverified: 0 };
  const fl = v.files || { total: 0, verified: 0, needs_reverification: 0, unverified: 0 };

  const pctOf = (part, total) => (total > 0 ? Number(((part / total) * 100).toFixed(2)) : 0);

  const cResolved = style.getPropertyValue("--resolved").trim();
  const cMed = style.getPropertyValue("--sev-medium").trim();
  const textHi = style.getPropertyValue("--text-hi").trim();
  const borderSoft = style.getPropertyValue("--border-soft").trim();

  if (charts.verification) charts.verification.destroy();
  const ctxVer = verCanvas.getContext("2d");

  const rawCounts = [
    [f.verified, fl.verified],
    [f.needs_reverification, fl.needs_reverification],
    [f.unverified, fl.unverified],
  ];
  const totals = [f.total, fl.total];

  charts.verification = new Chart(ctxVer, {
    type: "bar",
    data: {
      labels: ["Folders", "Files"],
      datasets: [
        {
          label: "Verified",
          data: [pctOf(f.verified, f.total), pctOf(fl.verified, fl.total)],
          backgroundColor: cResolved,
          borderRadius: 6,
          barThickness: 28,
        },
        {
          label: "Needs Re-verify",
          data: [
            pctOf(f.needs_reverification, f.total),
            pctOf(fl.needs_reverification, fl.total),
          ],
          backgroundColor: cMed,
          borderRadius: 6,
          barThickness: 28,
        },
        {
          label: "Unverified",
          data: [pctOf(f.unverified, f.total), pctOf(fl.unverified, fl.total)],
          backgroundColor: "rgba(148, 163, 184, 0.22)",
          borderColor: "rgba(148, 163, 184, 0.45)",
          borderWidth: 1,
          borderRadius: 6,
          barThickness: 28,
        },
      ],
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          position: "top",
          align: "end",
          labels: { color: textHi, usePointStyle: true, padding: 12 },
        },
        tooltip: {
          ...tooltipOptions,
          callbacks: {
            label: (ctx) => {
              const count = rawCounts[ctx.datasetIndex][ctx.dataIndex] || 0;
              const tot = totals[ctx.dataIndex] || 0;
              const pct = tot > 0 ? ((count / tot) * 100).toFixed(1) : "0.0";
              return ` ${ctx.dataset.label}: ${count.toLocaleString()} / ${tot.toLocaleString()} (${pct}%)`;
            },
          },
        },
      },
      scales: {
        x: {
          stacked: true,
          beginAtZero: true,
          max: 100,
          grid: { color: borderSoft, drawBorder: false },
          ticks: {
            callback: (val) => `${val}%`,
          },
        },
        y: {
          stacked: true,
          grid: { display: false, drawBorder: false },
          ticks: { color: textHi, font: { weight: "600" }, padding: 8 },
        },
      },
    },
  });
}

function renderMetadataCoverageChart(style, tooltipOptions) {
  const metaCanvas = document.getElementById("chart-metadata");
  if (!metaCanvas) return;

  const meta = (window.LIBRARY_STATS && window.LIBRARY_STATS.metadata) || {
    total: 0,
    has_date: 0,
    no_date: 0,
    has_gps: 0,
    no_gps: 0,
    no_date_by_cat: {},
    no_gps_by_cat: {},
  };

  const pillsEl = document.getElementById("meta-summary-pills");
  const subtitleEl = document.getElementById("meta-chart-subtitle");
  const totalBadgeEl = document.getElementById("meta-total-badge");
  const total = meta.total || 0;
  const pctDate = total > 0 ? ((meta.no_date / total) * 100).toFixed(1) : "0.0";
  const pctGps = total > 0 ? ((meta.no_gps / total) * 100).toFixed(1) : "0.0";

  if (subtitleEl) {
    subtitleEl.textContent = `${total.toLocaleString()} total library files scanned`;
  }
  if (totalBadgeEl) {
    const noDate = meta.no_date || 0;
    totalBadgeEl.textContent = `${noDate.toLocaleString()} No Date`;
    totalBadgeEl.classList.toggle("is-zero", noDate === 0);
  }
  if (pillsEl) {
    pillsEl.innerHTML = `
      <span class="media-pill warn">${(meta.no_date || 0).toLocaleString()} No EXIF Date (${pctDate}%)</span>
      <span class="media-pill amber">${(meta.no_gps || 0).toLocaleString()} No Location (${pctGps}%)</span>
    `;
  }

  const cHigh = style.getPropertyValue("--sev-high").trim();
  const cMed = style.getPropertyValue("--sev-medium").trim();
  const cResolved = style.getPropertyValue("--resolved").trim();
  const textHi = style.getPropertyValue("--text-hi").trim();
  const borderSoft = style.getPropertyValue("--border-soft").trim();

  if (charts.metadata) charts.metadata.destroy();
  const ctxMeta = metaCanvas.getContext("2d");

  const formatCatDetail = (catObj) => {
    if (!catObj) return "";
    const parts = [];
    if (catObj.image) parts.push(`${catObj.image.toLocaleString()} img`);
    if (catObj.video) parts.push(`${catObj.video.toLocaleString()} vid`);
    if (catObj.audio) parts.push(`${catObj.audio.toLocaleString()} aud`);
    if (catObj.other) parts.push(`${catObj.other.toLocaleString()} other`);
    return parts.join(" · ");
  };

  charts.metadata = new Chart(ctxMeta, {
    type: "bar",
    data: {
      labels: ["EXIF Date", "Location (GPS)"],
      datasets: [
        {
          label: "Missing",
          data: [meta.no_date || 0, meta.no_gps || 0],
          backgroundColor: [cHigh, cMed],
          borderRadius: 6,
          barThickness: 32,
        },
        {
          label: "Present",
          data: [meta.has_date || 0, meta.has_gps || 0],
          backgroundColor: ["rgba(46, 213, 115, 0.22)", "rgba(46, 213, 115, 0.22)"],
          borderColor: [cResolved, cResolved],
          borderWidth: 1,
          borderRadius: 6,
          barThickness: 32,
        },
      ],
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          position: "top",
          align: "end",
          labels: { color: textHi, usePointStyle: true, padding: 14 },
        },
        tooltip: {
          ...tooltipOptions,
          callbacks: {
            label: (ctx) => {
              const val = ctx.parsed.x || 0;
              const pct = total > 0 ? ((val / total) * 100).toFixed(1) : "0.0";
              let line = ` ${ctx.dataset.label}: ${val.toLocaleString()} (${pct}%)`;
              if (ctx.datasetIndex === 0) {
                const detail = formatCatDetail(
                  ctx.dataIndex === 0 ? meta.no_date_by_cat : meta.no_gps_by_cat,
                );
                if (detail) line += ` [${detail}]`;
              }
              return line;
            },
          },
        },
      },
      scales: {
        x: {
          stacked: true,
          beginAtZero: true,
          max: total > 0 ? total : undefined,
          grid: { color: borderSoft, drawBorder: false },
          ticks: {
            precision: 0,
            callback: (v) => Number(v).toLocaleString(),
          },
        },
        y: {
          stacked: true,
          grid: { display: false, drawBorder: false },
          ticks: { color: textHi, font: { weight: "600" }, padding: 10 },
        },
      },
    },
  });
}
