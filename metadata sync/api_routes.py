import os
import json
import subprocess
import sys
import io
import logging
import mimetypes
import shutil
from flask import Blueprint, request, jsonify, send_file, Response, stream_with_context, render_template
from PIL import Image, ImageOps, UnidentifiedImageError
from send2trash import send2trash

from utils import is_valid_media_file, sw_type, sanitize_path, MAX_PATHS_PER_REQUEST, MAX_FILE_SIZE_SERVE, ALLOWED_EXIF_FIELDS, SAFE_OPEN_EXTS
from exif_service import get_exif_cmd, get_exiftool

logger = logging.getLogger(__name__)

api_bp = Blueprint('api_bp', __name__)

# Limit request payload size to 2MB to prevent memory exhaustion
MAX_REQUEST_PAYLOAD = 2 * 1024 * 1024

@api_bp.route("/")
def index():
    return render_template("index.html")

@api_bp.route("/api/test_random_folders", methods=["GET"])
def test_random_folders():
    import random
    base_dir = r"D:\RClone - Active\Personal"
    try:
        # Get top level directories
        subdirs = [os.path.join(base_dir, d) for d in os.listdir(base_dir) if os.path.isdir(os.path.join(base_dir, d))]
        valid_files = []
        
        # Try a few times to find a folder with at least 2 media files
        for _ in range(20):
            if not subdirs: break
            chosen_dir = random.choice(subdirs)
            
            # If it has subdirectories (like VVIET 2022 - 2025), pick one of those
            try:
                subsubdirs = [os.path.join(chosen_dir, d) for d in os.listdir(chosen_dir) if os.path.isdir(os.path.join(chosen_dir, d))]
                if subsubdirs:
                    chosen_dir = random.choice(subsubdirs)
                    
                files = [os.path.join(chosen_dir, f) for f in os.listdir(chosen_dir) if os.path.isfile(os.path.join(chosen_dir, f))]
                media_files = [f for f in files if f.lower().endswith(('.jpg', '.jpeg', '.png', '.mp4', '.mov', '.heic', '.webp'))]
                
                if len(media_files) >= 2:
                    valid_files = random.sample(media_files, 2)
                    break
            except PermissionError:
                continue
                
        return jsonify({"paths": valid_files})
    except Exception as e:
        return jsonify({"error": str(e)}), 500




