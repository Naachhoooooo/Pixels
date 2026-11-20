import * as api from './api.js';
import * as ui from './ui.js';
import { initGestures } from './gestures.js';

const { elements, showToast, showLoading, showView, formatDateTime } = ui;

let files = [];
let currentIndex = 0;
let categories = [];
let currentBrowsePath = '';
let isLocalUser = false;
let devicePollTimer = null;
let pendingPollTimer = null;


document.addEventListener('DOMContentLoaded', () => {
    // --- Theme ---
    const savedTheme = localStorage.getItem('theme');
    const prefersDark = window.matchMedia('(prefers-color-scheme: dark)');
    const initialTheme = savedTheme || (prefersDark.matches ? 'dark' : 'light');
    document.documentElement.setAttribute('data-theme', initialTheme);
    if (elements.themeIcon) elements.themeIcon.textContent = initialTheme === 'dark' ? 'light_mode' : 'dark_mode';

    if (elements.themeToggleBtn) {
        elements.themeToggleBtn.addEventListener('click', () => {
            const current = document.documentElement.getAttribute('data-theme');
            const next = current === 'dark' ? 'light' : 'dark';
            document.documentElement.setAttribute('data-theme', next);
            localStorage.setItem('theme', next);
            if (elements.themeIcon) elements.themeIcon.textContent = next === 'dark' ? 'light_mode' : 'dark_mode';
        });
    }

    prefersDark.addEventListener('change', e => {
        if (!localStorage.getItem('theme')) {
            const isDark = e.matches;
            document.documentElement.setAttribute('data-theme', isDark ? 'dark' : 'light');
            if (elements.themeIcon) elements.themeIcon.textContent = isDark ? 'light_mode' : 'dark_mode';
        }
    });

    // --- Add Category Modal ---
    if (elements.cancelCategoryBtn) {
        elements.cancelCategoryBtn.addEventListener('click', () => {
            elements.addCategoryModal.classList.add('hidden');
        });
    }
    if (elements.addCategoryBackdrop) {
        elements.addCategoryBackdrop.addEventListener('click', () => {
            elements.addCategoryModal.classList.add('hidden');
        });
    }
    if (elements.addCategoryForm) {
        elements.addCategoryForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const newCat = elements.newCategoryInput.value.trim();
            if (newCat) {
                try {
                    const data = await api.addCategory(newCat);
                    if (!data.error) {
                        categories = data.categories;
                        renderCategories();
                        elements.addCategoryModal.classList.add('hidden');
                        showToast(`Category "${newCat}" added`);
                    } else {
                        showToast(data.error || 'Failed to add category', 'error');
                    }
                } catch (err) {
                    showToast('Network error while adding category.', 'error');
                }
            }
        });
    }

    // --- Login ---
    if (elements.loginForm) {
        elements.loginForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const passwordInput = document.getElementById('password');
            const password = passwordInput.value;
            if (elements.loginError) elements.loginError.textContent = '';

            try {
                const data = await api.loginUser(password);
                if (data.success) {
                    passwordInput.value = '';
                    if (data.pending) {
                        showView('pending');
                        startPendingPoll();
                    } else {
                        checkStatus();
                    }
                } else {
                    if (elements.loginError) elements.loginError.textContent = data.error || 'Login failed';
                }
            } catch (err) {
                if (elements.loginError) elements.loginError.textContent = 'Network error';
            }
        });
    }

    // --- Logout ---
    if (elements.logoutBtn) {
        elements.logoutBtn.addEventListener('click', async () => {
            await api.logoutUser();
            files = [];
            stopDevicePoll();
            stopPendingPoll();
            checkStatus();
        });
    }

    // --- Reset ---
    if (elements.resetBtn) {
        elements.resetBtn.addEventListener('click', async () => {
            if (confirm('Are you sure you want to start fresh? This will take you back to the folder selection screen.')) {
                await api.resetApp();
                files = [];
                checkStatus();
            }
        });
    }

    // --- Flush Cache ---
    if (elements.flushCacheBtn) {
        elements.flushCacheBtn.addEventListener('click', async () => {
            if (confirm('Are you sure you want to flush the image and video cache?')) {
                try {
                    const res = await api.flushCache();
                    if (res.success) showToast('Cache flushed successfully');
                    else showToast('Failed to flush cache', 'error');
                } catch (e) {
                    showToast('Network error', 'error');
                }
            }
        });
    }

    // --- Notification Bell ---
    if (elements.notifBell) {
        elements.notifBell.addEventListener('click', (e) => {
            e.stopPropagation();
            if (elements.notifDropdown) {
                elements.notifDropdown.classList.toggle('hidden');
            }
        });
        document.addEventListener('click', () => {
            if (elements.notifDropdown) {
                elements.notifDropdown.classList.add('hidden');
            }
        });
    }

    // --- Set Target ---
    if (elements.setTargetBtn) {
        elements.setTargetBtn.addEventListener('click', async () => {
            if (elements.folderError) elements.folderError.textContent = '';
            try {
                const data = await api.setTarget(currentBrowsePath);
                if (!data.error) {
                    initMainView();
                } else {
                    if (elements.folderError) elements.folderError.textContent = data.error || 'Failed to set target';
                }
            } catch (err) {
                if (elements.folderError) elements.folderError.textContent = 'Network error';
            }
        });
    }

    // --- Navigation ---
    if (elements.prevBtn) {
        elements.prevBtn.addEventListener('click', () => {
            if (currentIndex > 0) {
                currentIndex--;
                loadCurrentFile();
            }
        });
    }

    if (elements.nextBtn) {
        elements.nextBtn.addEventListener('click', () => {
            if (currentIndex < files.length - 1) {
                currentIndex++;
                loadCurrentFile();
            }
        });
    }

    // --- Undo ---
    if (elements.undoBtn) {
        elements.undoBtn.addEventListener('click', async () => {
            showLoading(true);
            try {
                const data = await api.undoMove();
                if (data.success) {
                    elements.undoBtn.classList.add('hidden');
                    showToast('Action undone');
                    initMainView();
                } else {
                    showToast(data.error || 'Failed to undo', 'error');
                }
            } catch (err) {
                showToast('Network error on undo.', 'error');
            } finally {
                showLoading(false);
            }
        });
    }

    // --- Restart (completion view) ---
    if (elements.restartBtn) {
        elements.restartBtn.addEventListener('click', () => {
            api.resetApp().finally(() => {
                files = [];
                checkStatus();
            });
        });
    }

    // --- Gestures ---
    initGestures(elements.mediaWrapper,
        () => { if (elements.prevBtn) elements.prevBtn.click(); },
        () => { if (elements.nextBtn) elements.nextBtn.click(); }
    );

    // --- Keyboard Navigation ---
    document.addEventListener('keydown', (e) => {
        if (elements.views.main && !elements.views.main.classList.contains('hidden')) {
            if (e.key === 'ArrowLeft' && elements.prevBtn) elements.prevBtn.click();
            else if (e.key === 'ArrowRight' && elements.nextBtn) elements.nextBtn.click();
            else if ((e.key === 'z' || e.key === 'Z') && (e.ctrlKey || e.metaKey)) {
                if (elements.undoBtn && !elements.undoBtn.classList.contains('hidden')) elements.undoBtn.click();
            }
        }
    });

    // --- Boot ---
    checkStatus();
});


