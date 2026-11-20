/* ════════════════════════════════════════════════════════════════
   PIXELS EXIF EDITOR — Frontend Logic (Material Design)
   All file/folder paths are pasted into text fields.
   Communication with Python via window.pywebview.api.
   ════════════════════════════════════════════════════════════════ */

// ── Utilities ───────────────────────────────────────────────────

function showScrim(text = 'Processing…') {
    document.getElementById('scrim-text').textContent = text;
    document.getElementById('scrim').style.display = 'flex';
    document.body.style.cursor = 'wait';
}

function hideScrim() {
    document.getElementById('scrim').style.display = 'none';
    document.body.style.cursor = '';
}

function snack(message, type = 'info') {
    const container = document.getElementById('snackbar-container');
    const el = document.createElement('div');
    el.className = `snackbar ${type}`;

    const iconMap = { success: 'check_circle', error: 'error', info: 'info' };
    el.innerHTML = `<span class="material-symbols-rounded">${iconMap[type] || 'info'}</span>${escapeHtml(message)}`;

    container.appendChild(el);
    setTimeout(() => el.remove(), 4000);
}

function escapeHtml(str) {
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

function getInput(id) {
    let val = document.getElementById(id).value.trim();
    return val.replace(/^["']|["']$/g, '');
}

async function copyToClipboard(text) {
    try {
        await navigator.clipboard.writeText(text);
        snack('Copied to clipboard', 'success');
    } catch (err) {
        snack('Failed to copy', 'error');
    }
}


// ── Tab Navigation ──────────────────────────────────────────────

const tabs = document.querySelectorAll('.tab');
const panels = document.querySelectorAll('.panel');

tabs.forEach(tab => {
    tab.addEventListener('click', () => {
        const target = tab.dataset.tab;
        tabs.forEach(t => t.classList.remove('active'));
        tab.classList.add('active');
        panels.forEach(p => p.classList.remove('active'));
        document.getElementById(`panel-${target}`).classList.add('active');
    });
});


// ── Theme Toggle ────────────────────────────────────────────────

function getStoredTheme() {
    try { return localStorage.getItem('pixels-theme'); } catch { return null; }
}

function setTheme(theme) {
    document.documentElement.setAttribute('data-theme', theme);
    const icon = document.getElementById('theme-icon');
    icon.textContent = theme === 'dark' ? 'dark_mode' : 'light_mode';
    try { localStorage.setItem('pixels-theme', theme); } catch {}
}

// Initialize theme: stored > system preference > dark
(function initTheme() {
    const stored = getStoredTheme();
    if (stored) { setTheme(stored); return; }
    const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
    setTheme(prefersDark ? 'dark' : 'light');
})();

document.getElementById('btn-theme-toggle').addEventListener('click', () => {
    const current = document.documentElement.getAttribute('data-theme') || 'dark';
    setTheme(current === 'dark' ? 'light' : 'dark');
});

// ── Clear All Tabs ──────────────────────────────────────────────

document.getElementById('btn-clear-all').addEventListener('click', () => {
    // Clear Verify tab
    document.getElementById('input-verify-folder').value = '';
    document.getElementById('verify-table-body').innerHTML = '';
    document.getElementById('verify-results').style.display = 'none';
    document.getElementById('verify-empty').style.display = 'flex';
    document.getElementById('verify-timeline').style.display = 'none';
    document.getElementById('date-filters').innerHTML = '';
    document.getElementById('date-filters-area').style.display = 'none';
    verifyData = [];

    // Clear Write tab
    document.getElementById('btn-writer-clear').click();

    // Clear Sync tab
    document.getElementById('input-sync-ref').value = '';
    document.getElementById('input-sync-target').value = '';
    document.getElementById('sync-results-card').style.display = 'none';
    document.getElementById('sync-progress-card').style.display = 'none';
    document.getElementById('sync-preview-card').classList.remove('visible');
    
    snack('Cleared all tabs', 'info');
});


// ── ExifTool Health Check ───────────────────────────────────────

// pywebview.api is not available until the window.pywebviewready event fires
window.addEventListener('pywebviewready', async () => {
    try {
        const result = await window.pywebview.api.check_exiftool();
        const pill = document.getElementById('exiftool-status');
        const text = document.getElementById('exiftool-status-text');

        if (result.ok) {
            pill.className = 'status-pill ok';
            pill.querySelector('.material-symbols-rounded').textContent = 'check_circle';
            text.textContent = `exiftool v${result.version}`;
        } else {
            pill.className = 'status-pill error';
            pill.querySelector('.material-symbols-rounded').textContent = 'error';
            text.textContent = 'exiftool not found';
            snack(result.error, 'error');
        }
    } catch {
        const pill = document.getElementById('exiftool-status');
        pill.className = 'status-pill error';
        pill.querySelector('.material-symbols-rounded').textContent = 'error';
        document.getElementById('exiftool-status-text').textContent = 'check failed';
    }

    const btnTest = document.getElementById('btn-test-random');
    if (btnTest) {
        btnTest.addEventListener('click', async () => {
            showScrim('Finding random folder...');
            try {
                const folder = await window.pywebview.api.test_random_folder();
                hideScrim();
                if (folder) {
                    // Assuming we want to populate the verify folder input
                    const inputVerify = document.getElementById('input-verify-folder');
                    if (inputVerify) {
                        inputVerify.value = folder;
                        // optionally auto scan:
                        document.getElementById('btn-verify').click();
                        snack('Loaded random folder', 'success');
                    }
                } else {
                    snack('Could not find a random media folder', 'error');
                }
            } catch (err) {
                hideScrim();
                snack('Error getting random folder', 'error');
            }
        });
    }
});


// ════════════════════════════════════════════════════════════════
//  VERIFY TAB
// ════════════════════════════════════════════════════════════════

let verifyData = [];

document.getElementById('btn-verify').addEventListener('click', runVerify);

let _verifyConfirmTimer = null;
let _verifyConfirmed = false;
document.getElementById('btn-direct-verify').addEventListener('click', async (e) => {
    const btn = e.currentTarget;
    if (!_verifyConfirmed) {
        _verifyConfirmed = true;
        btn.innerHTML = `<span class="material-symbols-rounded" style="margin-right: 6px;">warning</span> Confirm Verification?`;
        btn.style.color = 'var(--md-error)';
        btn.style.backgroundColor = 'var(--md-error-container)';
        _verifyConfirmTimer = setTimeout(() => {
            _verifyConfirmed = false;
            btn.innerHTML = `<span class="material-symbols-rounded" style="margin-right: 6px;">fact_check</span> Verify Folder`;
            btn.style.color = '';
            btn.style.backgroundColor = '';
        }, 3000);
    } else {
        clearTimeout(_verifyConfirmTimer);
        _verifyConfirmed = false;
        btn.innerHTML = `<span class="material-symbols-rounded" style="margin-right: 6px;">fact_check</span> Verify Folder`;
        btn.style.color = '';
        btn.style.backgroundColor = '';
        
        const folder = getInput('input-verify-folder');
        if (!folder) return snack('Folder path required', 'error');
        snack('Processing verification...', 'info');
        showScrim('Verifying with manifest...');
        
        try {
            const data = await window.pywebview.api.verify_manifest(folder);
            hideScrim();
            if (data.error) throw new Error(data.error);
            
            snack(data.message || 'Verification complete', 'success');
            
            // Optionally auto-scan if valid
            runVerify(); 
        } catch (err) {
            hideScrim();
            snack(err.message, 'error');
        }
    }
});

document.getElementById('btn-verify-clear').addEventListener('click', () => {
    document.getElementById('input-verify-folder').value = '';
    document.getElementById('verify-empty').style.display = 'flex';
    document.getElementById('verify-results').style.display = 'none';
    document.getElementById('verify-summary').style.display = 'none';
    document.getElementById('verify-timeline').style.display = 'none';
    document.getElementById('verify-progress').style.display = 'none';
    document.getElementById('input-verify-folder').dispatchEvent(new Event('input'));
});

document.getElementById('btn-verify-json').addEventListener('click', () => {
    if (!verifyData || verifyData.length === 0) {
        snack("No data to copy", "error");
        return;
    }
    
    // Get active filters
    const activeChip = document.querySelector('#verify-results-header .filter-chip.active');
    const statusFilter = activeChip ? activeChip.dataset.filter : 'all';
    const dateFilter = activeChip ? activeChip.dataset.date : null;
    
    // Apply filters
    let filtered = verifyData;
    if (statusFilter && statusFilter !== 'all') {
        filtered = filtered.filter(f => f.status === statusFilter);
    }
    if (dateFilter) {
        filtered = filtered.filter(f => f.date && f.date.split(' ')[0] === dateFilter);
    }
    
    const extractFilenameDate = (filename) => {
        const match = filename.match(/(?:19|20)\d{6}/);
        return match ? match[0] : null;
    };

    const issues = [];
    const healthy = [];

    filtered.forEach(f => {
        const fnDate = extractFilenameDate(f.name);
        const mismatch = hasDateMismatch(f.name, f.date);
        
        let issueType = null;
        if (f.status === 'missing') issueType = 'MISSING_EXIF';
        else if (f.status === 'zero') issueType = 'ZERO_DATE';
        else if (mismatch) issueType = 'FILENAME_MISMATCH';

        const fileData = {
            filename: f.name,
            absolute_path: f.path,
            exif_date_raw: f.date || null,
            filename_date_extracted: fnDate
        };

        if (issueType) {
            fileData.issue_type = issueType;
            fileData.action_required = true;
            issues.push(fileData);
        } else {
            healthy.push(fileData);
        }
    });

    const aiPayload = {
        _meta: {
            purpose: "EXIF verification export for AI Agent analysis",
            total_filtered_files: filtered.length,
            issues_count: issues.length,
            healthy_count: healthy.length,
            active_filters: { status: statusFilter || 'date_specific', date: dateFilter }
        },
        issues: issues,
        healthy_files: healthy
    };

    let finalOutput = "";
    const includePrompt = document.getElementById('check-ai-prompt').checked;
    
    if (includePrompt) {
        finalOutput += `Act as a digital forensics expert. I am providing you with contact sheet(s) of media thumbnails and a JSON export of their EXIF metadata. Some of these files have missing or incorrect dates (marked in the JSON). Please cross-reference the visual clues in the contact sheets with the chronological metadata of the healthy files to suggest the exact date and time for the missing files. Pay close attention to:
- Lighting and weather conditions (e.g., shadows, time of day, cloud cover)
- People and objects (e.g., changes in outfits, vehicles, background scenery)
- Watermarks or text (e.g., Snapchat/social media overlays)
Match the filenames printed on the thumbnails to the JSON entries.

IMPORTANT: Do not make any changes or alter any files yet. Explain your forensic reasoning and suggested dates/times first for review.

Here is the metadata:

`;
    }

    finalOutput += JSON.stringify(aiPayload, null, 2);
    
    navigator.clipboard.writeText(finalOutput)
        .then(() => snack(`Copied ${includePrompt ? 'Prompt + JSON' : 'JSON'} (${issues.length} issues) to clipboard`, "success"))
        .catch(err => snack("Failed to copy", "error"));
});

document.getElementById('btn-contact-sheet').addEventListener('click', async (e) => {
    const folder = getInput('input-verify-folder');
    if (!folder) { snack('Paste a folder path first.', 'error'); return; }
    
    let filterDate = null;
    let outliersOnly = false;
    if (e.shiftKey) {
        const input = prompt("Filter Contact Sheet by Date (e.g. 2021-03-30), or type 'outliers' for outliers only:", "");
        if (input === null) return;
        const trimmed = input.trim();
        if (trimmed.toLowerCase() === 'outliers') {
            outliersOnly = true;
        } else if (trimmed.length > 0) {
            filterDate = trimmed;
        }
    }

    const btn = document.getElementById('btn-contact-sheet');
    btn.innerHTML = `<span class="material-symbols-rounded loading-spinner" style="margin-right: 6px;">progress_activity</span>Generating...`;
    btn.disabled = true;

    try {
        const result = await window.pywebview.api.create_contact_sheet(
            folder,
            verifyData || [],
            filterDate,
            null,
            null,
            outliersOnly
        );
        if (result.ok) {
            const filterNotice = outliersOnly ? ' (Outliers)' : (filterDate ? ` (${filterDate})` : '');
            snack(`Generated ${result.count} sheet(s)${filterNotice} in exports folder`, 'success');
        } else {
            snack(result.error, 'error');
        }
    } catch (err) {
        snack('Generation failed: ' + err.message, 'error');
    } finally {
        btn.innerHTML = `<span class="material-symbols-rounded" style="margin-right: 6px;">grid_view</span>Contact Sheet`;
        btn.disabled = false;
    }
});

// Allow Enter key to trigger scan
document.getElementById('input-verify-folder').addEventListener('keydown', e => {
    if (e.key === 'Enter') runVerify();
});

async function runVerify() {
    let folder = getInput('input-verify-folder');
    if (!folder) {
        try {
            const clipText = await navigator.clipboard.readText();
            if (clipText && clipText.trim().length > 0) {
                folder = clipText.trim().replace(/^["']|["']$/g, '');
                document.getElementById('input-verify-folder').value = folder;
                document.getElementById('input-verify-folder').dispatchEvent(new Event('input'));
                snack('Auto-pasted from clipboard', 'info');
            } else {
                snack('Paste a folder path first.', 'error');
                return;
            }
        } catch (e) {
            snack('Paste a folder path first.', 'error');
            return;
        }
    }

    document.getElementById('verify-empty').style.display = 'none';
    document.getElementById('verify-results').style.display = 'none';
    document.getElementById('verify-timeline').style.display = 'none';
    document.getElementById('verify-progress').style.display = 'block';

    try {
        const result = await window.pywebview.api.verify_folder(folder);
        document.getElementById('verify-progress').style.display = 'none';

        if (!result.ok) { snack(result.error, 'error'); return; }

        if (result.total === 0) {
            snack('No media files found in this folder.', 'info');
            document.getElementById('verify-empty').style.display = 'flex';
            return;
        }

        document.getElementById('chip-total').textContent = result.total;
        document.getElementById('chip-ok').textContent = result.with_date;
        document.getElementById('chip-missing').textContent = result.missing_date;
        
        if (result.zero_date > 0) {
            document.getElementById('chip-zero-count').textContent = result.zero_date;
            document.getElementById('chip-zero').style.display = 'inline-flex';
        } else {
            document.getElementById('chip-zero').style.display = 'none';
        }


        if (result.earliest_date && result.latest_date) {
            const parseExifDate = (d) => {
                const parts = d.split(' ');
                const p = parts[0].split(':');
                if (p.length !== 3) return null;
                const months = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
                return {
                    y: p[0],
                    m: months[parseInt(p[1], 10) - 1],
                    day: parseInt(p[2], 10),
                    timeStr: parts[1] ? (function() {
                        const t = parts[1].split(':');
                        if (t.length < 2) return '';
                        let h = parseInt(t[0], 10);
                        const ampm = h >= 12 ? 'PM' : 'AM';
                        h = h % 12 || 12;
                        return `${h}:${t[1]} ${ampm}`;
                    })() : '',
                    rawDate: parts[0]
                };
            };

            const start = parseExifDate(result.earliest_date);
            const end = parseExifDate(result.latest_date);

            if (start && end) {
                const makeCalWidget = (dateObj) => {
                    return `
                        <div style="display:inline-flex; align-items:center; gap:8px; background:var(--md-surface-container-high); padding:2px 10px 2px 2px; border-radius:16px;">
                            <div style="width:26px; height:26px; border-radius:50%; background:var(--md-primary); color:var(--md-on-primary); display:flex; align-items:center; justify-content:center; font-family:var(--font-mono); font-weight:700; font-size:13px; line-height:1; box-shadow: 0 1px 3px rgba(0,0,0,0.2);">
                                ${dateObj.day}
                            </div>
                            <div style="display:flex; flex-direction:column; line-height:1;">
                                <span style="font-size:10px; font-weight:800; text-transform:uppercase; color:var(--md-primary); letter-spacing:0.5px;">${dateObj.m}</span>
                                <span style="font-size:11px; color:var(--md-on-surface-variant); font-weight:500;">${dateObj.y}</span>
                            </div>
                        </div>
                    `;
                };

                let html = '';
                const arrow = `<span class="material-symbols-rounded" style="opacity:0.4; font-size:20px; margin: 0 4px;">arrow_right_alt</span>`;
                
                if (start.rawDate === end.rawDate) {
                    html = makeCalWidget(start);
                    if (start.timeStr && end.timeStr && start.timeStr !== end.timeStr) {
                        html += `<span class="timeline-time-faint" style="margin-left:8px; font-weight:500; font-size:13px;">${start.timeStr} — ${end.timeStr}</span>`;
                    } else if (start.timeStr) {
                        html += `<span class="timeline-time-faint" style="margin-left:8px; font-weight:500; font-size:13px;">${start.timeStr}</span>`;
                    }
                } else if (start.y === end.y) {
                    html = `${makeCalWidget(start)} ${arrow} ${makeCalWidget(end)}`;
                } else {
                    html = `${makeCalWidget(start)} ${arrow} ${makeCalWidget(end)}`;
                }
                
                document.getElementById('timeline-text').innerHTML = html;
                document.getElementById('verify-timeline').style.display = 'inline-flex';
            } else {
                document.getElementById('verify-timeline').style.display = 'none';
            }
        } else {
            document.getElementById('verify-timeline').style.display = 'none';
        }

        // Generate Date Filters
        const dateMap = new Map();
        result.files.forEach(f => {
            if (f.status === 'ok' && f.date) {
                const parts = f.date.split(' ');
                const dateStr = parts[0];
                const timeStr = parts[1] || "";
                if (!dateMap.has(dateStr)) {
                    dateMap.set(dateStr, { min: timeStr, max: timeStr });
                } else {
                    const stats = dateMap.get(dateStr);
                    if (timeStr && timeStr < stats.min) stats.min = timeStr;
                    if (timeStr && timeStr > stats.max) stats.max = timeStr;
                }
            }
        });
        
        const dateFiltersContainer = document.getElementById('date-filters');
        const dateFiltersArea = document.getElementById('date-filters-area');
        if (dateMap.size > 0) {
            const uniqueDates = Array.from(dateMap.keys()).sort();
            const formatShortDate = (d) => {
                const p = d.split(':');
                if (p.length !== 3) return d;
                const months = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
                return `${parseInt(p[2], 10)} ${months[parseInt(p[1], 10) - 1]} ${p[0]}`;
            };
            const formatTimeOnly = (t) => {
                if (!t) return '';
                const parts = t.split(':');
                if (parts.length < 2) return '';
                let h = parseInt(parts[0], 10);
                const m = parts[1];
                const ampm = h >= 12 ? 'PM' : 'AM';
                h = h % 12;
                if (h === 0) h = 12;
                return `${h}:${m} ${ampm}`;
            };
            
            dateFiltersContainer.innerHTML = uniqueDates.map(d => {
                const stats = dateMap.get(d);
                let timeRange = '';
                if (stats.min && stats.max) {
                    const minStr = formatTimeOnly(stats.min);
                    const maxStr = formatTimeOnly(stats.max);
                    if (minStr === maxStr) {
                        timeRange = `<span style="opacity:0.6; font-size:11px; margin-left:6px; font-weight:normal;">${minStr}</span>`;
                    } else {
                        timeRange = `<span style="opacity:0.6; font-size:11px; margin-left:6px; font-weight:normal;">${minStr} — ${maxStr}</span>`;
                    }
                }
                return `<button class="filter-chip filter-chip-date" data-date="${d}">
                    <span class="material-symbols-rounded" style="font-size:16px;">calendar_today</span> 
                    <span style="font-weight: 500;">${formatShortDate(d)}</span> 
                    ${timeRange}
                </button>`;
            }).join('');
            dateFiltersArea.style.display = 'block';
        } else {
            dateFiltersArea.style.display = 'none';
        }

        verifyData = result.files;
        computeSuggestions(verifyData);
        renderVerifyTable('all');
        document.getElementById('verify-results').style.display = 'block';

        snack(`Scan complete — ${result.missing_date} file(s) missing dates.`, result.missing_date > 0 ? 'error' : 'success');
    } catch (err) {
        document.getElementById('verify-progress').style.display = 'none';
        snack('Scan failed: ' + err.message, 'error');
    }
}

function getSequencePrefix(filename) {
    const match = filename.match(/^([a-zA-Z_-]+)\d+/);
    return match ? match[1] : null;
}

function computeSuggestions(files) {
    for (let i = 0; i < files.length; i++) {
        if (files[i].status === 'missing' || files[i].status === 'zero') {
            const myPrefix = getSequencePrefix(files[i].name);
            if (!myPrefix) continue;
            
            let suggested = null;
            for (let j = i - 1; j >= 0; j--) {
                if (files[j].status === 'ok' && files[j].date) {
                    if (getSequencePrefix(files[j].name) === myPrefix) {
                        suggested = files[j].date;
                        break;
                    }
                }
            }
            if (!suggested) {
                for (let j = i + 1; j < files.length; j++) {
                    if (files[j].status === 'ok' && files[j].date) {
                        if (getSequencePrefix(files[j].name) === myPrefix) {
                            suggested = files[j].date;
                            break;
                        }
                    }
                }
            }
            if (suggested) {
                files[i].suggestedDate = suggested;
            }
        }
    }
}

function hasDateMismatch(filename, exifDate) {
    if (filename.toLowerCase().includes('snapchat')) return false;
    if (!exifDate || exifDate === "0000:00:00 00:00:00") return false;
    const datePart = exifDate.split(' ')[0].replace(/:/g, '');
    const match = filename.match(/(?:19|20)\d{6}/); 
    if (match && match[0] !== datePart) return true;
    return false;
}

window.copyToClipboard = function(text) {
    navigator.clipboard.writeText(text)
        .then(() => snack('Copied to clipboard', 'success'))
        .catch(() => snack('Failed to copy', 'error'));
};

function formatRealWorldTime(d) {
    if (!d || d === "0000:00:00 00:00:00") return '—';
    const parts = d.split(' ');
    const p = parts[0].split(':');
    if (p.length !== 3) return d;
    const months = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
    const month = months[parseInt(p[1], 10) - 1];
    let timeStr = '';
    if (parts[1]) {
        const t = parts[1].split(':');
        if (t.length >= 2) {
            let h = parseInt(t[0], 10);
            const m = t[1];
            const ampm = h >= 12 ? 'PM' : 'AM';
            h = h % 12;
            if (h === 0) h = 12;
            timeStr = ` ${h}:${m} ${ampm}`;
        }
    }
    return `${parseInt(p[2], 10)} ${month} ${p[0]}${timeStr}`;
}

function renderVerifyTable(filter, dateFilter = null) {
    const tbody = document.getElementById('verify-table-body');
    let filtered = verifyData;
    
    if (filter && filter !== 'all') {
        filtered = filtered.filter(f => f.status === filter);
    }
    
    if (dateFilter) {
        filtered = filtered.filter(f => {
            if (!f.date) return false;
            return f.date.split(' ')[0] === dateFilter;
        });
    }

    tbody.innerHTML = filtered.map(f => {
        const mismatch = hasDateMismatch(f.name, f.date);
        const trClass = (f.status === 'missing' || f.status === 'zero') ? 'row-error' : '';
        const badge = mismatch ? `<span class="badge badge-warning" style="margin-left:8px; font-size:10px; padding:2px 6px; border-radius:4px; background:var(--md-warning-container); color:var(--md-warning); font-weight: 500;">Mismatch</span>` : '';
        return `
        <tr class="${trClass}">
            <td><span class="status-dot ${f.status}"></span></td>
            <td>
                <div class="thumb-container">
                    <img class="lazy-thumb" data-path="${f.path.replace(/\\/g, '\\\\').replace(/'/g, "\\'")}" src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7" style="display:block;" />
                </div>
            </td>
            <td>
                <div style="display:flex; align-items:center; gap:6px;">
                    ${escapeHtml(f.name)}${badge}
                    <button class="action-chip" onclick="copyToClipboard('${escapeHtml(f.name)}')">copy</button>
                    <button class="action-chip" onclick="copyToClipboard('${f.path.replace(/\\/g, '\\\\').replace(/'/g, "\\'")}')">path</button>
                    <button class="action-chip" style="background:var(--md-primary); color:var(--md-on-primary); border:none;" onclick="jumpToWriter('${f.path.replace(/\\/g, '\\\\').replace(/'/g, "\\'")}', '${f.date && f.date !== '—' ? f.date.substring(0, 19) : ''}')">fix</button>
                </div>
            </td>
            <td class="cell-date">${f.date ? escapeHtml(f.date) : '—'}</td>
            <td class="cell-date" style="font-weight: 500;">
                ${(f.status === 'missing' || f.status === 'zero') ? `
                    <div style="display:flex; align-items:center; gap:12px; justify-content:flex-end; width:100%;">
                        ${f.suggestedDate ? `<span style="font-size:11.5px; color:var(--md-outline-variant); font-family:var(--font-mono); font-weight:500;">Suggest: <span style="color:var(--md-on-surface);">${f.suggestedDate.split(' ')[0]}</span></span>` : ''}
                        <button class="btn-tonal" style="padding: 0 12px; height: 26px; min-height: 26px; border-radius:6px; font-size: 12px; font-weight: 600; background: var(--md-error-container); color: var(--md-error); border: 1px solid var(--md-error); cursor: pointer;" onclick="jumpToWriter('${f.path.replace(/\\/g, '\\\\').replace(/'/g, "\\'")}', '${f.suggestedDate || ''}')">Fix Date ➔</button>
                    </div>
                ` : formatRealWorldTime(f.date)}
            </td>
            <td></td>
        </tr>
        `;
    }).join('');
    
    // Lazy load thumbnails
    const lazyThumbs = document.querySelectorAll('.lazy-thumb');
    
    // Add double click listener to open the file
    lazyThumbs.forEach(thumb => {
        thumb.addEventListener('dblclick', () => {
            const path = thumb.dataset.path;
            if (path && window.pywebview && window.pywebview.api) {
                window.pywebview.api.open_file(path).catch(e => console.error(e));
            }
        });
    });

    if ('IntersectionObserver' in window) {
        const thumbObserver = new IntersectionObserver((entries, observer) => {
            entries.forEach(async entry => {
                if (entry.isIntersecting) {
                    const img = entry.target;
                    observer.unobserve(img);
                    const path = img.dataset.path;
                    if (path && window.pywebview && window.pywebview.api) {
                        try {
                            const b64 = await window.pywebview.api.get_thumbnail_b64(path);
                            if (b64) {
                                img.src = 'data:image/jpeg;base64,' + b64;
                                img.style.display = 'block';
                            }
                        } catch(e) {}
                    }
                }
            });
        }, { rootMargin: '100px 0px' });
        lazyThumbs.forEach(thumb => thumbObserver.observe(thumb));
    }
}

// Filter chips
document.getElementById('verify-results-header').addEventListener('click', e => {
    const chip = e.target.closest('.filter-chip');
    if (!chip) return;
    
    document.querySelectorAll('#verify-results-header .filter-chip').forEach(c => c.classList.remove('active'));
    chip.classList.add('active');
    
    renderVerifyTable(chip.dataset.filter, chip.dataset.date);
});

function jumpToWriter(path, suggestedDate = '') {
    document.querySelector('[data-tab="writer"]').click();
    document.getElementById('input-writer-path').value = path;
    // Trigger floating label
    document.getElementById('input-writer-path').dispatchEvent(new Event('input'));
    
    if (suggestedDate) {
        document.getElementById('input-write-date').value = suggestedDate;
        document.getElementById('input-write-date').dispatchEvent(new Event('input'));
    }
    
    runRead();
}


// ════════════════════════════════════════════════════════════════
//  WRITER TAB
// ════════════════════════════════════════════════════════════════

document.getElementById('btn-read').addEventListener('click', runRead);

document.getElementById('btn-writer-clear').addEventListener('click', () => {
    document.getElementById('input-writer-path').value = '';
    document.getElementById('input-write-date').value = '';
    document.getElementById('writer-read-card').style.display = 'none';
    document.getElementById('writer-write-card').style.display = 'none';
    document.getElementById('writer-result-card').style.display = 'none';
    document.getElementById('input-writer-path').dispatchEvent(new Event('input'));
    document.getElementById('input-write-date').dispatchEvent(new Event('input'));
});

document.getElementById('input-writer-path').addEventListener('keydown', e => {
    if (e.key === 'Enter') runRead();
});

async function runRead() {
    const filepath = getInput('input-writer-path');
    if (!filepath) { snack('Paste a file path first.', 'error'); return; }

    showScrim('Reading EXIF metadata…');

    try {
        const result = await window.pywebview.api.read_exif(filepath);
        hideScrim();

        if (!result.ok) { snack(result.error, 'error'); return; }

        document.getElementById('w-filename').textContent = result.file;
        const typeBadge = document.getElementById('w-filetype-badge');
        if (result.type) {
            typeBadge.textContent = result.type;
            typeBadge.className = 'badge badge-success';
            typeBadge.style.display = 'inline-block';
        } else {
            typeBadge.style.display = 'none';
        }
        
        // Handle Copy Buttons
        const btnCopyFilename = document.getElementById('btn-copy-filename');
        if (btnCopyFilename) {
            const newBtn = btnCopyFilename.cloneNode(true);
            btnCopyFilename.parentNode.replaceChild(newBtn, btnCopyFilename);
            newBtn.addEventListener('click', () => copyToClipboard(result.file));
        }

        const btnCopyPath = document.getElementById('btn-copy-filepath');
        if (btnCopyPath) {
            const newBtn = btnCopyPath.cloneNode(true);
            btnCopyPath.parentNode.replaceChild(newBtn, btnCopyPath);
            newBtn.addEventListener('click', () => copyToClipboard(filepath));
        }
        
        // Handle Extended Metadata
        const ext = result.extended || {};
        
        // Camera
        const camRow = document.getElementById('w-ext-camera-row');
        if (ext.make || ext.model) {
            let camStr = [ext.make, ext.model].filter(Boolean).join(' ');
            document.getElementById('w-camera').textContent = camStr;
            camRow.style.display = 'flex';
        } else {
            camRow.style.display = 'none';
        }
        
        // Video Info
        const vidRow = document.getElementById('w-ext-video-row');
        if (ext.duration || ext.fps) {
            let vidParts = [];
            if (ext.duration) vidParts.push(`Duration: ${ext.duration}`);
            if (ext.fps) vidParts.push(`FPS: ${ext.fps}`);
            document.getElementById('w-video-info').textContent = vidParts.join(' | ');
            vidRow.style.display = 'flex';
        } else {
            vidRow.style.display = 'none';
        }

        const locRow = document.getElementById('w-ext-location-row');
        const btnCopyGps = document.getElementById('btn-copy-gps');
        const btnMapsGps = document.getElementById('btn-maps-gps');
        if (ext.lat && ext.lon) {
            const coordStr = `${ext.lat}, ${ext.lon}`;
            document.getElementById('w-location').textContent = coordStr;
            locRow.style.display = 'flex';
            
            // Clean up old listener
            const newBtn = btnCopyGps.cloneNode(true);
            btnCopyGps.parentNode.replaceChild(newBtn, btnCopyGps);
            newBtn.addEventListener('click', () => {
                copyToClipboard(coordStr);
            });
            
            if (btnMapsGps) {
                const newMapsBtn = btnMapsGps.cloneNode(true);
                btnMapsGps.parentNode.replaceChild(newMapsBtn, btnMapsGps);
                newMapsBtn.addEventListener('click', () => {
                    const url = `https://www.google.com/maps/search/?api=1&query=${ext.lat},${ext.lon}`;
                    if (window.pywebview && window.pywebview.api) {
                        window.pywebview.api.open_in_browser(url);
                    } else {
                        window.open(url, '_blank');
                    }
                });
            }
        } else {
            locRow.style.display = 'none';
        }

        const btnText = document.getElementById('btn-rename-text');
        const btnPreserveText = document.getElementById('btn-rename-preserve-text');
        if (result.current_date) {
            // Only take the first 19 characters to strip timezone (like Python does)
            const cleanDate = result.current_date.substring(0, 19);
            const d = cleanDate.replace(/:/g, '').replace(' ', '_');
            const parts = result.file.split('.');
            const ext = parts.length > 1 ? parts.pop() : '';
            const cleanName = `${d}${ext ? '.' + ext : ''}`;
            btnText.textContent = `Rename to ${cleanName}`;
            btnText.dataset.newName = cleanName;

            let nameWithTags = cleanName;
            const oldFile = result.file;
            const oldMatch = oldFile.match(/(\d{8}[_-]?\d{6})/);
            if (oldMatch) {
                nameWithTags = oldFile.replace(oldMatch[1], d);
            } else {
                nameWithTags = d + "_" + oldFile;
            }
            btnPreserveText.textContent = `Rename to ${nameWithTags}`;
            btnPreserveText.dataset.newName = nameWithTags;
            
            const preserveBtn = document.getElementById('btn-rename-preserve');
            if (cleanName === nameWithTags) {
                preserveBtn.style.display = 'none';
            } else {
                preserveBtn.style.display = '';
            }
        } else {
            btnText.textContent = 'Rename (Clean)';
            btnPreserveText.textContent = 'Rename (Keep Tags)';
        }

        const tagContainer = document.getElementById('w-all-tags');
        if (result.all_tags && result.all_tags.length > 0) {
            const filteredTags = result.all_tags.filter(t => !t.tag.includes('Sub Sec Time'));
            
            if (filteredTags.length > 0) {
                tagContainer.innerHTML = filteredTags.map(t => {
                    let tagName = escapeHtml(t.tag);
                    let tagVal = escapeHtml(t.value);
                    
                    // Parse [Group] into a styled badge
                    const match = t.tag.match(/^\[(.*?)\]\s+(.*)$/);
                    if (match) {
                        let groupName = match[1];
                        if (groupName === 'Composite') groupName = 'Exiftool';
                        tagName = `<span class="tag-group">${escapeHtml(groupName)}</span> ${escapeHtml(match[2])}`;
                    }

                    if (/^\d{4}:\d{2}:\d{2} \d{2}:\d{2}:\d{2}/.test(t.value)) {
                        const realDate = formatRealWorldTime(t.value);
                        if (realDate && realDate !== '—') {
                            tagVal = `<span class="tag-raw-time">${tagVal}</span> <span class="tag-real-time">${realDate}</span>`;
                        } else {
                            tagVal = `<span class="tag-raw-time">${tagVal}</span>`;
                        }
                    } else {
                        tagVal = `<span class="tag-raw-time">${tagVal}</span>`;
                    }
                    
                    return `<div class="tag-row"><div class="tag-name-wrapper">${tagName}</div><div class="tag-value">${tagVal}</div></div>`;
                }).join('');
            } else {
                tagContainer.innerHTML = '<div class="tag-row"><span class="tag-name">No date tags found</span></div>';
            }
        } else {
            tagContainer.innerHTML = '<div class="tag-row"><span class="tag-name">No date tags found</span></div>';
        }

        document.getElementById('writer-read-card').style.display = 'block';
        document.getElementById('writer-write-card').style.display = 'block';
        document.getElementById('writer-result-card').style.display = 'none';
    } catch (err) {
        hideScrim();
        snack('Read failed: ' + err.message, 'error');
    }
}

document.getElementById('btn-write').addEventListener('click', runWrite);

document.getElementById('input-write-date').addEventListener('keydown', e => {
    if (e.key === 'Enter') runWrite();
});

document.getElementById('input-write-date').addEventListener('input', e => {
    const val = e.target.value.trim();
    const preview = document.getElementById('w-write-preview');
    if (/^\d{4}:\d{2}:\d{2}( \d{2}:\d{2}:\d{2})?$/.test(val)) {
        preview.textContent = '➔ ' + formatRealWorldTime(val);
    } else {
        preview.textContent = '';
    }
});

async function runWrite() {
    const filepath = getInput('input-writer-path');
    const dateStr = getInput('input-write-date');

    if (!filepath) { snack('No file path specified.', 'error'); return; }
    if (!dateStr) { snack('Enter a date to write.', 'error'); return; }

    if (!/^\d{4}:\d{2}:\d{2}\s\d{2}:\d{2}:\d{2}$/.test(dateStr)) {
        snack('Invalid format. Use YYYY:MM:DD HH:MM:SS', 'error');
        return;
    }

    showScrim('Writing EXIF metadata…');

    try {
        const result = await window.pywebview.api.write_exif(filepath, dateStr);
        hideScrim();

        if (!result.ok) { snack(result.error, 'error'); return; }

        document.getElementById('w-before').textContent = result.date_before;
        document.getElementById('w-after').textContent = result.date_after;

        const badge = document.getElementById('w-badge');
        if (result.verified) {
            badge.className = 'result-badge success';
            badge.textContent = '✓ Verified — date written and confirmed';
        } else {
            badge.className = 'result-badge warning';
            badge.textContent = '⚠ Written — minor UTC roundtrip difference (normal for videos)';
        }

        document.getElementById('writer-result-card').style.display = 'block';

        snack('Metadata written successfully.', 'success');
    } catch (err) {
        hideScrim();
        snack('Write failed: ' + err.message, 'error');
    }
}


document.getElementById('btn-rename-from-exif').addEventListener('click', async () => {
    const filepath = getInput('input-writer-path');
    if (!filepath) { snack('No file path specified.', 'error'); return; }

    showScrim('Renaming file…');
    try {
        const result = await window.pywebview.api.rename_from_exif(filepath, false);
        hideScrim();
        if (result.ok) {
            snack(result.message, 'success');
            document.getElementById('input-writer-path').value = result.new_path;
            document.getElementById('input-writer-path').dispatchEvent(new Event('input'));
            document.getElementById('w-filename').textContent = result.new_path.split(/[\/\\]/).pop();
        } else {
            snack(result.error, 'error');
        }
    } catch (err) {
        hideScrim();
        snack('Rename failed: ' + err.message, 'error');
    }
});

document.getElementById('btn-rename-preserve').addEventListener('click', async () => {
    const filepath = getInput('input-writer-path');
    if (!filepath) { snack('No file path specified.', 'error'); return; }

    showScrim('Renaming file (preserving tags)…');
    try {
        const result = await window.pywebview.api.rename_from_exif(filepath, true);
        hideScrim();
        if (result.ok) {
            snack(result.message, 'success');
            document.getElementById('input-writer-path').value = result.new_path;
            document.getElementById('input-writer-path').dispatchEvent(new Event('input'));
            document.getElementById('w-filename').textContent = result.new_path.split(/[\/\\]/).pop();
        } else {
            snack(result.error, 'error');
        }
    } catch (err) {
        hideScrim();
        snack('Rename failed: ' + err.message, 'error');
    }
});

document.getElementById('btn-extract-filename').addEventListener('click', async () => {
    const filepath = getInput('input-writer-path');
    if (!filepath) { snack('No file path specified.', 'error'); return; }

    try {
        const result = await window.pywebview.api.parse_date_from_filename(filepath);
        if (result.ok) {
            document.getElementById('input-write-date').value = result.date_str;
            document.getElementById('input-write-date').dispatchEvent(new Event('input'));
            snack('Extracted date. Click Write to apply.', 'info');
        } else {
            snack(result.error, 'error');
        }
    } catch (err) {
        snack('Extraction failed: ' + err.message, 'error');
    }
});

// ════════════════════════════════════════════════════════════════
//  SYNC TAB
// ════════════════════════════════════════════════════════════════

// Live EXIF preview on paste/input — fires immediately without pressing any button
['input-sync-source', 'input-sync-target'].forEach(id => {
    const input = document.getElementById(id);
    const isSource = id.includes('source');
    const prefix = isSource ? 'src' : 'tgt';

    const card     = document.getElementById(`sync-${prefix}-preview`);
    const dateEl   = document.getElementById(`sync-${prefix}-date`);
    const humanEl  = document.getElementById(`sync-${prefix}-real-date`);
    const fileEl   = document.getElementById(`sync-${prefix}-filename`);
    const badgeEl  = document.getElementById(`sync-${prefix}-badge`);

    let debounceTimer = null;

    function showSkeleton() {
        card.className = 'sync-preview-card visible loading';
    }

    async function showContent(result, path) {
        const filename = result.file || '(unknown)';
        fileEl.textContent = filename;

        if (result.type) {
            badgeEl.textContent = result.type;
            badgeEl.style.display = 'inline-block';
        } else {
            badgeEl.style.display = 'none';
        }

        dateEl.textContent = result.current_date || '(no date)';
        humanEl.textContent = result.current_date ? formatRealWorldTime(result.current_date) : '';
        
        // Fetch thumbnail
        try {
            const b64 = await window.pywebview.api.get_thumbnail_b64(path);
            const imgEl = document.getElementById(`sync-${prefix}-img`);
            if (b64) {
                imgEl.src = 'data:image/jpeg;base64,' + b64;
                imgEl.style.display = 'block';
            } else {
                imgEl.style.display = 'none';
            }
        } catch(e) {}
        
        card.className = 'sync-preview-card visible loaded';
    }

    function hideCard() {
        card.className = 'sync-preview-card';
    }

    async function preview() {
        const path = input.value.trim().replace(/^["']|["']$/g, '');
        if (!path) { hideCard(); return; }

        showSkeleton();
        try {
            const result = await window.pywebview.api.read_exif(path);
            if (result.ok) {
                await showContent(result, path);
            } else {
                hideCard();
            }
        } catch {
            hideCard();
        }
    }

    // Fire immediately on paste (content arrives after event, so use setTimeout 0)
    input.addEventListener('paste', () => {
        clearTimeout(debounceTimer);
        debounceTimer = setTimeout(preview, 50);
    });

    // Fire with 400ms debounce during manual typing
    input.addEventListener('input', () => {
        clearTimeout(debounceTimer);
        debounceTimer = setTimeout(preview, 400);
    });

    // Keep Enter as an immediate trigger
    input.addEventListener('keydown', e => {
        if (e.key === 'Enter') { clearTimeout(debounceTimer); preview(); }
    });
});

document.getElementById('btn-sync-clear').addEventListener('click', () => {
    document.getElementById('input-sync-source').value = '';
    document.getElementById('input-sync-target').value = '';
    document.getElementById('sync-src-preview').className = 'sync-preview-card';
    document.getElementById('sync-tgt-preview').className = 'sync-preview-card';
    document.getElementById('sync-result-card').style.display = 'none';
    document.getElementById('input-sync-source').dispatchEvent(new Event('input'));
    document.getElementById('input-sync-target').dispatchEvent(new Event('input'));
});

document.getElementById('btn-sync').addEventListener('click', async () => {
    const source = getInput('input-sync-source');
    const target = getInput('input-sync-target');

    if (!source) { snack('Paste a source file path.', 'error'); return; }
    if (!target) { snack('Paste a target file path.', 'error'); return; }

    showScrim('Syncing EXIF metadata…');

    try {
        const result = await window.pywebview.api.sync_exif(source, target);
        hideScrim();

        if (!result.ok) { snack(result.error, 'error'); return; }

        document.getElementById('sync-mode').textContent = result.mode;
        document.getElementById('s-before').textContent = result.target_date_before;
        document.getElementById('s-after').textContent = result.target_date_after;

        const badge = document.getElementById('s-badge');
        if (result.verified) {
            badge.className = 'result-badge success';
            badge.textContent = '✓ Verified — source and target dates now match';
        } else {
            badge.className = 'result-badge warning';
            badge.textContent = '⚠ Synced — dates differ slightly (UTC roundtrip for videos)';
        }

        // Update target preview
        document.getElementById('sync-tgt-date').textContent = result.target_date_after;
        document.getElementById('sync-tgt-real-date').textContent = formatRealWorldTime(result.target_date_after);
        document.getElementById('sync-tgt-preview').style.display = 'flex';

        document.getElementById('sync-result-card').style.display = 'block';
        snack('Sync completed successfully.', 'success');
    } catch (err) {
        hideScrim();
        snack('Sync failed: ' + err.message, 'error');
    }
});
