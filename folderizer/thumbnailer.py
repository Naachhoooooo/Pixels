import os
import hashlib
import subprocess
import threading
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from PIL import Image, ImageOps

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

logger = logging.getLogger(__name__)

CACHE_DIR = Path(__file__).parent.parent / 'cache' / 'thumbnails'

_pool = ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 2), thread_name_prefix='thumb')
_inflight: set[str] = set()
_inflight_lock = threading.Lock()
_active_keys: dict[tuple[str, str], str] = {}


def _cache_key(prefix, filepath):
    """SHA-256 cache key from prefix + filepath + size + mtime_ns; prunes prior hash if file changed."""
    try:
        st = filepath.stat()
        mtime = st.st_mtime_ns
        size = st.st_size
    except Exception:
        mtime = 0
        size = 0

    path_str = str(filepath.resolve()).lower()
    hash_input = f"{prefix}_{path_str}_{size}_{mtime}".encode('utf-8')
    digest = hashlib.sha256(hash_input).hexdigest()

    # Incremental replace-on-change: unlink old hash for this (prefix, path_str) if size/mtime changed
    ext = '.mp4' if prefix == 'video' else '.jpg'
    with _inflight_lock:
        prev = _active_keys.get((prefix, path_str))
        if prev and prev != digest:
            old_file = CACHE_DIR / f"{prev}{ext}"
            try:
                if old_file.exists():
                    old_file.unlink()
            except OSError:
                pass
        _active_keys[(prefix, path_str)] = digest
    return digest


def _is_cached(cached_file: Path) -> bool:
    """Return True if cached_file exists and is non-empty."""
    return cached_file.is_file() and cached_file.stat().st_size > 0


# --- Generation functions (no Flask context needed) ---

def _generate_image_cache(filepath, cached_file):
    try:
        with Image.open(filepath) as img:
            # EXIF transpose BEFORE mode conversion to preserve orientation data
            img = ImageOps.exif_transpose(img)

            if img.mode in ('RGBA', 'P', 'LA'):
                background = Image.new('RGB', img.size, (255, 255, 255))
                if img.mode == 'P':
                    img = img.convert('RGBA')
                if img.mode in ('RGBA', 'LA'):
                    background.paste(img, mask=img.split()[-1])
                img = background
            else:
                img = img.convert('RGB')

            img.thumbnail((1920, 1920), Image.Resampling.LANCZOS)
            tmp_file = cached_file.with_name(f"{cached_file.name}.tmp.{threading.get_ident()}")
            img.save(tmp_file, 'JPEG', quality=85, optimize=True)
            os.replace(tmp_file, cached_file)
            return True
    except Exception as e:
        logger.error("Image cache generation failed for %s: %s", filepath, e)
        return False


def _generate_video_cache(filepath, cached_file):
    try:
        cmd = [
            'ffmpeg', '-y', '-i', str(filepath),
            '-t', '5',
            '-vf', 'scale=-2:720',
            '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '28',
            '-an',
            str(cached_file)
        ]
        kwargs = {}
        if os.name == 'nt':
            kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=True, **kwargs)
        return True
    except Exception as e:
        logger.error("Video cache generation failed for %s: %s", filepath, e)
        return False


def _generate_video_frame_cache(filepath, cached_file):
    try:
        tmp_file = cached_file.with_name(f"{cached_file.stem}.tmp.{threading.get_ident()}.jpg")
        cmd = [
            'ffmpeg', '-y', '-i', str(filepath),
            '-vframes', '1',
            '-vf', 'scale=-2:480',
            '-q:v', '5',
            str(tmp_file)
        ]
        kwargs = {}
        if os.name == 'nt':
            kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=True, **kwargs)
        os.replace(tmp_file, cached_file)
        return True
    except Exception as e:
        logger.error("Video frame generation failed for %s: %s", filepath, e)
        return False


# --- Parallel background worker pool with in-flight deduplication ---

def _process_thumbnail_task(filepath, is_video: bool):
    try:
        CACHE_DIR.mkdir(exist_ok=True, parents=True)
        if is_video:
            vid_hash = _cache_key("video", filepath)
            vid_file = CACHE_DIR / f"{vid_hash}.mp4"
            if not _is_cached(vid_file):
                _generate_video_cache(filepath, vid_file)
            frame_hash = _cache_key("frame", filepath)
            frame_file = CACHE_DIR / f"{frame_hash}.jpg"
            if not _is_cached(frame_file):
                _generate_video_frame_cache(filepath, frame_file)
        else:
            img_hash = _cache_key("img", filepath)
            img_file = CACHE_DIR / f"{img_hash}.jpg"
            if not _is_cached(img_file):
                _generate_image_cache(filepath, img_file)
    except Exception as e:
        logger.error("Thumbnail worker error: %s", e)
    finally:
        key = f"{'vid' if is_video else 'img'}:{str(filepath).lower()}"
        with _inflight_lock:
            _inflight.discard(key)


def queue_thumbnail(filepath, target_dir, filename, is_video):
    key = f"{'vid' if is_video else 'img'}:{str(filepath).lower()}"
    with _inflight_lock:
        if key in _inflight:
            return
        _inflight.add(key)
    _pool.submit(_process_thumbnail_task, filepath, is_video)


# --- Serving functions (require Flask request context) ---

def get_cached_image(filepath, target_dir, filename):
    from flask import send_file, send_from_directory

    CACHE_DIR.mkdir(exist_ok=True, parents=True)
    path_hash = _cache_key("img", filepath)
    cached_file = CACHE_DIR / f"{path_hash}.jpg"

    if _is_cached(cached_file):
        response = send_file(cached_file, mimetype='image/jpeg')
        response.cache_control.max_age = 31536000
        response.set_etag(path_hash)
        return response

    if _generate_image_cache(filepath, cached_file) and cached_file.exists():
        response = send_file(cached_file, mimetype='image/jpeg')
        response.cache_control.max_age = 31536000
        response.set_etag(path_hash)
        return response

    response = send_from_directory(target_dir, filename)
    response.cache_control.max_age = 86400
    return response


def get_cached_video(filepath, target_dir, filename):
    from flask import send_file, send_from_directory

    CACHE_DIR.mkdir(exist_ok=True, parents=True)
    path_hash = _cache_key("video", filepath)
    cached_file = CACHE_DIR / f"{path_hash}.mp4"

    if _is_cached(cached_file):
        response = send_file(cached_file, mimetype='video/mp4')
        response.cache_control.max_age = 31536000
        response.set_etag(path_hash)
        return response

    if _generate_video_cache(filepath, cached_file) and cached_file.exists():
        response = send_file(cached_file, mimetype='video/mp4')
        response.cache_control.max_age = 31536000
        response.set_etag(path_hash)
        return response

    response = send_from_directory(target_dir, filename)
    response.cache_control.max_age = 86400
    return response


def get_video_frame(filepath, target_dir, filename):
    from flask import send_file, send_from_directory

    CACHE_DIR.mkdir(exist_ok=True, parents=True)
    path_hash = _cache_key("frame", filepath)
    cached_file = CACHE_DIR / f"{path_hash}.jpg"

    if _is_cached(cached_file):
        response = send_file(cached_file, mimetype='image/jpeg')
        response.cache_control.max_age = 31536000
        return response

    if _generate_video_frame_cache(filepath, cached_file) and cached_file.exists():
        response = send_file(cached_file, mimetype='image/jpeg')
        response.cache_control.max_age = 31536000
        return response

    response = send_from_directory(target_dir, filename)
    return response
