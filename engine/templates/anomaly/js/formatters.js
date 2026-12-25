function renderPathWithButtons(
  path,
  relatedPaths = "",
  remediationCommand = "",
  engineId = "",
  evidenceActual = "",
) {
  if (!path) return "";
  if (/^[A-Za-z]:[^\\]/.test(path)) {
    path = path.charAt(0) + ":\\" + path.substring(2);
  }
  const escapedPath = encodeURIComponent(path);
  const basename = path.split(/[\/\\]/).pop();
  const folderPath = path.substring(
    0,
    Math.max(path.lastIndexOf("\\"), path.lastIndexOf("/")),
  );
  let allPaths = path;
  if (relatedPaths) {
    const paths = relatedPaths.split(";").filter((p) => p.trim() !== "");
    if (paths.length > 0) {
      allPaths = path + "|" + paths.join("|");
    }
  }
  const escapedAllPaths = encodeURIComponent(allPaths);
  let targetFolderBtn = "";
  if (remediationCommand) {
    const destMatch = remediationCommand.match(/-Destination\s+"([^"]+)"/);
    if (destMatch && destMatch[1]) {
      const targetPath = destMatch[1].replace(/\\+$/, "");
      const targetLeaf = targetPath.split(/[\\/]/).pop();
      targetFolderBtn = `\n        <a href="pixels://folder/?${encodeURIComponent(targetPath)}" class="btn fc-btn action-target-folder" title="Open suggested matching folder: ${escapeHtml(targetLeaf)}">Target Folder</a>`;
    }
  }

  let gmapsBtn = "";
  if (
    engineId === "E3 Geolocation" ||
    (evidenceActual && /(-?\d+\.\d+),\s*(-?\d+\.\d+)/.test(evidenceActual))
  ) {
    const geoMatch = evidenceActual
      ? evidenceActual.match(/(-?\d+\.\d+),\s*(-?\d+\.\d+)/)
      : null;
    if (geoMatch) {
      const lat = geoMatch[1];
      const lon = geoMatch[2];
      gmapsBtn = `\n        <a href="https://www.google.com/maps?q=${lat},${lon}" target="_blank" rel="noopener noreferrer" class="btn fc-btn action-gmaps" title="Open GPS location in Google Maps (${lat}, ${lon})">Google Maps ↗</a>`;
    }
  }

  return `
    <div class="file-path-card">
      <div class="file-path-folder-row" title="${escapeHtml(folderPath)}">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path></svg>
        <span>${escapeHtml(folderPath)}\\</span>
      </div>
      <div class="file-path-name-row">
        <span class="file-path-hero-name" title="${escapeHtml(basename)}">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline></svg>
          <span class="hero-name-text">${escapeHtml(basename)}</span>
        </span>
      </div>
      <div class="file-path-toolbar">
        <button class="btn fc-btn action-copy action-copy-filename" data-copy="${escapeHtml(basename)}" title="Copy Filename">
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-right:3px;"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>Filename
        </button>
        <button class="btn fc-btn action-copy action-copy-path" data-copy="${escapeHtml(path)}" title="Copy Full Path">
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-right:3px;"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path></svg>Path
        </button>
        <a href="pixels://folder/?${escapedAllPaths}" class="btn fc-btn action-folder" title="Reveal in File Explorer">Folder</a>
        <a href="pixels://open/?${escapedPath}" class="btn fc-btn action-open" title="Open Media in Default App">Open</a>
        <a href="pixels://props/?${escapedPath}" class="btn fc-btn action-props" title="View File Properties">Properties</a>
        ${gmapsBtn}
        ${targetFolderBtn}
      </div>
    </div>
  `;
}

function renderFolderOnlyWithButtons(path) {
  if (!path) return "";
  if (/^[A-Za-z]:[^\\]/.test(path))
    path = path.charAt(0) + ":\\" + path.substring(2);
  const escapedPath = encodeURIComponent(path);
  const folderName = path.split(/[/\\]/).pop() || path;
  let parentPath = "";
  if (path.includes("\\")) {
    parentPath = path.substring(0, path.lastIndexOf("\\"));
  } else if (path.includes("/")) {
    parentPath = path.substring(0, path.lastIndexOf("/"));
  }

  return `
    <div class="file-path-card file-path-card-folder">
      ${
        parentPath
          ? `
      <div class="file-path-folder-row" title="${escapeHtml(parentPath)}">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path></svg>
        <span>${escapeHtml(parentPath)}\\</span>
      </div>`
          : ""
      }
      <div class="file-path-name-row">
        <span class="file-path-hero-name folder-hero-name" title="${escapeHtml(folderName)}">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path></svg>
          <span class="hero-name-text">${escapeHtml(folderName)}</span>
        </span>
      </div>
      <div class="file-path-toolbar">
        <button class="btn fc-btn action-copy action-copy-filename" data-copy="${escapeHtml(folderName)}" title="Copy Folder Name">
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-right:3px;"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>Folder Name
        </button>
        <button class="btn fc-btn action-copy action-copy-path" data-copy="${escapeHtml(path)}" title="Copy Full Path">
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-right:3px;"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path></svg>Path
        </button>
        <a href="pixels://folder/?${escapedPath}" class="btn fc-btn action-folder" title="Reveal in File Explorer">
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-right:3px;"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path></svg>Open Folder
        </a>
      </div>
    </div>
  `;
}

