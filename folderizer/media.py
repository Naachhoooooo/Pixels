from flask import Blueprint, jsonify
from pathlib import Path
import state_manager
from auth import login_required
import thumbnailer
import shutil

media_bp = Blueprint('media', __name__)

@media_bp.route('/api/file/<filename>', methods=['GET'])
@login_required
def serve_file(filename):
    target_dir = state_manager.get_active_folder()
    if not target_dir:
        return jsonify({"error": "Target directory not set"}), 400
        
    try:
        target_path = Path(target_dir).resolve()
        filepath = (target_path / filename).resolve()
        filepath.relative_to(target_path)
    except ValueError:
        return jsonify({"error": "Path traversal detected"}), 403
        
    IMAGE_EXTS = {'.jpg', '.jpeg', '.png', '.webp', '.heic', '.bmp'}
    if filepath.suffix.lower() in IMAGE_EXTS:
        return thumbnailer.get_cached_image(filepath, target_dir, filename)
            
    from flask import send_from_directory
    response = send_from_directory(target_dir, filename)
    response.cache_control.max_age = 86400
    return response

@media_bp.route('/api/video-preview/<filename>', methods=['GET'])
@login_required
def serve_video_preview(filename):
    target_dir = state_manager.get_active_folder()
    if not target_dir:
        return jsonify({"error": "Target directory not set"}), 400
        
    try:
        target_path = Path(target_dir).resolve()
        filepath = (target_path / filename).resolve()
        filepath.relative_to(target_path)
    except ValueError:
        return jsonify({"error": "Path traversal detected"}), 403
        
    return thumbnailer.get_cached_video(filepath, target_dir, filename)

@media_bp.route('/api/video-frame/<filename>', methods=['GET'])
@login_required
def serve_video_frame(filename):
    target_dir = state_manager.get_active_folder()
    if not target_dir:
        return jsonify({"error": "Target directory not set"}), 400
        
    try:
        target_path = Path(target_dir).resolve()
        filepath = (target_path / filename).resolve()
        filepath.relative_to(target_path)
    except ValueError:
        return jsonify({"error": "Path traversal detected"}), 403
        
    return thumbnailer.get_video_frame(filepath, target_dir, filename)

@media_bp.route('/api/flush-cache', methods=['POST'])
@login_required
def flush_cache():
    if thumbnailer.CACHE_DIR.exists():
        try:
            for item in thumbnailer.CACHE_DIR.iterdir():
                if item.is_file() and (item.suffix.lower() == '.mp4' or '.tmp.' in item.name):
                    item.unlink(missing_ok=True)
            return jsonify({"success": True})
        except Exception as e:
            return jsonify({"error": str(e)}), 500
    return jsonify({"success": True})