@api_bp.route("/api/metadata", methods=["POST"])
def get_metadata():
    if not request.is_json:
        return jsonify({"error": "Unsupported Media Type"}), 415
    if (request.content_length or 0) > MAX_REQUEST_PAYLOAD:
        return jsonify({"error": "Payload too large"}), 413
    data  = request.get_json()
    if not data:
        logger.error("get_metadata failed: Invalid request body")
        return jsonify({"error": "Invalid request body"}), 400
    paths = data.get("paths", [])
    if len(paths) > MAX_PATHS_PER_REQUEST:
        logger.error(f"get_metadata failed: Too many paths requested ({len(paths)})")
        return jsonify({"error": f"Too many paths (max {MAX_PATHS_PER_REQUEST})"}), 400
    results = []
    
    valid_paths = []
    frontend_path_map = {}
    for original_path in paths:
        sanitized = sanitize_path(original_path)
        if not sanitized:
            continue
        if not is_valid_media_file(sanitized):
            results.append({"path": original_path, "error": "Invalid or unsupported media file"})
        else:
            valid_paths.append(sanitized)
            frontend_path_map[sanitized] = original_path
            
    if not valid_paths:
        return jsonify(results)

    chunk_size = 50
    path_map = {os.path.normpath(p).lower(): p for p in valid_paths}


    for i in range(0, len(valid_paths), chunk_size):
        chunk = valid_paths[i:i+chunk_size]
        try:
            cmd = [
                "-json", "-DateTimeOriginal", "-CreateDate", "-MediaCreateDate",
                "-GPSLatitude", "-GPSLatitudeRef",
                "-GPSLongitude", "-GPSLongitudeRef",
                "-Make", "-Model", "-ImageWidth", "-ImageHeight",
                "-AvgBitrate", "-XResolution", "-BitDepth", "-BitsPerSample", "-FileSize", "-Software",
                "-Duration", "-MediaDuration", "-TrackDuration", "-PlayTime"
            ] + chunk
            
            with get_exiftool() as et:
                output = et.execute(*cmd)
            
            if output.strip():
                try:
                    meta_list = json.loads(output)
                    for meta in meta_list:
                        # Strip group prefixes (e.g., EXIF:DateTimeOriginal -> DateTimeOriginal)
                        clean_meta = {}
                        for k, v in meta.items():
                            if ':' in k and k != 'SourceFile':
                                clean_meta[k.split(':', 1)[1]] = v
                            else:
                                clean_meta[k] = v
                                
                        source_file = clean_meta.get("SourceFile", "")
                        norm_source = os.path.normpath(source_file).lower()
                        sanitized_path = path_map.get(norm_source, source_file)
                        original_path = frontend_path_map.get(sanitized_path, sanitized_path)
                        
                        clean_meta["path"] = original_path
                        try:
                            clean_meta["FileSizeBytes"] = os.path.getsize(sanitized_path)
                        except OSError:
                            clean_meta["FileSizeBytes"] = 0
                        clean_meta["_swType"] = sw_type(clean_meta.get("Software", ""))
                        results.append(clean_meta)
                except (json.JSONDecodeError, TypeError) as e:
                    logger.error(f"Failed to decode ExifTool JSON: {e}")
                    
        except Exception as e:
            logger.exception(f"Unexpected error processing chunk: {e}")
            for p in chunk:
                results.append({"path": frontend_path_map.get(p, p), "error": str(e)})

    logger.info(f"get_metadata completed: successfully processed {len(valid_paths)} files.")
    return jsonify(results)

@api_bp.route("/api/metadata/sync", methods=["POST"])
def sync_metadata():
    if not request.is_json:
        return jsonify({"error": "Unsupported Media Type"}), 415
    if (request.content_length or 0) > MAX_REQUEST_PAYLOAD:
        return jsonify({"error": "Payload too large"}), 413
    data = request.get_json()
    if not data:
        logger.error("sync_metadata failed: Invalid request body")
        return jsonify({"error": "Invalid request body"}), 400
    source = sanitize_path(data.get("source", ""))
    targets = data.get("targets", [])
    fields = data.get("fields", [])
    
    if not source or not is_valid_media_file(source):
        logger.error(f"sync_metadata failed: Source file not found or invalid: {source}")
        return jsonify({"error": "Source file not found or invalid"}), 400
        
    valid_targets = []
    for t in targets:
        t = sanitize_path(t)
        if t and is_valid_media_file(t):
            try:
                if os.path.samefile(t, source):
                    continue
            except OSError:
                if t == source:
                    continue
            valid_targets.append(t)
            
    if not valid_targets:
        return jsonify({"error": "No valid target files found"}), 400
        
    valid_fields = []
    if fields:
        valid_fields = [f for f in fields if f in ALLOWED_EXIF_FIELDS]
        if not valid_fields:
            logger.error(f"sync_metadata failed: No valid fields to sync: {fields}")
            return jsonify({"error": "No valid fields to sync"}), 400
        
        
    def generate():
        chunk_size = 20
        total = len(valid_targets)
        processed = 0
        
        for i in range(0, total, chunk_size):
            chunk = valid_targets[i:i+chunk_size]
            try:
                cmd = ["-overwrite_original", "-TagsFromFile", source]
                if valid_fields:
                    for f in valid_fields:
                        cmd.append(f"-{f}")
                else:
                    cmd.append("-all:all")
                cmd.extend(chunk)
                
                with get_exiftool() as et:
                    output = et.execute(*cmd)
                
                if "0 image files updated" in output and "image files updated" in output:
                    err_msg = output.strip() or "ExifTool error"
                    logger.error(f"Sync failed for chunk: {err_msg}")
                    yield f"data: {json.dumps({'error': err_msg})}\n\n"
                    return
                
                processed += len(chunk)
                yield f"data: {json.dumps({'progress': processed, 'total': total})}\n\n"
            except Exception as e:
                logger.exception("Unexpected error during sync.")
                yield f"data: {json.dumps({'error': str(e)})}\n\n"
                return
                
        yield f"data: {json.dumps({'done': True, 'message': f'Metadata synced to {total} files.'})}\n\n"

    return Response(stream_with_context(generate()), mimetype="text/event-stream")