function prettyDate(dStr) {
  if (!dStr) return "";
  const parts = dStr.trim().split(/[-:/]/);
  if (parts.length !== 3) return dStr;
  const months = [
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
  ];
  const mIdx = parseInt(parts[1], 10) - 1;
  if (mIdx < 0 || mIdx > 11) return dStr;
  return `${parseInt(parts[2], 10)} ${months[mIdx]} ${parts[0]}`;
}

function formatPrettyDate(dStr) {
  return prettyDate(dStr);
}

function formatPrettyTime(tStr) {
  if (!tStr) return "";
  const parts = tStr.trim().split(":");
  if (parts.length < 2) return tStr;
  let hours = parseInt(parts[0], 10);
  const minutes = parts[1];
  const ampm = hours >= 12 ? "PM" : "AM";
  hours = hours % 12;
  hours = hours ? hours : 12;
  return `${hours}:${minutes} ${ampm}`;
}

function formatDisplayDateTime(dtStr) {
  if (!dtStr) return "";
  const clean = dtStr.trim().replace(/^📷\s*/, "");
  const m = clean.match(
    /(\d{4}[-:/]\d{1,2}[-:/]\d{1,2})(?:[\sT]+(\d{1,2}:\d{2}(?::\d{2})?))?/,
  );
  if (!m) return clean;
  const dateFormatted = formatPrettyDate(m[1]);
  const timeFormatted = m[2] ? formatPrettyTime(m[2]) : "";
  if (dateFormatted && timeFormatted) {
    return `${dateFormatted} at ${timeFormatted}`;
  }
  return dateFormatted || timeFormatted || clean;
}

function prettyDateTime(dStr) {
  const parts = dStr.split(" ");
  const datePart = parts[0];
  const timePart = parts.length > 1 ? parts[1] : "";
  const dParts = datePart.split("-");
  if (dParts.length !== 3) return dStr;

  const months = [
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
  ];
  const formattedDate = `${parseInt(dParts[2], 10)} ${months[parseInt(dParts[1], 10) - 1]} ${dParts[0]}`;
  if (timePart) {
    const tParts = timePart.split(":");
    if (tParts.length >= 3) {
      let hours = parseInt(tParts[0], 10);
      const minutes = tParts[1];
      const seconds = tParts[2];
      const ampm = hours >= 12 ? "PM" : "AM";
      hours = hours % 12;
      hours = hours ? hours : 12;
      const formattedTime = formatPrettyTime(timePart);
      return `${formattedDate} <span style="opacity: 0.65; font-size: 0.9em; margin-left: 6px; font-weight: normal;">${formattedTime}</span>`;
    }

    return `${formattedDate} <span style="opacity: 0.65; font-size: 0.9em; margin-left: 6px; font-weight: normal;">${timePart}</span>`;
  }

  return formattedDate;
}