// ============================================================
//  STATUS & ROUTING
// ============================================================

async function checkStatus() {
    try {
        const data = await api.fetchStatus();

        if (data.authenticated) {
            if (elements.logoutBtn) elements.logoutBtn.classList.remove('hidden');
            if (elements.flushCacheBtn) elements.flushCacheBtn.classList.remove('hidden');

            isLocalUser = data.isLocal;
            document.body.dataset.isLocal = data.isLocal ? 'true' : 'false';

            // Non-local device not yet approved
            if (!data.isLocal && !data.approved) {
                if (data.pending) {
                    showView('pending');
                    startPendingPoll();
                    return;
                }
                showView('login');
                return;
            }

            // Local admin: show notification bell + start polling
            if (data.isLocal && elements.notifBell) {
                elements.notifBell.classList.remove('hidden');
                startDevicePoll();
            }

            if (data.hasTarget) {
                if (elements.resetBtn) elements.resetBtn.classList.remove('hidden');
                if (data.activeFolder) currentBrowsePath = data.activeFolder;
                initMainView();
            } else {
                initFolderView('');
            }
        } else {
            if (elements.logoutBtn) elements.logoutBtn.classList.add('hidden');
            if (elements.resetBtn) elements.resetBtn.classList.add('hidden');
            if (elements.flushCacheBtn) elements.flushCacheBtn.classList.add('hidden');
            if (elements.notifBell) elements.notifBell.classList.add('hidden');
            showView('login');
        }
    } catch (err) {
        console.error('Status check failed', err);
        showView('login');
    }
}