@api_bp.route("/api/thumbnail")
def thumbnail():
    path = sanitize_path(request.args.get("path", ""))
    if not path or not is_valid_media_file(path):
        return Response("Not found or invalid format", status=404)

    ext = os.path.splitext(path)[1].lower()

    try:
        with Image.open(path) as img:
            img = ImageOps.exif_transpose(img)
            img.thumbnail((500, 500))
            byte_io = io.BytesIO()
            if img.mode != 'RGB':
                img = img.convert('RGB')
            img.save(byte_io, "JPEG", quality=85)
            byte_io.seek(0)
            return send_file(byte_io, mimetype="image/jpeg", max_age=0)
    except UnidentifiedImageError:
        pass
    except Exception as e:
        logger.warning(f"Failed to generate thumbnail for {path} using PIL: {e}")

    mime_type, _ = mimetypes.guess_type(path)
    if not mime_type:
        ext_map = {".mov": "video/mp4", ".mp4": "video/mp4", ".webm": "video/webm", ".webp": "image/webp"}
        mime_type = ext_map.get(ext, "application/octet-stream")

    ALLOWED_MIME_TYPES = {
        "image/jpeg", "image/png", "image/gif", "image/webp", "image/tiff", "image/bmp",
        "video/mp4", "video/webm", "video/x-m4v", "video/quicktime", "video/x-matroska", "video/x-msvideo"
    }

    if mime_type not in ALLOWED_MIME_TYPES:
        return Response("Not a renderable media file", status=415)

    try:
        file_size = os.path.getsize(path)
        if file_size > MAX_FILE_SIZE_SERVE:
            logger.warning(f"thumbnail failed: File too large to serve directly ({path})")
            return Response("File too large to serve directly", status=413)
    except OSError:
        logger.error(f"thumbnail failed: Cannot read file size ({path})")
        return Response("Cannot read file", status=500)

    logger.info(f"thumbnail completed: successfully served {path}")
    return send_file(path, mimetype=mime_type, conditional=True, max_age=0)

@api_bp.route("/api/open")
def open_file():
    path = sanitize_path(request.args.get("path", ""))
    if not path or not os.path.isfile(path):
        return jsonify({"error": "File not found"}), 404
    
    ext = os.path.splitext(path)[1].lower()
    if ext not in SAFE_OPEN_EXTS:
        return jsonify({"error": "File type not allowed for opening"}), 400
    
    try:
        if sys.platform == "win32":
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
        logger.info(f"open_file completed: successfully opened {path} on host OS.")
        return jsonify({"ok": True})
    except Exception as e:
        logger.exception(f"Error opening file {path}")
        return jsonify({"error": str(e)}), 500

@api_bp.route("/api/properties")
def show_properties():
    path = sanitize_path(request.args.get("path", ""))
    if not path or not os.path.isfile(path):
        return jsonify({"error": "File not found"}), 404
        
    if sys.platform != "win32":
        return jsonify({"error": "Properties dialog only supported on Windows"}), 400
        
    try:
        import ctypes
        import ctypes.wintypes
        
        SEE_MASK_INVOKEIDLIST = 12
        
        class SHELLEXECUTEINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", ctypes.wintypes.DWORD),
                ("fMask", ctypes.c_ulong),
                ("hwnd", ctypes.wintypes.HWND),
                ("lpVerb", ctypes.c_wchar_p),
                ("lpFile", ctypes.c_wchar_p),
                ("lpParameters", ctypes.c_wchar_p),
                ("lpDirectory", ctypes.c_wchar_p),
                ("nShow", ctypes.c_int),
                ("hInstApp", ctypes.wintypes.HINSTANCE),
                ("lpIDList", ctypes.c_void_p),
                ("lpClass", ctypes.c_wchar_p),
                ("hkeyClass", ctypes.wintypes.HKEY),
                ("dwHotKey", ctypes.wintypes.DWORD),
                ("hIconOrMonitor", ctypes.wintypes.HANDLE),
                ("hProcess", ctypes.wintypes.HANDLE)
            ]
            
        info = SHELLEXECUTEINFO()
        info.cbSize = ctypes.sizeof(info)
        info.fMask = SEE_MASK_INVOKEIDLIST
        info.lpVerb = "properties"
        info.lpFile = path
        info.nShow = 5
        
        ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info))
        return jsonify({"ok": True})
    except Exception as e:
        logger.exception(f"Error opening properties for {path}")
        return jsonify({"error": str(e)}), 500

