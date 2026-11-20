from flask import Blueprint, request, jsonify, session, make_response
import os
import hmac
import uuid
import time
import logging
from functools import wraps
import state_manager

logger = logging.getLogger(__name__)

auth_bp = Blueprint('auth', __name__)

_APP_DIR = os.path.dirname(__file__)

# In-memory rate limiting
_login_attempts = {}
MAX_LOGIN_ATTEMPTS = 10
LOCKOUT_SECONDS = 300


def _is_local_request():
    return request.remote_addr in ('127.0.0.1', '::1', '::ffff:127.0.0.1')


def _get_device_id():
    device_id = request.cookies.get('device_id')
    if not device_id:
        device_id = str(uuid.uuid4())
    return device_id


def _verify_password(password):
    """Constant-time password comparison from .env file."""
    env_path = os.path.join(_APP_DIR, '.env')
    if os.path.exists(env_path):
        with open(env_path, 'r', encoding='utf-8') as f:
            for line in f:
                if line.startswith('PASSWORD='):
                    env_pass = line.split('=', 1)[1].strip().strip("'\"")
                    if env_pass:
                        return hmac.compare_digest(password, env_pass)
    return False


def _check_rate_limit(ip):
    now = time.time()
    if ip in _login_attempts:
        count, last_time = _login_attempts[ip]
        if now - last_time > LOCKOUT_SECONDS:
            _login_attempts[ip] = (0, now)
            return True
        if count >= MAX_LOGIN_ATTEMPTS:
            return False
    return True


def _record_login_attempt(ip, success):
    now = time.time()
    if success:
        _login_attempts.pop(ip, None)
    else:
        count = _login_attempts.get(ip, (0, now))[0]
        _login_attempts[ip] = (count + 1, now)


def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('authenticated'):
            return jsonify({"error": "Unauthorized"}), 401

        # Local requests bypass device approval
        if _is_local_request():
            return f(*args, **kwargs)

        # Non-local: must be approved
        device_id = _get_device_id()
        if not state_manager.is_device_approved(device_id):
            return jsonify({"error": "Device not approved", "pending": True}), 403

        return f(*args, **kwargs)
    return decorated_function


@auth_bp.route('/api/login', methods=['POST'])
def login():
    if not request.is_json:
        return jsonify({"error": "Invalid content type"}), 400

    ip = request.remote_addr
    if not _check_rate_limit(ip):
        return jsonify({"error": "Too many attempts. Try again later."}), 429

    password = request.json.get('password', '')
    device_id = _get_device_id()

    if _verify_password(password):
        _record_login_attempt(ip, True)
        session['authenticated'] = True
        session.permanent = True

        is_local = _is_local_request()

        if is_local:
            response = make_response(jsonify({"success": True, "approved": True}))
        else:
            if state_manager.is_device_approved(device_id):
                response = make_response(jsonify({"success": True, "approved": True}))
            else:
                user_agent = request.headers.get('User-Agent', 'Unknown')
                state_manager.add_pending_device(device_id, ip, user_agent)
                response = make_response(jsonify({
                    "success": True, "approved": False, "pending": True
                }))

        response.set_cookie('device_id', device_id,
                            max_age=86400 * 365, httponly=True, samesite='Lax')
        return response

    _record_login_attempt(ip, False)
    return jsonify({"error": "Invalid password"}), 401


@auth_bp.route('/api/logout', methods=['POST'])
def logout():
    session.pop('authenticated', None)
    return jsonify({"success": True})


@auth_bp.route('/api/status', methods=['GET'])
def status():
    is_auth = session.get('authenticated', False)
    has_target = bool(state_manager.get_active_folder())
    is_local = _is_local_request()
    device_id = _get_device_id()

    # Auto-auth for localhost only (not LAN IP)
    if not is_auth and is_local:
        is_auth = True
        session['authenticated'] = True
        session.permanent = True

    approved = True
    pending = False
    if is_auth and not is_local:
        approved = state_manager.is_device_approved(device_id)
        pending = state_manager.is_device_pending(device_id)

    active_folder = state_manager.get_active_folder()

    response_data = {
        "authenticated": is_auth,
        "hasTarget": has_target,
        "isLocal": is_local,
        "approved": approved if is_auth else False,
        "pending": pending if is_auth else False,
        "activeFolder": active_folder
    }

    response = make_response(jsonify(response_data))
    response.set_cookie('device_id', device_id,
                        max_age=86400 * 365, httponly=True, samesite='Lax')
    return response


# --- Device Approval Endpoints (admin/local only) ---

@auth_bp.route('/api/devices/pending', methods=['GET'])
def get_pending_devices():
    if not session.get('authenticated'):
        return jsonify({"error": "Unauthorized"}), 401
    if not _is_local_request():
        return jsonify({"error": "Admin only"}), 403

    devices = state_manager.get_pending_devices()
    return jsonify({"devices": devices})


@auth_bp.route('/api/devices/approve', methods=['POST'])
def approve_device():
    if not session.get('authenticated'):
        return jsonify({"error": "Unauthorized"}), 401
    if not _is_local_request():
        return jsonify({"error": "Admin only"}), 403
    if not request.is_json:
        return jsonify({"error": "Invalid content type"}), 400

    device_id = request.json.get('device_id')
    if not device_id:
        return jsonify({"error": "Device ID required"}), 400

    state_manager.approve_device(device_id)
    return jsonify({"success": True})


@auth_bp.route('/api/devices/reject', methods=['POST'])
def reject_device():
    if not session.get('authenticated'):
        return jsonify({"error": "Unauthorized"}), 401
    if not _is_local_request():
        return jsonify({"error": "Admin only"}), 403
    if not request.is_json:
        return jsonify({"error": "Invalid content type"}), 400

    device_id = request.json.get('device_id')
    if not device_id:
        return jsonify({"error": "Device ID required"}), 400

    state_manager.reject_device(device_id)
    return jsonify({"success": True})