// ============================================================
//  PENDING APPROVAL POLLING (non-local device waiting)
// ============================================================

function startPendingPoll() {
    stopPendingPoll();
    pendingPollTimer = setInterval(async () => {
        try {
            const data = await api.fetchStatus();
            if (data.approved) {
                stopPendingPoll();
                checkStatus();
            }
        } catch (e) { /* ignore */ }
    }, 5000);
}

function stopPendingPoll() {
    if (pendingPollTimer) {
        clearInterval(pendingPollTimer);
        pendingPollTimer = null;
    }
}


// ============================================================
//  DEVICE APPROVAL POLLING (local admin)
// ============================================================

function startDevicePoll() {
    stopDevicePoll();
    pollPendingDevices();
    devicePollTimer = setInterval(pollPendingDevices, 10000);
}

function stopDevicePoll() {
    if (devicePollTimer) {
        clearInterval(devicePollTimer);
        devicePollTimer = null;
    }
}

async function pollPendingDevices() {
    if (!isLocalUser) return;
    try {
        const data = await api.fetchPendingDevices();
        if (data.devices) renderNotifications(data.devices);
    } catch (e) { /* ignore */ }
}

function renderNotifications(devices) {
    if (!elements.notifBadge || !elements.notifList) return;

    if (devices.length === 0) {
        elements.notifBadge.classList.add('hidden');
        elements.notifList.innerHTML = '';
        const empty = document.createElement('div');
        empty.className = 'notif-empty';
        empty.textContent = 'No pending devices';
        elements.notifList.appendChild(empty);
        return;
    }

    elements.notifBadge.textContent = devices.length;
    elements.notifBadge.classList.remove('hidden');

    elements.notifList.innerHTML = '';
    devices.forEach(device => {
        const item = document.createElement('div');
        item.className = 'notif-device-item';

        const info = document.createElement('div');
        info.className = 'notif-device-info';

        const ipDiv = document.createElement('div');
        ipDiv.className = 'notif-device-ip';
        ipDiv.textContent = device.ip;

        const uaDiv = document.createElement('div');
        uaDiv.className = 'notif-device-ua';
        uaDiv.textContent = parseUserAgent(device.user_agent);

        const timeDiv = document.createElement('div');
        timeDiv.className = 'notif-device-time';
        timeDiv.textContent = formatTimestamp(device.timestamp);

        info.appendChild(ipDiv);
        info.appendChild(uaDiv);
        info.appendChild(timeDiv);

        const actions = document.createElement('div');
        actions.className = 'notif-device-actions';

        const approveBtn = document.createElement('button');
        approveBtn.className = 'notif-btn notif-btn-approve';
        approveBtn.title = 'Approve';
        approveBtn.innerHTML = '<span class="material-symbols-rounded">check</span>';
        approveBtn.addEventListener('click', async (e) => {
            e.stopPropagation();
            try {
                const res = await api.approveDevice(device.id);
                if (res.success) {
                    showToast('Device approved');
                    pollPendingDevices();
                }
            } catch (err) {
                showToast('Failed to approve device', 'error');
            }
        });

        const rejectBtn = document.createElement('button');
        rejectBtn.className = 'notif-btn notif-btn-reject';
        rejectBtn.title = 'Reject';
        rejectBtn.innerHTML = '<span class="material-symbols-rounded">close</span>';
        rejectBtn.addEventListener('click', async (e) => {
            e.stopPropagation();
            try {
                const res = await api.rejectDevice(device.id);
                if (res.success) {
                    showToast('Device rejected');
                    pollPendingDevices();
                }
            } catch (err) {
                showToast('Failed to reject device', 'error');
            }
        });

        actions.appendChild(approveBtn);
        actions.appendChild(rejectBtn);
        item.appendChild(info);
        item.appendChild(actions);
        elements.notifList.appendChild(item);
    });
}

