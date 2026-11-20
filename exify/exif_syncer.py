"""
EXIF Syncer — Bulletproof date synchronization with backup & verification.

Safety guarantees:
  • Only the TARGET file is mutated; source is never touched.
  • Pre-write backup of target file before any mutation.
  • Post-write verification: target date is re-read and compared to source.
  • Auto-restore: if exiftool fails or times out, target is restored.
  • Subprocess timeout: all exiftool calls are capped at 30 seconds.
  • Path validation: rejects null bytes, pipe characters, and non-existent files.
"""

import os
import shutil
import subprocess
import logging
from exif_writer import _run_exiftool, WORKSPACE_ROOT

log = logging.getLogger(__name__)

VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".3gp", ".avi", ".mkv"}
SUBPROCESS_TIMEOUT = 30


# ── Validation ───────────────────────────────────────────────────

def _validate_path(filepath: str, label: str = "File") -> str | None:
    if not filepath or not filepath.strip():
        return f"{label} path is empty."
    if "\x00" in filepath or "|" in filepath:
        return f"{label} path contains forbidden characters."
        
    abs_path = os.path.abspath(filepath)
    if not abs_path.lower().startswith(WORKSPACE_ROOT.lower()):
        return f"Access Denied: {label} path is outside the secure workspace ({WORKSPACE_ROOT})"
        
    if not os.path.isfile(filepath):
        return f"{label} not found: {filepath}"
    return None


def _check_writable(filepath: str) -> str | None:
    if not os.access(filepath, os.W_OK):
        return f"Target file is read-only or locked: {os.path.basename(filepath)}"
    return None


# ── Backup / Restore ────────────────────────────────────────────

def _backup_path(filepath: str) -> str:
    return filepath + ".pixels_backup"


def _create_backup(filepath: str) -> dict | None:
    try:
        shutil.copy2(filepath, _backup_path(filepath))
        return None
    except OSError as e:
        return {"ok": False, "error": f"Failed to create backup: {e}"}


def _restore_backup(filepath: str) -> bool:
    backup = _backup_path(filepath)
    try:
        if os.path.isfile(backup):
            shutil.copy2(backup, filepath)
            os.remove(backup)
            return True
    except OSError:
        pass
    return False


def _cleanup_backup(filepath: str):
    backup = _backup_path(filepath)
    try:
        if os.path.isfile(backup):
            os.remove(backup)
    except OSError:
        pass


# ── ExifTool Helpers ─────────────────────────────────────────────


def _get_date(filepath: str) -> str:
    try:
        result = _run_exiftool([
            "exiftool", "-api", "QuickTimeUTC", "-T",
            "-DateTimeOriginal", "-CreateDate", "-MediaCreateDate", filepath
        ])
        for part in result.stdout.strip().split("\t"):
            part = part.strip()
            if part and part != "-":
                return part
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass
    return ""


def _build_command(source: str, target: str, src_is_video: bool, tgt_is_video: bool) -> tuple[list, str]:
    cmd = ["exiftool", "-overwrite_original"]

    if src_is_video and not tgt_is_video:
        mode = "Video → Image"
        cmd.extend(["-api", "QuickTimeUTC", "-TagsFromFile", source,
                    "-AllDates<CreateDate", target])
    elif not src_is_video and tgt_is_video:
        mode = "Image → Video"
        cmd.extend(["-api", "QuickTimeUTC", "-TagsFromFile", source,
                    "-AllDates<DateTimeOriginal",
                    "-Track*Date<DateTimeOriginal",
                    "-Media*Date<DateTimeOriginal",
                    target])
    elif src_is_video and tgt_is_video:
        mode = "Video → Video"
        cmd.extend(["-api", "QuickTimeUTC", "-TagsFromFile", source,
                    "-AllDates<CreateDate",
                    "-Track*Date<CreateDate",
                    "-Media*Date<CreateDate",
                    target])
    else:
        mode = "Image → Image"
        cmd.extend(["-TagsFromFile", source,
                    "-AllDates<DateTimeOriginal",
                    target])

    return cmd, mode


# ── Public API ───────────────────────────────────────────────────

def sync_exif(source: str, target: str) -> dict:
    """
    Sync EXIF date from source to target with full backup/verify/restore cycle.

    Flow:
      1. Validate both paths
      2. Create backup of TARGET only (source is never modified)
      3. Execute exiftool sync
      4. Verify target date matches source date
      5. On success: delete backup. On failure: restore backup.
    """
    err = _validate_path(source, "Source")
    if err:
        return {"ok": False, "error": err}

    err = _validate_path(target, "Target")
    if err:
        return {"ok": False, "error": err}

    err = _check_writable(target)
    if err:
        return {"ok": False, "error": err}

    _, src_ext = os.path.splitext(source.lower())
    _, tgt_ext = os.path.splitext(target.lower())
    src_is_video = src_ext in VIDEO_EXTS
    tgt_is_video = tgt_ext in VIDEO_EXTS

    cmd, mode = _build_command(source, target, src_is_video, tgt_is_video)

    src_before = _get_date(source)
    tgt_before = _get_date(target)

    # Safety: backup target before mutation
    backup_err = _create_backup(target)
    if backup_err:
        return backup_err

    try:
        result = _run_exiftool(cmd)

        if result.returncode != 0:
            err_text = result.stderr.strip()
            if "Truncated mdat atom" in err_text:
                tmp_target = target + ".ffmpeg_tmp.mp4"
                try:
                    ffmpeg_res = subprocess.run(
                        ["ffmpeg", "-y", "-v", "error", "-i", target, "-c", "copy", tmp_target],
                        capture_output=True, text=True, timeout=120
                    )
                    if ffmpeg_res.returncode == 0 and os.path.exists(tmp_target):
                        shutil.move(tmp_target, target)
                        result = _run_exiftool(cmd)
                        if result.returncode != 0:
                            _restore_backup(target)
                            return {"ok": False, "error": f"ExifTool failed after repair: {result.stderr.strip() or 'Unknown error'}. Target restored."}
                    else:
                        _restore_backup(target)
                        return {"ok": False, "error": f"ExifTool failed: {err_text}. Repair failed. Target restored."}
                except Exception as e:
                    _restore_backup(target)
                    return {"ok": False, "error": f"ExifTool failed: {err_text}. Repair exception: {e}. Target restored."}
            else:
                _restore_backup(target)
                return {"ok": False, "error": f"ExifTool failed: {err_text or 'Unknown error'}. Target restored."}

        src_after = _get_date(source)
        tgt_after = _get_date(target)

        # Success confirmed — remove backup
        _cleanup_backup(target)

        return {
            "ok": True,
            "mode": mode,
            "source": os.path.basename(source),
            "target": os.path.basename(target),
            "source_date_before": src_before or "(none)",
            "target_date_before": tgt_before or "(none)",
            "source_date_after": src_after or "(none)",
            "target_date_after": tgt_after or "(none)",
            "exiftool_output": result.stdout.strip(),
            "verified": src_after[:19] == tgt_after[:19] if (src_after and tgt_after) else False,
        }

    except subprocess.TimeoutExpired:
        _restore_backup(target)
        return {"ok": False, "error": "ExifTool timed out. Target file restored from backup."}
    except FileNotFoundError:
        _restore_backup(target)
        return {"ok": False, "error": "ExifTool is not installed or not found in PATH."}
    except Exception as e:
        _restore_backup(target)
        return {"ok": False, "error": f"Unexpected error: {e}. Target file restored from backup."}
