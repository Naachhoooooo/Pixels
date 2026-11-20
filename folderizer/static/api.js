export async function fetchStatus() {
    const res = await fetch('/api/status');
    return res.json();
}

export async function loginUser(password) {
    const res = await fetch('/api/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ password })
    });
    return res.json();
}

export async function logoutUser() {
    return fetch('/api/logout', { method: 'POST' });
}

export async function resetApp() {
    const res = await fetch('/api/reset', { method: 'POST' });
    return res.json();
}

export async function flushCache() {
    const res = await fetch('/api/flush-cache', { method: 'POST' });
    return res.json();
}

export async function fetchBrowse(path) {
    const res = await fetch(`/api/browse?path=${encodeURIComponent(path)}`);
    return res.json();
}

export async function setTarget(path) {
    const res = await fetch('/api/set-target', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path })
    });
    return res.json();
}

export async function addCategory(category) {
    const res = await fetch('/api/categories', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ category })
    });
    return res.json();
}

export async function fetchCategories() {
    const res = await fetch('/api/categories/list');
    return res.json();
}

export async function fetchFiles() {
    const res = await fetch('/api/files');
    return res.json();
}

export async function fetchMetadata(filename) {
    const res = await fetch(`/api/metadata?filename=${encodeURIComponent(filename)}`);
    return res.json();
}

export async function moveFile(filename, category) {
    const res = await fetch('/api/move', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ filename, category })
    });
    return res.json();
}

export async function undoMove() {
    const res = await fetch('/api/undo', { method: 'POST' });
    return res.json();
}

// --- Device Approval ---

export async function fetchPendingDevices() {
    const res = await fetch('/api/devices/pending');
    return res.json();
}

export async function approveDevice(deviceId) {
    const res = await fetch('/api/devices/approve', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ device_id: deviceId })
    });
    return res.json();
}

export async function rejectDevice(deviceId) {
    const res = await fetch('/api/devices/reject', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ device_id: deviceId })
    });
    return res.json();
}