function parseUserAgent(ua) {
    if (!ua) return 'Unknown Device';
    if (ua.includes('iPhone')) return 'iPhone';
    if (ua.includes('iPad')) return 'iPad';
    if (ua.includes('Android')) return 'Android';
    if (ua.includes('Windows')) return 'Windows PC';
    if (ua.includes('Mac')) return 'macOS';
    if (ua.includes('Linux')) return 'Linux';
    return ua.substring(0, 30);
}

function formatTimestamp(ts) {
    if (!ts) return '';
    try {
        const date = new Date(ts);
        const now = new Date();
        const diffMins = Math.floor((now - date) / 60000);
        if (diffMins < 1) return 'Just now';
        if (diffMins < 60) return `${diffMins}m ago`;
        const diffHours = Math.floor(diffMins / 60);
        if (diffHours < 24) return `${diffHours}h ago`;
        return `${Math.floor(diffHours / 24)}d ago`;
    } catch {
        return '';
    }
}


// ============================================================
//  FOLDER VIEW
// ============================================================

async function initFolderView(path = '') {
    showView('folder');
    if (elements.folderError) elements.folderError.textContent = '';
    try {
        const data = await api.fetchBrowse(path);
        if (data.error) throw new Error(data.error);

        currentBrowsePath = data.current_path || path;
        if (elements.currentPathSpan) {
            elements.currentPathSpan.textContent = data.current_path || (data.is_root ? 'My Computer' : path);
        }

        if (elements.goUpBtn) {
            elements.goUpBtn.disabled = data.parent_path === null || data.parent_path === undefined;
            elements.goUpBtn.onclick = () => {
                if (data.parent_path !== null && data.parent_path !== undefined) {
                    initFolderView(data.parent_path);
                }
            };
        }

        if (elements.dirList) {
            elements.dirList.innerHTML = '';
            if (data.directories) {
                data.directories.forEach(d => {
                    const li = document.createElement('li');
                    li.textContent = d;
                    li.addEventListener('click', () => {
                        // Root entries (drives) are full paths; otherwise append
                        if (data.is_root) {
                            initFolderView(d);
                        } else {
                            initFolderView(currentBrowsePath + '/' + d);
                        }
                    });
                    elements.dirList.appendChild(li);
                });
            }
        }
    } catch (err) {
        if (elements.folderError) elements.folderError.textContent = err.message || 'Error loading directories';
    }
}


// ============================================================
//  MAIN VIEW
// ============================================================

async function initMainView() {
    showView('main');
    if (elements.undoBtn) elements.undoBtn.classList.add('hidden');

    try {
        const data = await api.fetchFiles();
        if (data.files && data.files.length > 0) {
            files = data.files;

            // Fetch categories from active target folder (not browse path)
            try {
                const catData = await api.fetchCategories();
                if (catData.categories) categories = catData.categories;
            } catch (e) {
                categories = [];
            }
            renderCategories();

            currentIndex = 0;
            loadCurrentFile();
        } else {
            showView('complete');
        }
    } catch (err) {
        console.error('Failed to load files', err);
    }
}


