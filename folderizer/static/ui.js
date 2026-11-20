export const elements = {
    themeToggleBtn: document.getElementById('theme-toggle'),
    themeIcon: document.getElementById('theme-icon'),
    logoutBtn: document.getElementById('logout-btn'),
    resetBtn: document.getElementById('reset-btn'),
    flushCacheBtn: document.getElementById('flush-cache-btn'),
    prevBtn: document.getElementById('prev-btn'),
    nextBtn: document.getElementById('next-btn'),
    views: {
        login: document.getElementById('login-view'),
        folder: document.getElementById('folder-view'),
        main: document.getElementById('main-view'),
        complete: document.getElementById('complete-view'),
        pending: document.getElementById('pending-view')
    },
    loginForm: document.getElementById('login-form'),
    loginError: document.getElementById('login-error'),
    dirList: document.getElementById('directory-list'),
    currentPathSpan: document.getElementById('current-path'),
    goUpBtn: document.getElementById('go-up-btn'),
    setTargetBtn: document.getElementById('set-target-btn'),
    folderError: document.getElementById('folder-error'),
    mediaWrapper: document.getElementById('media-wrapper'),
    metaName: document.getElementById('meta-name'),
    metaDate: document.getElementById('meta-date'),
    metaRes: document.getElementById('meta-res'),
    metaDevice: document.getElementById('meta-device'),
    metaLoc: document.getElementById('meta-loc'),
    categoriesContainer: document.getElementById('categories-container'),
    undoBtn: document.getElementById('undo-btn'),
    progressText: document.getElementById('progress-text'),
    restartBtn: document.getElementById('restart-btn'),
    metaSize: document.getElementById('meta-size'),
    progressBar: document.getElementById('progress-bar'),
    progressBarContainer: document.getElementById('progress-bar-container'),
    toastContainer: document.getElementById('toast-container'),
    loadingOverlay: document.getElementById('loading-overlay'),
    addCategoryModal: document.getElementById('add-category-modal'),
    addCategoryForm: document.getElementById('add-category-form'),
    newCategoryInput: document.getElementById('new-category-input'),
    cancelCategoryBtn: document.getElementById('cancel-category-btn'),
    addCategoryBackdrop: document.getElementById('add-category-backdrop'),
    // Device approval
    notifBell: document.getElementById('notif-bell'),
    notifBadge: document.getElementById('notif-badge'),
    notifDropdown: document.getElementById('notif-dropdown'),
    notifList: document.getElementById('notif-list')
};

export function showToast(message, type = 'success') {
    if (!elements.toastContainer) return;
    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;
    const icon = type === 'error' ? 'error' : 'check_circle';

    // Safe DOM construction — no innerHTML with user data
    const iconSpan = document.createElement('span');
    iconSpan.className = 'material-symbols-rounded';
    iconSpan.textContent = icon;

    const msgSpan = document.createElement('span');
    msgSpan.textContent = message;

    toast.appendChild(iconSpan);
    toast.appendChild(msgSpan);
    elements.toastContainer.appendChild(toast);

    setTimeout(() => {
        toast.classList.add('toast-fadeOut');
        setTimeout(() => toast.remove(), 300);
    }, 3000);
}

export function showLoading(show) {
    if (!elements.loadingOverlay) return;
    if (show) elements.loadingOverlay.classList.remove('hidden');
    else elements.loadingOverlay.classList.add('hidden');
}

export function showView(viewName) {
    Object.values(elements.views).forEach(v => {
        if (v) v.classList.add('hidden');
    });
    if (elements.views[viewName]) {
        elements.views[viewName].classList.remove('hidden');
    }
    if (elements.progressBarContainer) {
        if (viewName === 'main') {
            elements.progressBarContainer.classList.remove('hidden');
        } else {
            elements.progressBarContainer.classList.add('hidden');
        }
    }
}

export function formatDateTime(dateStr, timeStr) {
    if (!dateStr) return 'Unknown';
    const months = ["January", "February", "March", "April", "May", "June",
                    "July", "August", "September", "October", "November", "December"];
    try {
        const [year, month, day] = dateStr.split('-');
        const monthName = months[parseInt(month) - 1];
        const formattedDate = `${parseInt(day)} ${monthName} ${year}`;
        if (timeStr) {
            let [hours, minutes] = timeStr.split(':');
            hours = parseInt(hours);
            const ampm = hours >= 12 ? 'PM' : 'AM';
            hours = hours % 12;
            hours = hours ? hours : 12;
            return `${formattedDate} ${hours}:${minutes} ${ampm}`;
        }
        return formattedDate;
    } catch (e) {
        return `${dateStr} ${timeStr || ''}`.trim();
    }
}
