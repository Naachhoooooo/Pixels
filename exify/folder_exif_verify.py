"""
Folder EXIF Verifier — Bulletproof batch date verification.

Safety guarantees:
  • Read-only: never modifies any files, only reads EXIF metadata.
  • Subprocess timeout: all exiftool calls capped at 30 seconds per chunk.
  • Path validation: rejects null bytes and non-existent directories.
  • Parallelism bounded: max 8 threads, chunks of 50 files to respect cmd limits.
"""

import os
import subprocess
import logging
import concurrent.futures

log = logging.getLogger(__name__)

MEDIA_EXTS = {
    ".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".bmp", ".tiff",
    ".mp4", ".mov", ".m4v", ".3gp", ".avi", ".mkv"
}
SUBPROCESS_TIMEOUT = 30
WORKSPACE_ROOT = r"D:\RClone - Active"


def _validate_folder(folder: str) -> str | None:
    if not folder or not folder.strip():
        return "Folder path is empty."
    if "\x00" in folder or "|" in folder:
        return "Folder path contains forbidden characters."
        
    abs_path = os.path.abspath(folder)
    if not abs_path.lower().startswith(WORKSPACE_ROOT.lower()):
        return f"Access Denied: Path is outside the secure workspace ({WORKSPACE_ROOT})"
        
    if not os.path.isdir(folder):
        return f"Folder not found: {folder}"
    return None


def _get_media_files(folder: str) -> list[str]:
    files = []
    for entry in os.scandir(folder):
        if entry.is_file():
            _, ext = os.path.splitext(entry.name.lower())
            if ext in MEDIA_EXTS:
                files.append(entry.path)
    return sorted(files)


def _process_chunk(chunk: list[str]) -> dict[str, str]:
    try:
        result = subprocess.run(
            ["exiftool", "-api", "QuickTimeUTC", "-T",
             "-filename", "-DateTimeOriginal", "-CreateDate", "-MediaCreateDate",
             *chunk],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            timeout=SUBPROCESS_TIMEOUT,
        )
    except (subprocess.TimeoutExpired, FileNotFoundError):
        # On failure, mark all files in the chunk as having no date
        return {f: "" for f in chunk}

    chunk_map = {f: "" for f in chunk}
    file_lookup = {os.path.basename(f): f for f in chunk}
    lines = result.stdout.strip().splitlines()
    for line in lines:
        parts = line.split("\t")
        if not parts:
            continue
        fname = parts[0].strip()
        target_path = file_lookup.get(fname)
        if target_path:
            date = ""
            for part in parts[1:]:
                part = part.strip()
                if part and part != "-":
                    date = part
                    break
            chunk_map[target_path] = date

    return chunk_map


def verify_folder(folder: str) -> dict:
    """Verify EXIF dates for all media files in a folder. Read-only operation."""
    err = _validate_folder(folder)
    if err:
        return {"ok": False, "error": err}

    files = _get_media_files(folder)
    total = len(files)

    if total == 0:
        return {"ok": True, "total": 0, "with_date": 0, "missing_date": 0, "files": []}

    date_map = {}
    chunk_size = 50
    chunks = [files[i:i + chunk_size] for i in range(0, len(files), chunk_size)]

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(_process_chunk, chunk) for chunk in chunks]
        for future in concurrent.futures.as_completed(futures):
            try:
                date_map.update(future.result())
            except Exception:
                pass

    file_results = []
    ok_count = 0
    missing_count = 0
    zero_count = 0
    valid_dates = []

    for filepath in files:
        date = date_map.get(filepath, "")
        if not date:
            status = "missing"
            missing_count += 1
        elif date == "0000:00:00 00:00:00":
            status = "zero"
            zero_count += 1
        else:
            status = "ok"
            ok_count += 1
            valid_dates.append(date)
            
        file_results.append({
            "name": os.path.basename(filepath),
            "path": filepath,
            "date": date if date else None,
            "status": status,
        })
        
    valid_dates.sort()
    earliest_date = valid_dates[0] if valid_dates else None
    latest_date = valid_dates[-1] if valid_dates else None

    return {
        "ok": True,
        "folder": folder,
        "total": total,
        "with_date": ok_count,
        "missing_date": missing_count,
        "zero_date": zero_count,
        "earliest_date": earliest_date,
        "latest_date": latest_date,
        "files": file_results,
    }