function renderCategories() {
    if (!elements.categoriesContainer) return;
    elements.categoriesContainer.innerHTML = '';
    const hues = [200, 340, 150, 45, 280, 10, 180, 30, 260, 320];

    categories.forEach((cat, index) => {
        const btn = document.createElement('button');
        btn.className = 'md-chip-btn';
        btn.style.setProperty('--chip-hue', hues[index % hues.length]);

        const span = document.createElement('span');
        span.textContent = cat;
        btn.appendChild(span);

        btn.addEventListener('click', () => handleMove(cat));
        elements.categoriesContainer.appendChild(btn);
    });

    // "+ Add" button
    const addBtn = document.createElement('button');
    addBtn.className = 'md-chip-btn';
    addBtn.style.opacity = '0.7';
    addBtn.style.border = '1px dashed var(--border-color)';

    const plusSpan = document.createElement('span');
    plusSpan.style.fontSize = '16px';
    plusSpan.style.marginRight = '4px';
    plusSpan.textContent = '+';

    const addLabel = document.createElement('span');
    addLabel.textContent = 'Add';

    addBtn.appendChild(plusSpan);
    addBtn.appendChild(addLabel);
    addBtn.addEventListener('click', () => {
        if (elements.addCategoryModal) {
            elements.newCategoryInput.value = '';
            elements.addCategoryModal.classList.remove('hidden');
            elements.newCategoryInput.focus();
        }
    });
    elements.categoriesContainer.appendChild(addBtn);
}


// ============================================================
//  FILE DISPLAY
// ============================================================

