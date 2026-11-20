import os
import subprocess
import logging
import threading
import exiftool

logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

_local_win  = os.path.join(BASE_DIR, "exiftool.exe")
_local_unix = os.path.join(BASE_DIR, "exiftool")

if os.path.isfile(_local_win):
    EXIF_CMD = _local_win
elif os.path.isfile(_local_unix):
    EXIF_CMD = _local_unix
else:
    EXIF_CMD = "exiftool"

# Global daemon pool state
POOL_SIZE = 4
import queue
import atexit
import threading
from contextlib import contextmanager

_et_pool = queue.Queue(maxsize=POOL_SIZE)
_pool_lock = threading.Lock()
_active_count = 0


def check_exiftool():
    try:
        result = subprocess.run([EXIF_CMD, "-ver"], capture_output=True, text=True, timeout=5)
        if result.returncode == 0:
            src = "local" if EXIF_CMD != "exiftool" else "system PATH"
            logger.info(f"ExifTool found ({src}, version {result.stdout.strip()})")
            return True
    except FileNotFoundError:
        pass
    logger.error("ExifTool not found.")
    logger.error(f"Looked for: {_local_win}")
    logger.error("Or install system-wide: winget install exiftool")
    return False

def get_exif_cmd():
    return EXIF_CMD

@contextmanager
def get_exiftool():
    """Provides a thread-safe PyExifTool instance from a pool using a context manager."""
    global _active_count
    et = None
    try:
        et = _et_pool.get(block=False)
    except queue.Empty:
        with _pool_lock:
            if _active_count < POOL_SIZE:
                _active_count += 1
                et = exiftool.ExifToolHelper(executable=EXIF_CMD)
                et.run()
        if not et:
            et = _et_pool.get(block=True)
    
    try:
        if not et.running:
            et.run()
        yield et
    finally:
        try:
            _et_pool.put(et, block=False)
        except queue.Full:
            if et.running:
                et.terminate()
            with _pool_lock:
                _active_count -= 1

@atexit.register
def cleanup_pool():
    while not _et_pool.empty():
        try:
            et = _et_pool.get_nowait()
            if et.running:
                et.terminate()
        except queue.Empty:
            break