@api_bp.route("/api/metadata/promote_date", methods=["POST"])
def promote_date():
    if not request.is_json:
        return jsonify({"error": "Unsupported Media Type"}), 415
    data = request.get_json()
    path = sanitize_path(data.get("path"))
    fallback_field = data.get("fallback_field")

    if not path or not is_valid_media_file(path):
        return jsonify({"error": "Invalid file path"}), 400
    if fallback_field not in ["CreateDate", "MediaCreateDate"]:
        return jsonify({"error": "Invalid fallback field"}), 400
    
    cmd = [
        "-overwrite_original",
        f"-DateTimeOriginal<{fallback_field}",
        path
    ]
    
    try:
        with get_exiftool() as et:
            output = et.execute(*cmd)
        
        if "0 image files updated" in output:
            err_msg = output.strip() or "ExifTool error"
            logger.error(f"Promote date failed for {path}: {err_msg}")
            return jsonify({"error": err_msg}), 500
            
        logger.info(f"Successfully promoted date for {path}")
        return jsonify({"success": True, "message": "Date promoted successfully"})
    except Exception as e:
        logger.exception("Unexpected error during date promotion.")
        return jsonify({"error": str(e)}), 500

@api_bp.route("/api/metadata/edit_date", methods=["POST"])
def edit_date():
    if not request.is_json:
        return jsonify({"error": "Unsupported Media Type"}), 415
    data = request.get_json()
    path = sanitize_path(data.get("path"))
    new_date = data.get("date")

    if not path or not is_valid_media_file(path):
        return jsonify({"error": "Invalid file path"}), 400
    if not new_date:
        return jsonify({"error": "No date provided"}), 400
    if new_date.strip().startswith("-"):
        return jsonify({"error": "Invalid date format: cannot start with '-'"}), 400
    
    # Update all standard creation date fields for maximum compatibility
    cmd = [
        "-overwrite_original",
        f"-DateTimeOriginal={new_date}",
        f"-CreateDate={new_date}",
        f"-MediaCreateDate={new_date}",
        path
    ]
    
    try:
        with get_exiftool() as et:
            output = et.execute(*cmd)
        
        if "0 image files updated" in output:
            err_msg = output.strip() or "ExifTool error"
            logger.error(f"Edit date failed for {path}: {err_msg}")
            return jsonify({"error": err_msg}), 500
            
        logger.info(f"Successfully edited date for {path}")
        return jsonify({"success": True, "message": "Date updated successfully"})
    except Exception as e:
        logger.exception("Unexpected error during date edit.")
        return jsonify({"error": str(e)}), 500

