import json
import os
import threading
from pathlib import Path
from datetime import datetime

_STATE_DIR = Path(__file__).parent
STATE_FILE = str(_STATE_DIR / "state.json")

_lock = threading.Lock()
_cache = None
_cache_mtime = 0.0

_DEFAULT_STATE = {
    "active_folder": None,
    "recent_folders": [],
    "last_action": None,
    "pending_devices": [],
    "approved_devices": []
}


def load_state():
    global _cache, _cache_mtime
    try:
        mtime = os.path.getmtime(STATE_FILE) if os.path.exists(STATE_FILE) else 0.0
    except OSError:
        mtime = 0.0

    if _cache is not None and mtime == _cache_mtime:
        return _cache.copy()

    if not os.path.exists(STATE_FILE):
        _cache = _DEFAULT_STATE.copy()
        _cache_mtime = 0.0
        return _cache.copy()

    try:
        with open(STATE_FILE, "r") as f:
            state = json.load(f)
        # Migrate: ensure new keys exist for schema evolution
        for key, default in _DEFAULT_STATE.items():
            if key not in state:
                state[key] = default if not isinstance(default, (list, dict)) else type(default)()
        _cache = state
        _cache_mtime = mtime
        return state.copy()
    except Exception:
        _cache = _DEFAULT_STATE.copy()
        _cache_mtime = 0.0
        return _cache.copy()


def save_state(state):
    global _cache, _cache_mtime
    tmp_file = f"{STATE_FILE}.tmp"
    with open(tmp_file, "w") as f:
        json.dump(state, f, indent=4)
    os.replace(tmp_file, STATE_FILE)
    _cache = state.copy()
    try:
        _cache_mtime = os.path.getmtime(STATE_FILE)
    except OSError:
        _cache_mtime = 0.0


def set_active_folder(folder_path):
    with _lock:
        state = load_state()
        state["active_folder"] = folder_path

        if folder_path in state["recent_folders"]:
            state["recent_folders"].remove(folder_path)
        state["recent_folders"].insert(0, folder_path)
        state["recent_folders"] = state["recent_folders"][:5]

        save_state(state)


def get_active_folder():
    with _lock:
        return load_state().get("active_folder")


def get_recent_folders():
    with _lock:
        return load_state().get("recent_folders", [])


def clear_active_folder():
    with _lock:
        state = load_state()
        state["active_folder"] = None
        save_state(state)


def set_last_move(original_src, current_dest, folder):
    with _lock:
        state = load_state()
        state["last_action"] = {
            "type": "move",
            "original_src": original_src,
            "current_dest": current_dest,
            "folder": folder
        }
        save_state(state)


def get_last_action():
    with _lock:
        return load_state().get("last_action")


def pop_last_action():
    with _lock:
        state = load_state()
        action = state.get("last_action")
        if action:
            state["last_action"] = None
            save_state(state)
        return action


# --- Device Approval ---

def add_pending_device(device_id, ip, user_agent):
    with _lock:
        state = load_state()
        pending = state.get("pending_devices", [])
        if any(d["id"] == device_id for d in pending):
            return
        if device_id in state.get("approved_devices", []):
            return
        pending.append({
            "id": device_id,
            "ip": ip,
            "user_agent": user_agent[:100],
            "timestamp": datetime.now().isoformat()
        })
        state["pending_devices"] = pending
        save_state(state)


def get_pending_devices():
    with _lock:
        return load_state().get("pending_devices", [])


def approve_device(device_id):
    with _lock:
        state = load_state()
        pending = state.get("pending_devices", [])
        approved = state.get("approved_devices", [])
        state["pending_devices"] = [d for d in pending if d["id"] != device_id]
        if device_id not in approved:
            approved.append(device_id)
        state["approved_devices"] = approved
        save_state(state)
        return True


def reject_device(device_id):
    with _lock:
        state = load_state()
        state["pending_devices"] = [d for d in state.get("pending_devices", []) if d["id"] != device_id]
        state["approved_devices"] = [d for d in state.get("approved_devices", []) if d != device_id]
        save_state(state)
        return True


def is_device_approved(device_id):
    with _lock:
        return device_id in load_state().get("approved_devices", [])


def is_device_pending(device_id):
    with _lock:
        return any(d["id"] == device_id for d in load_state().get("pending_devices", []))
