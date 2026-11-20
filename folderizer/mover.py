import os
import shutil
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def safe_move(src_path, dest_dir, filename):
    src = Path(src_path)
    dest_dir = Path(dest_dir)

    if not src.exists() or not src.is_file():
        return {"success": False, "error": "Source file not found"}

    dest_dir.mkdir(parents=True, exist_ok=True)

    # Resolve unique destination atomically via O_CREAT|O_EXCL
    counter = 0
    base_name = src.stem
    ext = src.suffix
    dest = None

    while True:
        dest_filename = f"{base_name}_{counter}{ext}" if counter > 0 else filename
        dest = dest_dir / dest_filename

        try:
            fd = os.open(str(dest), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
            break
        except FileExistsError:
            counter += 1
        except Exception as e:
            return {"success": False, "error": f"Failed to create destination: {str(e)}"}

    try:
        shutil.copy2(src, dest)

        if src.stat().st_size != dest.stat().st_size:
            dest.unlink(missing_ok=True)
            return {"success": False, "error": "Copy verification failed (size mismatch)"}

        src.unlink()
        return {"success": True, "moved_to": str(dest), "filename": dest.name}
    except Exception as e:
        logger.error("safe_move error: %s", e)
        try:
            if dest and dest.exists():
                dest.unlink(missing_ok=True)
        except OSError:
            pass
        return {"success": False, "error": str(e)}


def undo_move(original_src_path, current_dest_path):
    src = Path(current_dest_path)
    dest = Path(original_src_path)

    if not src.exists():
        return {"success": False, "error": "File to undo not found"}

    if dest.exists():
        return {"success": False, "error": "Original location already has a file. Cannot undo safely."}

    dest.parent.mkdir(parents=True, exist_ok=True)

    try:
        shutil.copy2(src, dest)
        if src.stat().st_size != dest.stat().st_size:
            dest.unlink(missing_ok=True)
            return {"success": False, "error": "Undo verification failed (size mismatch)"}
        src.unlink()
        return {"success": True}
    except Exception as e:
        logger.error("undo_move error: %s", e)
        try:
            if dest.exists():
                dest.unlink(missing_ok=True)
        except OSError:
            pass
        return {"success": False, "error": str(e)}
