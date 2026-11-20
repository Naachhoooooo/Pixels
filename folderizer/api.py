from flask import Blueprint, request, jsonify
from pathlib import Path
import logging
import state_manager
from auth import login_required
import scanner
import mover

logger = logging.getLogger(__name__)

api_bp = Blueprint('api', __name__)


def _validate_json():
    if not request.is_json:
        return jsonify({"error": "Invalid content type"}), 400
    return None


@api_bp.route('/api/categories', methods=['POST'])
@login_required
def add_category():
    err = _validate_json()
    if err:
        return err

    category = request.json.get('category')
    if not category:
        return jsonify({"error": "Category name required"}), 400

    target_dir = state_manager.get_active_folder()
    if not target_dir:
        return jsonify({"error": "No target directory set"}), 400

    try:
        new_dir = Path(target_dir) / category
        new_dir.mkdir(parents=True, exist_ok=True)
        cats = _get_categories(target_dir)
        return jsonify({"success": True, "categories": cats})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@api_bp.route('/api/categories/list', methods=['GET'])
@login_required
def list_categories():
    """Return subdirectories of the active target folder as categories."""
    target_dir = state_manager.get_active_folder()
    if not target_dir:
        return jsonify({"error": "No target directory set"}), 400
    cats = _get_categories(target_dir)
    return jsonify({"categories": cats})


def _get_categories(target_dir):
    path = Path(target_dir)
    cats = set()
    if path.exists():
        try:
            for p in path.iterdir():
                if p.is_dir() and not p.name.startswith('.') and not p.name.startswith('$'):
                    cats.add(p.name)
        except Exception:
            pass
            
    # Add defaults from .env
    env_path = Path(__file__).parent / '.env'
    if env_path.exists():
        try:
            with open(env_path, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line.startswith('CATEGORIES='):
                        val = line.split('=', 1)[1].strip().strip("'\"")
                        if val:
                            defaults = [c.strip() for c in val.split(',')]
                            cats.update(c for c in defaults if c)
        except Exception:
            pass
            
    return sorted(list(cats))


@api_bp.route('/api/browse', methods=['GET'])
@login_required
def browse():
    path = request.args.get('path', '')
    return jsonify(scanner.list_directories(path))


@api_bp.route('/api/set-target', methods=['POST'])
@login_required
def set_target():
    err = _validate_json()
    if err:
        return err

    path = request.json.get('path')
    if not path:
        return jsonify({"error": "Path required"}), 400

    resolved = Path(path).resolve()
    if not resolved.exists() or not resolved.is_dir():
        return jsonify({"error": "Invalid path"}), 400

    state_manager.set_active_folder(str(resolved))
    return jsonify({"success": True})


@api_bp.route('/api/files', methods=['GET'])
@login_required
def get_files():
    target_dir = state_manager.get_active_folder()
    if not target_dir:
        return jsonify({"error": "Target directory not set"}), 400

    files = scanner.get_media_files(target_dir)

    import thumbnailer
    IMAGE_EXTS = {'.jpg', '.jpeg', '.png', '.webp', '.heic', '.bmp'}
    VIDEO_EXTS = {'.mp4', '.mov', '.mkv', '.avi', '.wmv', '.m4v', '.webm'}

    for f in files:
        filepath = Path(target_dir) / f
        ext = filepath.suffix.lower()
        if ext in IMAGE_EXTS:
            thumbnailer.queue_thumbnail(filepath, target_dir, f, False)
        elif ext in VIDEO_EXTS:
            thumbnailer.queue_thumbnail(filepath, target_dir, f, True)

    return jsonify({"files": files})


@api_bp.route('/api/metadata', methods=['GET'])
@login_required
def get_metadata():
    filename = request.args.get('filename')
    target_dir = state_manager.get_active_folder()
    if not target_dir or not filename:
        return jsonify({"error": "Missing parameters"}), 400

    try:
        target_path = Path(target_dir).resolve()
        filepath = (target_path / filename).resolve()
        filepath.relative_to(target_path)
    except ValueError:
        return jsonify({"error": "Path traversal detected"}), 403

    meta = scanner.extract_metadata(filepath)
    if meta:
        size_bytes = meta.get('sizeBytes', 0)
        if size_bytes >= 1024 * 1024 * 1024:
            meta['formattedSize'] = f"{size_bytes / (1024 * 1024 * 1024):.2f} GB"
        elif size_bytes >= 1024 * 1024:
            meta['formattedSize'] = f"{size_bytes / (1024 * 1024):.2f} MB"
        elif size_bytes >= 1024:
            meta['formattedSize'] = f"{size_bytes / 1024:.2f} KB"
        else:
            meta['formattedSize'] = f"{size_bytes} Bytes"
        return jsonify(meta)
    return jsonify({"error": "Could not read metadata"}), 404


@api_bp.route('/api/move', methods=['POST'])
@login_required
def move_file():
    err = _validate_json()
    if err:
        return err

    data = request.json
    filename = data.get('filename')
    category = data.get('category')
    target_dir = state_manager.get_active_folder()
    if not all([filename, category, target_dir]):
        return jsonify({"error": "Missing parameters"}), 400

    try:
        target_path = Path(target_dir).resolve()
        src_path = (target_path / filename).resolve()
        dest_dir = (target_path / category).resolve()
        src_path.relative_to(target_path)
        dest_dir.relative_to(target_path)
    except ValueError:
        return jsonify({"error": "Path traversal detected"}), 403

    result = mover.safe_move(src_path, dest_dir, filename)
    if result['success']:
        state_manager.set_last_move(str(src_path), result['moved_to'], target_dir)
    return jsonify(result)


@api_bp.route('/api/undo', methods=['POST'])
@login_required
def undo():
    action = state_manager.get_last_action()
    if not action:
        return jsonify({"error": "No action to undo"}), 400

    if action["type"] == "move":
        res = mover.undo_move(action['original_src'], action['current_dest'])
        if res['success']:
            state_manager.pop_last_action()
            return jsonify(res)
        return jsonify(res), 500
    return jsonify({"error": "Unknown action type"}), 400


@api_bp.route('/api/reset', methods=['POST'])
@login_required
def reset():
    state_manager.clear_active_folder()
    return jsonify({"success": True})