async function loadCurrentFile() {
    if (files.length === 0) {
        showView('complete');
        return;
    }

    if (currentIndex >= files.length) currentIndex = files.length - 1;
    else if (currentIndex < 0) currentIndex = 0;

    const filename = files[currentIndex];
    if (elements.progressText) elements.progressText.textContent = `${currentIndex + 1} / ${files.length}`;
    const pct = files.length > 1 ? (currentIndex / (files.length - 1)) * 100 : 100;
    if (elements.progressBar) elements.progressBar.style.width = `${pct}%`;

    if (elements.metaName) elements.metaName.textContent = filename;
    if (elements.metaDate) elements.metaDate.textContent = 'Loading...';
    if (elements.metaRes) elements.metaRes.textContent = '...';
    if (elements.metaDevice) elements.metaDevice.textContent = '...';
    if (elements.metaLoc) elements.metaLoc.textContent = '...';
    if (elements.metaSize) elements.metaSize.textContent = '...';

    const ext = filename.split('.').pop().toLowerCase();
    const isVideo = ['mp4', 'mov', 'mkv', 'avi', 'wmv', 'm4v', 'webm'].includes(ext);
    const badgeIcon = isVideo ? 'movie' : 'image';
    const badgeLabel = isVideo ? 'Video' : 'Image';

    if (elements.mediaWrapper) {
        // Safe DOM construction
        elements.mediaWrapper.innerHTML = '';

        const badge = document.createElement('div');
        badge.className = 'file-type-badge';
        const badgeIconEl = document.createElement('span');
        badgeIconEl.className = 'material-symbols-rounded';
        badgeIconEl.textContent = badgeIcon;
        badge.appendChild(badgeIconEl);
        badge.appendChild(document.createTextNode(badgeLabel));
        elements.mediaWrapper.appendChild(badge);

        let mediaEl;
        let bgUrl = '';

        if (isVideo) {
            const previewUrl = `/api/video-preview/${encodeURIComponent(filename)}?t=${Date.now()}`;
            mediaEl = document.createElement('video');
            mediaEl.src = previewUrl;
            mediaEl.controls = true;
            mediaEl.autoplay = true;
            mediaEl.loop = true;
            mediaEl.playsInline = true;
            bgUrl = `/api/video-frame/${encodeURIComponent(filename)}?t=${Date.now()}`;
        } else {
            const imgUrl = `/api/file/${encodeURIComponent(filename)}`;
            mediaEl = document.createElement('img');
            mediaEl.src = imgUrl;
            mediaEl.alt = filename;
            bgUrl = imgUrl;
        }

        elements.mediaWrapper.appendChild(mediaEl);

        const cinematicBg = document.getElementById('cinematic-bg');
        if (cinematicBg) cinematicBg.style.backgroundImage = `url("${bgUrl}")`;

        const positionBadge = () => {
            if (!mediaEl || !badge) return;
            badge.style.left = `${Math.max(16, mediaEl.offsetLeft + 16)}px`;
            badge.style.top = `${Math.max(16, mediaEl.offsetTop + 16)}px`;
        };

        if (isVideo) {
            mediaEl.addEventListener('loadedmetadata', positionBadge);
            mediaEl.addEventListener('playing', positionBadge, { once: true });
        } else {
            mediaEl.addEventListener('load', positionBadge);
        }
        window.addEventListener('resize', positionBadge);
        setTimeout(positionBadge, 50);
    }

    // Preload next image
    if (currentIndex < files.length - 1) {
        const nextFile = files[currentIndex + 1];
        const nextExt = nextFile.split('.').pop().toLowerCase();
        if (!['mp4', 'mov', 'mkv', 'avi', 'wmv', 'm4v', 'webm'].includes(nextExt)) {
            const preload = new Image();
            preload.src = `/api/file/${encodeURIComponent(nextFile)}`;
        }
    }

    // Fetch metadata
    try {
        const meta = await api.fetchMetadata(filename);
        if (!meta.error) {
            if (elements.metaDate) elements.metaDate.textContent = formatDateTime(meta.exifDate, meta.exifTime);
            if (elements.metaSize) elements.metaSize.textContent = meta.formattedSize || 'Unknown';
            if (elements.metaRes) elements.metaRes.textContent = meta.resolution ? `${meta.resolution.width} x ${meta.resolution.height}` : 'Unknown';
            if (elements.metaDevice) elements.metaDevice.textContent = meta.device || 'Unknown';

            if (meta.location && elements.metaLoc) {
                const lat = meta.location.lat.toFixed(5);
                const lon = meta.location.lon.toFixed(5);
                const gmapsUrl = `https://www.google.com/maps?q=${lat},${lon}`;

                // Safe DOM construction for location link
                elements.metaLoc.innerHTML = '';
                const link = document.createElement('a');
                link.href = gmapsUrl;
                link.target = '_blank';
                link.style.cssText = 'color: var(--text-primary); text-decoration: none; display: flex; align-items: center; gap: 4px; font-weight: 500;';
                link.textContent = `${lat}, ${lon} `;
                elements.metaLoc.appendChild(link);
            } else if (elements.metaLoc) {
                elements.metaLoc.textContent = meta.hasLocation ? 'Available' : 'No Location Tag';
            }
        }
    } catch (err) { /* ignore */ }
}


async function handleMove(category) {
    if (files.length === 0) return;
    const filename = files[currentIndex];
    showLoading(true);
    try {
        const data = await api.moveFile(filename, category);
        if (!data.error) {
            if (elements.undoBtn) elements.undoBtn.classList.remove('hidden');
            files.splice(currentIndex, 1);
            showToast(`Moved to ${category}`);
            loadCurrentFile();
        } else {
            showToast(data.error || 'Failed to move file', 'error');
        }
    } catch (err) {
        showToast('Network error while moving file.', 'error');
    } finally {
        showLoading(false);
    }
}

// Metadata Info Button Long Press Logic
const infoBtn = document.getElementById('meta-info-btn');
const metaCard = document.getElementById('meta-card');

if (infoBtn && metaCard) {
    const showCard = (e) => {
        if (e.cancelable) e.preventDefault();
        metaCard.classList.remove('mobile-hidden');
    };
    const hideCard = () => {
        metaCard.classList.add('mobile-hidden');
    };

    infoBtn.addEventListener('mousedown', showCard);
    infoBtn.addEventListener('touchstart', showCard, { passive: false });

    window.addEventListener('mouseup', hideCard);
    window.addEventListener('touchend', hideCard);
    infoBtn.addEventListener('mouseleave', hideCard);
    infoBtn.addEventListener('touchcancel', hideCard);
}