function formatEvidence(text) {
  if (!text) return "";
  const sanitized = String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
  return (
    sanitized

      // E5 Integrity
      .replace(
        /^Consistent date across filename, folder, and EXIF$/gi,
        '<span class="ev-dim">Metadata aligns across File & Folder</span>',
      )
      .replace(/^EXIF is ([\d-]+) vs (.*)$/gi, (_, d1, rest) => {
        let details = rest
          .replace(
            /file \(([\d-]+)\)/g,
            (__, fd) =>
              `<span class="ev-dim">file</span> <span class="ev-pill err">${prettyDate(fd)}</span>`,
          )
          .replace(
            /folder \(([\d-]+) to ([\d-]+)\)/g,
            (__, fd1, fd2) =>
              `<span class="ev-dim">folder</span> <span class="ev-pill err">${prettyDate(fd1)}</span> <span class="ev-dim">to</span> <span class="ev-pill err">${prettyDate(fd2)}</span>`,
          )
          .replace(
            /folder \(([\d-]+)\)/g,
            (__, fd) =>
              `<span class="ev-dim">folder</span> <span class="ev-pill err">${prettyDate(fd)}</span>`,
          )
          .replace(/ &amp; /g, ' <span class="ev-dim">&amp;</span> ');
        return `<span class="ev-dim">EXIF is</span> <span class="ev-pill">${prettyDate(d1)}</span> <span class="ev-dim">vs</span> ${details}`;
      })
      .replace(
        /^Organic timestamp distribution$/gi,
        '<span class="ev-dim">Organic timestamp distribution</span>',
      )
      .replace(
        /(\d+) files share exact timestamp ([\d-]+ [\d:]+)/gi,
        (_, c, dt) =>
          `<span class="ev-pill err">${c} duplicates</span> <span class="ev-dim">at</span> <span class="ev-pill">${prettyDateTime(dt)}</span>`,
      )

      // E1 Drift
      .replace(
        /Date between ([\d-]+) and ([\d-]+)/gi,
        (_, d1, d2) =>
          `<span class="ev-dim">Between</span> <span class="ev-pill">${prettyDate(d1)}</span> <span class="ev-dim">&rarr;</span> <span class="ev-pill">${prettyDate(d2)}</span>`,
      )
      .replace(
        /EXIF date is ([\d-]+) \(([\d]+) days outside window\)(?: \[Match: (.*?)\])?/gi,
        (_, d1, days, matchFolder) => {
          let out = `<span class="ev-pill err">${prettyDate(d1)}</span> <span class="ev-dim">${days} days out of bounds</span>`;
          if (matchFolder) {
            out += ` <span class="ev-pill match-pill" title="Matching destination folder found">💡 Match: ${matchFolder}</span>`;
          }
          return out;
        },
      )

      // E2 Burst
      .replace(
        /Unique timestamps per photo/gi,
        '<span class="ev-dim">Unique timestamps</span>',
      )
      .replace(
        /(\d+) files share ([\d-]+ [\d:]+)/gi,
        (_, c, dt) =>
          `<span class="ev-pill err">${c} duplicates</span> <span class="ev-dim">at</span> <span class="ev-pill">${prettyDateTime(dt)}</span>`,
      )
      .replace(
        /EXIF matching filename date \(([\d-]+)\)/gi,
        (_, d1) =>
          `<span class="ev-dim">EXIF matches filename</span> <span class="ev-pill">${prettyDate(d1)}</span>`,
      )
      .replace(
        /EXIF claims ([\d-]+) \(([-+0-9]+d) difference\)/gi,
        (_, d1, diff) =>
          `<span class="ev-dim">EXIF claims</span> <span class="ev-pill err">${prettyDate(d1)}</span> <span class="ev-dim">(${diff} offset)</span>`,
      )

      // E3 Geolocation
      .replace(
        /Coordinates within ([\d.]+km) of other media/gi,
        '<span class="ev-dim">Within</span> <span class="ev-pill">$1</span> <span class="ev-dim">of cluster</span>',
      )
      .replace(
        /GPS noise point \(([\d.-]+,\s*[\d.-]+)\)/gi,
        '<span class="ev-pill err">Isolated GPS</span> <span class="ev-pill">$1</span>',
      )

      // E6 Sequence Break
      .replace(
        /^Continuous timeframe for an event$/gi,
        '<span class="ev-dim">Continuous timeframe for an event</span>',
      )
      .replace(
        /^Camera media only$/gi,
        '<span class="ev-dim">Expected</span> <span class="ev-pill">Organic Camera Media</span>',
      )
      .replace(
        /^Screenshot detected$/gi,
        '<span class="ev-pill err">Screenshot Detected</span> <span class="ev-dim">in camera roll</span>',
      )
      .replace(
        /(\d+) files span (\d+)d with (\d+) gaps \[(.*?)\]/gi,
        (_, files, span, gaps, details) => {
          let formattedDetails = details.replace(
            /(\d+)d gap \(([\d-]+) to ([\d-]+)\)/g,
            (__, gDays, d1, d2) => {
              return `<div style="margin-top:6px;"><span class="ev-pill err" style="opacity:0.85;">${gDays}d gap</span> <span class="ev-dim">from</span> <span class="ev-pill">${prettyDate(d1)}</span> <span class="ev-dim">&rarr;</span> <span class="ev-pill">${prettyDate(d2)}</span></div>`;
            },
          );
          formattedDetails = formattedDetails.replace(/, /g, "");

          formattedDetails = formattedDetails.replace(
            /\.\.\./g,
            '<div style="margin-top:6px;" class="ev-dim">...and more gaps</div>',
          );
          return `<span class="ev-pill">${files} files</span> <span class="ev-dim">spanning</span> <span class="ev-pill err">${span} days</span> <span class="ev-dim">with</span> <span class="ev-pill err">${gaps} gaps</span><div style="margin-top:4px; padding-left:4px; border-left: 2px solid #333;">${formattedDetails}</div>`;
        },
      )

      // E3 Geolocation
      .replace(
        /Travel speed < ([\d.]+ km\/h)/gi,
        '<span class="ev-dim">Speed &lt;</span> <span class="ev-pill">$1</span>',
      )
      .replace(
        /([\d.]+km) in ([\d.]+h) \(([\d.]+ km\/h)\) from (.*)/gi,
        '<span class="ev-pill">$1</span> <span class="ev-dim">in $2</span> <span class="ev-pill err">$3</span> <span class="ev-dim">from $4</span>',
      )
      .replace(
        /^Consistent location across folder$/gi,
        '<span class="ev-dim">Consistent location across folder</span>',
      )
      .replace(
        /Minority cluster \(([\d.-]+,\s*[\d.-]+)\)/gi,
        '<span class="ev-pill err">Minority cluster</span> <span class="ev-pill">$1</span>',
      )

      // E4 Folder Structure
      .replace(/^Media only$/gi, '<span class="ev-dim">Media only</span>')
      .replace(
        /(.*?) mixed into (\d+) media files/gi,
        '<span class="ev-pill err">$1</span> <span class="ev-dim">mixed into</span> <span class="ev-pill">$2</span> <span class="ev-dim">media files</span>',
      )
      .replace(
        /^Disjoint chronological folders$/gi,
        '<span class="ev-dim">Disjoint chronological folders</span>',
      )
      .replace(
        /'(.*?)' and '(.*?)' overlap by (\d+d) \((.*?) to (.*?)\)/gi,
        (_, f1, f2, dur, d1, d2) =>
          `<span class="ev-pill">${f1}</span> <span class="ev-dim">&</span> <span class="ev-pill">${f2}</span> <span class="ev-dim">overlap by</span> <span class="ev-pill err">${dur}</span> <span class="ev-dim">${prettyDate(d1)} &rarr; ${prettyDate(d2)}</span>`,
      )
      .replace(
        /^Average folder density$/gi,
        '<span class="ev-dim">Average folder density</span>',
      )
      .replace(
        /Only (\d+) files \(log-z=([-\d.]+)\)/gi,
        '<span class="ev-pill err">Only $1 files</span> <span class="ev-dim">log-z:</span> <span class="ev-pill">$2</span>',
      )
      .replace(
        /^Proper grouping$/gi,
        '<span class="ev-dim">Proper grouping</span>',
      )
      .replace(
        /^Isolated file in deep structure$/gi,
        '<span class="ev-pill err">Isolated file</span> <span class="ev-dim">in deep structure</span>',
      )

      // E7 Scattered Dates
      .replace(
        /^Files from the same event should be contained in a single directory\.$/gi,
        '<span class="ev-dim">Single directory per event</span>',
      )
      .replace(
        /^(\d+) files across (\d+) folders$/gi,
        '<span class="ev-pill err">$1 files</span> <span class="ev-dim">across</span> <span class="ev-pill err">$2 folders</span>',
      )
  );
}