@api_bp.route('/api/file/replace', methods=['POST'])
def replace_files():
    if not request.is_json:
        return jsonify({"error": "Unsupported Media Type"}), 415
    if (request.content_length or 0) > MAX_REQUEST_PAYLOAD:
        return jsonify({"error": "Payload too large"}), 413
    data = request.json
    if not data:
        return jsonify({"error": "Invalid request body"}), 400
    source = sanitize_path(data.get('source', ''))
    raw_targets = [sanitize_path(t) for t in data.get('targets', [])]
    raw_targets = [t for t in raw_targets if t]

    if not source or not os.path.isfile(source):
        logger.error(f"replace_files failed: Invalid source file ({source})")
        return jsonify({"error": "Invalid source file"}), 400
    if not raw_targets:
        logger.error("replace_files failed: No targets specified")
        return jsonify({"error": "No targets specified"}), 400

    invalid_targets = [t for t in raw_targets if not os.path.isfile(t)]
    if invalid_targets:
        return jsonify({"error": f"{len(invalid_targets)} target(s) not found"}), 400

    targets = []
    norm_source = os.path.normpath(source).lower()
    for t in raw_targets:
        try:
            if os.path.samefile(t, source):
                continue
        except OSError:
            if os.path.normpath(t).lower() == norm_source:
                continue
        targets.append(t)

    if not targets:
        return jsonify({"error": "No valid targets after filtering (source cannot be a target)"}), 400

    def generate():
        success_count = 0
        errors = []
        total = len(targets)
        
        for i, target in enumerate(targets):
            try:
                if not os.path.isfile(target):
                    raise FileNotFoundError(f"Target file disappeared: {target}")
                    
                target_old = target + ".old"
                
                # Step 1: Rename target to target_old (atomic move)
                try:
                    if os.path.exists(target_old):
                        os.remove(target_old)
                    os.rename(target, target_old)
                except Exception as rename_err:
                    err_msg = f"Skipped {target}: failed to rename original ({rename_err})"
                    errors.append(err_msg)
                    logger.warning(err_msg)
                    yield f"data: {json.dumps({'progress': success_count, 'total': total, 'current_error': err_msg})}\n\n"
                    continue
                    
                # Step 2: Copy source to target and preserve permissions
                try:
                    shutil.copy2(source, target)
                    try:
                        shutil.copystat(source, target)
                    except Exception as stat_err:
                        logger.warning(f"Failed to copy stats for {target}: {stat_err}")
                except Exception as copy_err:
                    err_msg = f"Failed to copy to {target}, rolling back... ({copy_err})"
                    errors.append(err_msg)
                    logger.warning(err_msg)
                    try:
                        os.rename(target_old, target)
                    except Exception as rollback_err:
                        logger.error(f"Rollback failed for {target}: {rollback_err}")
                        errors.append(f"Rollback failed for {target}: {rollback_err}")
                    yield f"data: {json.dumps({'progress': success_count, 'total': total, 'current_error': err_msg})}\n\n"
                    continue
                    
                # Step 3: Safely trash the original target (.old)
                try:
                    send2trash(target_old)
                except Exception as trash_err:
                    logger.warning(f"Replaced {target}, but failed to trash old version: {trash_err}")
                    # Not appending to errors since the replacement itself succeeded
                
                success_count += 1
                logger.info(f"Replaced {target} with {source}")
                yield f"data: {json.dumps({'progress': success_count, 'total': total})}\n\n"
            except Exception as e:
                logger.error(f"Failed to process {target}: {str(e)}")
                err_msg = f"Failed to process {target}: {str(e)}"
                errors.append(err_msg)
                yield f"data: {json.dumps({'progress': success_count, 'total': total, 'current_error': err_msg})}\n\n"

        if errors and success_count == 0:
            logger.error(f"replace_files failed entirely for {len(targets)} targets.")
            yield f"data: {json.dumps({'error': 'Failed to replace any files', 'details': errors})}\n\n"
            return

        if success_count == len(targets):
            try:
                send2trash(source)
            except Exception as trash_err:
                logger.warning(f"Failed to send source {source} to trash: {trash_err}")
                errors.append(f"Targets replaced, but failed to delete source: {trash_err}")
        else:
            errors.append(f"Source file kept because {len(targets) - success_count} target(s) failed to replace.")

        logger.info(f"replace_files completed: successfully replaced {success_count} files using source {source}.")
        yield f"data: {json.dumps({'done': True, 'message': f'Successfully replaced {success_count} files.', 'success_count': success_count, 'errors': errors})}\n\n"

    return Response(stream_with_context(generate()), mimetype="text/event-stream")
