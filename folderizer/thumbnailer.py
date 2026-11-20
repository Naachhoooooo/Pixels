import os
import hashlib
import subprocess
import queue
import threading
import logging
from pathlib import Path
from PIL import Image, ImageOps

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

logger = logging.getLogger(__name__)

CACHE_DIR = Path(__file__).parent.parent / 'cache' / 'folderizer'

_thumb_queue = queue.Queue()


def _cache_key(prefix, filepath):
    """SHA-256 cache key from prefix + filepath + size + mtime_ns."""
    try:
        st = filepath.stat()
        mtime = st.st_mtime_ns
        size = st.st_size
    except Exception:
        mtime = 0
        size = 0
    
    # Normalize path to lowercase absolute string to ensure cache hits 
    # between the anomaly engine and folderizer UI.
    path_str = str(filepath.resolve()).lower()
    hash_input = f"{prefix}_{path_str}_{size}_{mtime}".encode('utf-8')
    return hashlib.sha256(hash_input).hexdigest()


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
            img.save(cached_file, 'JPEG', quality=85, optimize=True)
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
        cmd = [
            'ffmpeg', '-y', '-i', str(filepath),
            '-vframes', '1',
            '-vf', 'scale=-2:480',
            '-q:v', '5',
            str(cached_file)
        ]
        kwargs = {}
        if os.name == 'nt':
            kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=True, **kwargs)
        return True
    except Exception as e:
        logger.error("Video frame generation failed for %s: %s", filepath, e)
        return False


# --- Background worker (generates cache files only, no Flask context) ---

def _thumb_worker():
    while True:
        try:
            filepath, target_dir, filename, is_video = _thumb_queue.get()
            CACHE_DIR.mkdir(exist_ok=True, parents=True)

            if is_video:
                vid_hash = _cache_key("video", filepath)
                vid_file = CACHE_DIR / f"{vid_hash}.mp4"
                if not vid_file.exists():
                    _generate_video_cache(filepath, vid_file)
                frame_hash = _cache_key("frame", filepath)
                frame_file = CACHE_DIR / f"{frame_hash}.jpg"
                if not frame_file.exists():
                    _generate_video_frame_cache(filepath, frame_file)
            else:
                img_hash = _cache_key("img", filepath)
                img_file = CACHE_DIR / f"{img_hash}.jpg"
                if not img_file.exists():
                    _generate_image_cache(filepath, img_file)
        except Exception as e:
            logger.error("Thumbnail worker error: %s", e)
        finally:
            _thumb_queue.task_done()


_worker_thread = threading.Thread(target=_thumb_worker, daemon=True)
_worker_thread.start()


def queue_thumbnail(filepath, target_dir, filename, is_video):
    _thumb_queue.put((filepath, target_dir, filename, is_video))


# --- Serving functions (require Flask request context) ---

def get_cached_image(filepath, target_dir, filename):
    from flask import send_file, send_from_directory

    CACHE_DIR.mkdir(exist_ok=True, parents=True)
    path_hash = _cache_key("img", filepath)
    cached_file = CACHE_DIR / f"{path_hash}.jpg"

    if cached_file.exists():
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

    if cached_file.exists():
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

    if cached_file.exists():
        response = send_file(cached_file, mimetype='image/jpeg')
        response.cache_control.max_age = 31536000
        return response

    if _generate_video_frame_cache(filepath, cached_file) and cached_file.exists():
        response = send_file(cached_file, mimetype='image/jpeg')
        response.cache_control.max_age = 31536000
        return response

    response = send_from_directory(target_dir, filename)
    return response