function highlightPowerShellCmd(cmd) {
  let h = String(cmd || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
  h = h.replace(
    /\b(exiftool|Move-Item|New-Item|Rename-Item|Remove-Item|Get-FileHash)\b/gi,
    '<span class="syn-cmd">$1</span>',
  );
  h = h.replace(/(\s-[\w]+)/g, '<span class="syn-arg">$1</span>');
  h = h.replace(/(&quot;.*?&quot;)/g, '<span class="syn-str">$1</span>');
  return h;
}

function parseRemediationCommand(rawCmd) {
  if (!rawCmd) return { mode: "none", commands: [] };
  const parts = String(rawCmd)
    .split("|||")
    .map((s) => s.trim())
    .filter(Boolean);
  if (parts.length === 0) return { mode: "none", commands: [] };

  const hasOptionLabels = parts.length > 1 && parts.some((p) => /^\[.*?\]/.test(p));
  if (hasOptionLabels) {
    return {
      mode: "options",
      commands: parts.map((p, idx) => {
        const m = p.match(/^\[(.*?)\]\s*(.*)/);
        return {
          label: m ? m[1] : `Option ${String.fromCharCode(65 + idx)}`,
          cmd: m ? m[2] : p,
        };
      }),
    };
  }

  const singleMatch = parts[0].match(/^\[(.*?)\]\s*(.*)/);
  if (parts.length === 1) {
    return {
      mode: "single",
      commands: [
        {
          label: singleMatch ? singleMatch[1] : "",
          cmd: singleMatch ? singleMatch[2] : parts[0],
        },
      ],
    };
  }

  // Sequential batch commands (e.g. E7 New-Item + Move-Item...)
  return {
    mode: "batch",
    commands: parts.map((p) => {
      const m = p.match(/^\[(.*?)\]\s*(.*)/);
      return { label: m ? m[1] : "", cmd: m ? m[2] : p };
    }),
  };
}

function getQuickFixCommand(rawCmd) {
  const parsed = parseRemediationCommand(rawCmd);
  if (parsed.mode === "none") return "";
  if (parsed.mode === "options") {
    // Copy recommended Option A only rather than combining mutually exclusive options
    return parsed.commands[0] ? parsed.commands[0].cmd : "";
  }
  return parsed.commands.map((c) => c.cmd).join(" ; ");
}

function renderRemediationConsoleHtml(r, cleanCardId, fallbackHtml = "") {
  const parsed = parseRemediationCommand(r.remediation_command);
  if (parsed.mode === "none") {
    return fallbackHtml;
  }

  if (parsed.mode === "options") {
    const switcherBar = `
      <div class="rem-switcher-bar">
        ${parsed.commands
          .map((item, i) => {
            const isRec = i === 0;
            return `
            <button class="rem-tab-btn ${i === 0 ? "active" : ""}" data-target-pane="pane-${cleanCardId}-${i}" data-card-id="${cleanCardId}">
              ${isRec ? '<span class="rem-tab-badge rec">Recommended</span>' : ""}
              <span class="rem-tab-title">${escapeHtml(item.label)}</span>
            </button>
          `;
          })
          .join("")}
      </div>
    `;
    const panesHtml = parsed.commands
      .map((item, i) => {
        const safeCmd = escapeHtml(item.cmd);
        return `
          <div class="remediation-pane" id="pane-${cleanCardId}-${i}" style="${i > 0 ? "display:none;" : ""}">
            <div class="terminal-window">
              <button class="copy-btn" data-cmd="${safeCmd}" title="Copy command to clipboard">Copy</button>
              <div class="terminal-body"><span class="syn-prompt">$</span> ${highlightPowerShellCmd(item.cmd)}</div>
            </div>
          </div>
        `;
      })
      .join("");

    return `
      <div class="remediation-group">
        ${switcherBar}
        <div class="remediation-panes" id="panes-${cleanCardId}">
          ${panesHtml}
        </div>
      </div>
    `;
  }

  if (parsed.mode === "batch") {
    const allCmds = parsed.commands.map((c) => c.cmd);
    const copyScript = escapeHtml(allCmds.join(" ; "));
    const displayLines = allCmds
      .map((c) => `<span class="syn-prompt">$</span> ${highlightPowerShellCmd(c)}`)
      .join("\n");
    return `
      <div class="remediation-group">
        <div class="remediation-pane">
          <div class="remediation-label batch-script-label">Batch Consolidation Script · ${allCmds.length} commands</div>
          <div class="terminal-window">
            <button class="copy-btn" data-cmd="${copyScript}" title="Copy all ${allCmds.length} commands as a PowerShell chain">Copy All</button>
            <div class="terminal-body terminal-batch-body">${displayLines}</div>
          </div>
        </div>
      </div>
    `;
  }

  const single = parsed.commands[0];
  const safeCmd = escapeHtml(single.cmd);
  const labelHtml = single.label
    ? `<div class="remediation-label">${escapeHtml(single.label)}</div>`
    : "";
  return `
    <div class="remediation-group">
      <div class="remediation-pane" id="pane-${cleanCardId}-0">
        ${labelHtml}
        <div class="terminal-window">
          <button class="copy-btn" data-cmd="${safeCmd}" title="Copy command to clipboard">Copy</button>
          <div class="terminal-body"><span class="syn-prompt">$</span> ${highlightPowerShellCmd(single.cmd)}</div>
        </div>
      </div>
    </div>
  `;
}
