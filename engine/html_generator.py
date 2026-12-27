import base64
import csv
from datetime import datetime
import io
import json
import os
import argparse
import random
import shutil
import signal
import subprocess
import sys
import hashlib
import logging
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
from rich.console import Console
from rich.progress import Progress, TextColumn, BarColumn

console = Console()
log = logging.getLogger(__name__)
log.setLevel(logging.WARNING)

DEFAULT_CSV_PATH = "anomaly_report.csv"
DEFAULT_OUTPUT_HTML = "analyst_console.html"
THUMB_MAX_SIZE = (300, 300)
THUMB_JPEG_QUALITY = 76
VIDEO_EXTS = {'.mp4', '.mov', '.m4v', '.3gp', '.avi'}
IMAGE_EXTS = {'.jpg', '.jpeg', '.png', '.bmp', '.webp', '.heic', '.heif', '.gif', '.tif', '.tiff'}


def _safe_json_for_html(obj) -> str:
    """Serialize JSON safely for inline <script> blocks (prevents </script> breakout)."""
    return (
        json.dumps(obj)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _run_cancellable_popen(cmd: list[str], timeout_s: float, stop_event: threading.Event | None = None) -> tuple[int, bytes]:
    """Runs a silent subprocess that terminates immediately when stop_event is set."""
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
    )
    deadline = time.monotonic() + timeout_s
    try:
        while True:
            if stop_event and stop_event.is_set():
                proc.kill()
                proc.wait()
                return -1, b""
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                proc.kill()
                proc.wait()
                raise subprocess.TimeoutExpired(cmd, timeout_s)
            try:
                stdout_data, _ = proc.communicate(timeout=min(0.15, remaining))
                return proc.returncode, stdout_data or b""
            except subprocess.TimeoutExpired:
                continue
    except Exception:
        if proc.poll() is None:
            try:
                proc.kill()
                proc.wait()
            except Exception:
                pass
        raise


def _extract_video_frame_ffmpeg(filepath: str, Image_mod, stop_event: threading.Event | None = None, ffmpeg_bin: str | None = None, ffprobe_bin: str | None = None):
    """Silent, cancellable random-frame extractor using ffmpeg/ffprobe."""
    if stop_event and stop_event.is_set():
        return None
    ffmpeg_bin = ffmpeg_bin or shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return None

    duration = 0.0
    ffprobe_bin = ffprobe_bin if ffprobe_bin is not None else shutil.which("ffprobe")
    if ffprobe_bin:
        try:
            rc, out = _run_cancellable_popen(
                [
                    ffprobe_bin, "-v", "quiet",
                    "-show_entries", "format=duration",
                    "-of", "default=noprint_wrappers=1:nokey=1",
                    filepath,
                ],
                timeout_s=6.0,
                stop_event=stop_event,
            )
            if rc == 0 and out:
                val = out.decode("utf-8", errors="ignore").strip()
                if val and val != "N/A":
                    duration = max(0.0, float(val))
        except Exception:
            duration = 0.0

    seek_candidates = []
    if duration > 1.5:
        seek_candidates.append(round(random.uniform(duration * 0.08, duration * 0.88), 2))
    seek_candidates.append(0.0)

    for ss in seek_candidates:
        if stop_event and stop_event.is_set():
            return None
        try:
            cmd = [ffmpeg_bin, "-nostdin", "-loglevel", "quiet", "-an", "-sn", "-dn"]
            if ss > 0:
                cmd.extend(["-ss", str(ss)])
            cmd.extend(["-i", filepath, "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"])
            rc, stdout_data = _run_cancellable_popen(cmd, timeout_s=12.0, stop_event=stop_event)
            if rc == 0 and stdout_data:
                with Image_mod.open(io.BytesIO(stdout_data)) as im:
                    return im.convert("RGB")
        except Exception:
            continue
    return None


def _extract_video_frame_pil(filepath: str, cv2_mod, Image_mod, stop_event: threading.Event | None = None, ffmpeg_bin: str | None = None, ffprobe_bin: str | None = None):
    """Extracts a random interior video frame via silent ffmpeg first, falling back to OpenCV if ffmpeg is absent."""
    if stop_event and stop_event.is_set():
        return None
    if ffmpeg_bin:
        return _extract_video_frame_ffmpeg(
            filepath, Image_mod, stop_event=stop_event,
            ffmpeg_bin=ffmpeg_bin, ffprobe_bin=ffprobe_bin,
        )
    if cv2_mod is not None:
        cap = None
        t_start = time.monotonic()
        try:
            params = []
            open_timeout = getattr(cv2_mod, "CAP_PROP_OPEN_TIMEOUT_MSEC", None)
            read_timeout = getattr(cv2_mod, "CAP_PROP_READ_TIMEOUT_MSEC", None)
            if open_timeout is not None:
                params.extend([open_timeout, 5000])
            if read_timeout is not None:
                params.extend([read_timeout, 5000])
            if params and hasattr(cv2_mod, "CAP_FFMPEG"):
                try:
                    cap = cv2_mod.VideoCapture(filepath, cv2_mod.CAP_FFMPEG, params)
                except TypeError:
                    cap = cv2_mod.VideoCapture(filepath)
            else:
                cap = cv2_mod.VideoCapture(filepath)
            orient_prop = getattr(cv2_mod, "CAP_PROP_ORIENTATION_AUTO", None)
            if orient_prop is not None:
                try:
                    cap.set(orient_prop, 1)
                except Exception:
                    pass
            if cap.isOpened():
                total_frames = int(cap.get(cv2_mod.CAP_PROP_FRAME_COUNT) or 0)
                candidates = []
                if total_frames > 12:
                    candidates.append(random.randint(int(total_frames * 0.08), int(total_frames * 0.88)))
                    candidates.append(total_frames // 2)
                    candidates.append(0)
                elif total_frames > 1:
                    candidates.append(random.randint(0, total_frames - 1))
                    candidates.append(0)
                else:
                    candidates.append(0)

                fallback_frame = None
                failed_seeks = 0
                for idx in candidates:
                    if stop_event and stop_event.is_set():
                        return None
                    if time.monotonic() - t_start > 3.5 or failed_seeks >= 2:
                        break
                    if idx > 0:
                        cap.set(cv2_mod.CAP_PROP_POS_FRAMES, idx)
                    ret, frame = cap.read()
                    if ret and frame is not None and frame.size > 0:
                        # Avoid pure black fade-in frame if another candidate exists
                        if float(frame.mean()) >= 3.0 or idx == candidates[-1]:
                            frame_rgb = cv2_mod.cvtColor(frame, cv2_mod.COLOR_BGR2RGB)
                            return Image_mod.fromarray(frame_rgb)
                        if fallback_frame is None:
                            fallback_frame = frame
                    else:
                        failed_seeks += 1
                if fallback_frame is not None:
                    frame_rgb = cv2_mod.cvtColor(fallback_frame, cv2_mod.COLOR_BGR2RGB)
                    return Image_mod.fromarray(frame_rgb)
        except Exception:
            pass
        finally:
            if cap is not None:
                try:
                    cap.release()
                except Exception:
                    pass

    return _extract_video_frame_ffmpeg(filepath, Image_mod, stop_event=stop_event)


def _save_pil_thumbnail(img, thumb_path_abs: str) -> None:
    if img.mode in ('RGBA', 'P', 'LA'):
        bg = img.convert('RGBA')
        from PIL import Image as _PILImage
        canvas = _PILImage.new('RGB', bg.size, (14, 19, 29))
        canvas.paste(bg, mask=bg.split()[-1])
        img = canvas
    elif img.mode != 'RGB':
        img = img.convert('RGB')
    from PIL import Image as _PILImage
    img.thumbnail(THUMB_MAX_SIZE, _PILImage.Resampling.LANCZOS)
    tmp_path = f"{thumb_path_abs}.tmp.{threading.get_ident()}"
    try:
        img.save(tmp_path, 'JPEG', quality=THUMB_JPEG_QUALITY, optimize=True)
        os.replace(tmp_path, thumb_path_abs)
    except Exception:
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise


def _inspect_cached_thumbnail(thumb_path_abs: str, Image_mod) -> tuple[str, tuple[int, int]]:
    """Verifies a cached thumbnail on disk. Returns (status, (w, h))."""
    if not os.path.exists(thumb_path_abs):
        return "missing", (0, 0)
    try:
        if os.path.getsize(thumb_path_abs) == 0:
            return "corrupt", (0, 0)
        with Image_mod.open(thumb_path_abs) as im:
            im.load()
            size = im.size
            fmt = (im.format or "").upper()
        if size[0] <= 0 or size[1] <= 0 or fmt != "JPEG":
            return "corrupt", size
        if max(size) < 240:
            return "undersized", size
        return "ok", size
    except Exception:
        return "corrupt", (0, 0)


def generate_thumbnails(
    rows: list,
    output_path: str,
    saved_state: dict | None = None,
    rotate_cache: bool = False,
    thumbnail_repair: bool = False,
    quiet: bool = False,
    thumb_dir: str | None = None,
):
    script_dir = os.path.dirname(os.path.abspath(__file__))
    thumb_dir = thumb_dir or os.path.join(os.path.dirname(script_dir), 'cache', 'anomaly')
    
    try:
        from PIL import Image, ImageOps
    except ImportError:
        log.warning("Pillow not found. Skipping thumbnail generation. (Run: pip install Pillow)")
        return
        
    try:
        from pillow_heif import register_heif_opener
        register_heif_opener()
    except ImportError:
        if not quiet:
            log.info("pillow_heif not found. HEIC thumbnails will fail. (Run: pip install pillow-heif)")
        
    ffmpeg_bin = shutil.which("ffmpeg")
    ffprobe_bin = shutil.which("ffprobe")
    cv2 = None
    if not ffmpeg_bin:
        try:
            os.environ["OPENCV_FFMPEG_LOGLEVEL"] = "-8"
            os.environ["FFMPEG_LOGLEVEL"] = "quiet"
            os.environ["OPENCV_LOG_LEVEL"] = "FATAL"
            import cv2
        except ImportError:
            cv2 = None
            if not quiet:
                log.info("Neither ffmpeg nor opencv-python found. Video thumbnails will be skipped.")
        
    os.makedirs(thumb_dir, exist_ok=True)
    stale_cleaned = 0
    if rotate_cache:
        removed = 0
        for entry in os.scandir(thumb_dir):
            if entry.is_file() and (entry.name.lower().endswith(('.jpg', '.jpeg', '.png', '.webp')) or '.tmp.' in entry.name):
                try:
                    os.unlink(entry.path)
                    removed += 1
                except OSError:
                    pass
        if not quiet:
            console.print(f"[dim]Rotated anomaly thumbnail cache ({removed} stale file(s) cleared)...[/dim]")
    elif thumbnail_repair:
        # Remove leftover temp or 0-byte cache files quickly; full JPEG decode checks run in parallel per required item
        for entry in os.scandir(thumb_dir):
            if not entry.is_file():
                continue
            lname = entry.name.lower()
            try:
                if '.tmp.' in lname or (lname.endswith(('.jpg', '.jpeg', '.png', '.webp')) and entry.stat().st_size == 0):
                    os.unlink(entry.path)
                    stale_cleaned += 1
            except OSError:
                pass
        console.print("[dim]Verifying & repairing thumbnails...[/dim]")
    elif not quiet:
        console.print("[dim]Generating/verifying thumbnails...[/dim]")
    
    unique_paths_set = set()
    for r in rows:
        if r.get('filepath'):
            unique_paths_set.add(r['filepath'])
        if r.get('related_filepaths'):
            paths = [p for p in str(r['related_filepaths']).split(';') if p]
            for p in paths:
                unique_paths_set.add(p)
                
    if saved_state:
        for decision in saved_state.values():
            if isinstance(decision, dict) and decision.get('filepath'):
                unique_paths_set.add(decision['filepath'])
                
    unique_paths = list(unique_paths_set)
    path_to_thumb = {}
    expected_thumb_names = set()
    generated, reused, repaired, adapted, missing_sources, errors = 0, 0, 0, 0, 0, 0
    error_reasons = set()
    missing_source_samples = []
    total = len(unique_paths)
    lock = threading.Lock()
    
    progress = Progress(
        TextColumn("[cyan]  Thumbnails"),
        BarColumn(bar_width=40),
        TextColumn("[cyan]{task.percentage:>3.1f}%"),
        TextColumn("[dim]({task.completed}/{task.total})[/dim]"),
        console=console,
        transient=True
    )
    progress.start()
    task = progress.add_task("Thumbnails", total=total)

    def _process_one(filepath: str):
        nonlocal generated, reused, repaired, adapted, missing_sources, errors
        if stop_event.is_set():
            return
        if not os.path.exists(filepath):
            ext = os.path.splitext(filepath)[1].lower()
            if ext in IMAGE_EXTS or ext in VIDEO_EXTS:
                with lock:
                    missing_sources += 1
                    if len(missing_source_samples) < 5:
                        missing_source_samples.append(filepath)
            return
        ext = os.path.splitext(filepath)[1].lower()
        is_video = ext in VIDEO_EXTS
        is_img = ext in IMAGE_EXTS
        if not is_img and not is_video:
            return

        try:
            st = os.stat(filepath)
            mtime = st.st_mtime_ns
            size = st.st_size
        except OSError:
            mtime = 0
            size = 0

        prefix = "frame" if is_video else "img"
        path_str = str(Path(filepath).resolve()).lower()
        hash_input = f"{prefix}_{path_str}_{size}_{mtime}".encode('utf-8')
        path_hash = hashlib.sha256(hash_input).hexdigest()

        thumb_name = f"{path_hash}.jpg"
        thumb_path_abs = os.path.join(thumb_dir, thumb_name)
        thumb_uri = "file:///" + thumb_path_abs.replace('\\', '/')
        with lock:
            expected_thumb_names.add(thumb_name)

        repair_reason = None
        if not rotate_cache:
            if thumbnail_repair:
                status, cached_dim = _inspect_cached_thumbnail(thumb_path_abs, Image)
                if status == "ok":
                    with lock:
                        path_to_thumb[filepath] = thumb_uri
                        reused += 1
                    return
                if status == "undersized":
                    needs_upgrade = is_video
                    if is_img:
                        try:
                            with Image.open(filepath) as src_im:
                                src_im = ImageOps.exif_transpose(src_im)
                                needs_upgrade = max(src_im.size) > max(cached_dim)
                        except Exception:
                            needs_upgrade = False
                    if not needs_upgrade:
                        with lock:
                            path_to_thumb[filepath] = thumb_uri
                            reused += 1
                        return
                    repair_reason = "adapted"
                elif status == "corrupt":
                    repair_reason = "repaired"
                else:
                    repair_reason = "created"
            elif os.path.exists(thumb_path_abs) and os.path.getsize(thumb_path_abs) > 0:
                with lock:
                    path_to_thumb[filepath] = thumb_uri
                    reused += 1
                return

        try:
            if is_video:
                pil_img = _extract_video_frame_pil(
                    filepath, cv2, Image, stop_event=stop_event,
                    ffmpeg_bin=ffmpeg_bin, ffprobe_bin=ffprobe_bin,
                )
                if stop_event.is_set():
                    return
                if pil_img is None:
                    raise RuntimeError("No video frame decoded (OpenCV + ffmpeg failed)")
                _save_pil_thumbnail(pil_img, thumb_path_abs)
            else:
                with Image.open(filepath) as img:
                    img = ImageOps.exif_transpose(img)
                    _save_pil_thumbnail(img, thumb_path_abs)

            if os.path.exists(thumb_path_abs) and os.path.getsize(thumb_path_abs) > 0:
                if thumbnail_repair:
                    status_after, _ = _inspect_cached_thumbnail(thumb_path_abs, Image)
                    if status_after == "corrupt":
                        raise RuntimeError("Post-write thumbnail verification failed")
                with lock:
                    path_to_thumb[filepath] = thumb_uri
                    if repair_reason == "adapted":
                        adapted += 1
                    elif repair_reason == "repaired":
                        repaired += 1
                    else:
                        generated += 1
        except Exception as e:
            if stop_event.is_set():
                return
            with lock:
                errors += 1
                error_msg = str(e).split('\n')[0]
                error_reasons.add(f"{ext.upper()}: {error_msg}")

    stop_event = threading.Event()
    old_sigint = None
    if threading.current_thread() is threading.main_thread():
        old_sigint = signal.getsignal(signal.SIGINT)

        def _on_sigint(signum, frame):
            stop_event.set()
            raise KeyboardInterrupt

        signal.signal(signal.SIGINT, _on_sigint)

    workers = min(8, os.cpu_count() or 4)
    pool = ThreadPoolExecutor(max_workers=workers)
    max_in_flight = workers * 4
    path_iter = iter(unique_paths)
    in_flight = set()
    completed_count = 0

    try:
        for _ in range(max_in_flight):
            try:
                fp = next(path_iter)
            except StopIteration:
                break
            in_flight.add(pool.submit(_process_one, fp))

        while in_flight:
            if stop_event.is_set():
                raise KeyboardInterrupt
            done, in_flight = wait(in_flight, timeout=0.2, return_when=FIRST_COMPLETED)
            for fut in done:
                fut.result()
                completed_count += 1
                progress.update(task, completed=completed_count)
                if not stop_event.is_set():
                    try:
                        fp = next(path_iter)
                        in_flight.add(pool.submit(_process_one, fp))
                    except StopIteration:
                        pass
    except KeyboardInterrupt:
        stop_event.set()
        pool.shutdown(wait=False, cancel_futures=True)
        raise
    else:
        pool.shutdown(wait=True)
    finally:
        progress.stop()
        if old_sigint is not None and threading.current_thread() is threading.main_thread():
            signal.signal(signal.SIGINT, old_sigint)
    pruned = stale_cleaned
    if not stop_event.is_set() and os.path.isdir(thumb_dir):
        for entry in os.scandir(thumb_dir):
            if not entry.is_file():
                continue
            lname = entry.name.lower()
            if lname == 'scan_manifest.json':
                continue
            if (lname.endswith(('.jpg', '.jpeg', '.png', '.webp')) and entry.name not in expected_thumb_names) or '.tmp.' in lname:
                try:
                    os.unlink(entry.path)
                    pruned += 1
                except OSError:
                    pass

    if thumbnail_repair:
        eligible_existing = sum(
            1 for fp in unique_paths
            if os.path.exists(fp) and os.path.splitext(fp)[1].lower() in (IMAGE_EXTS | VIDEO_EXTS)
        )
        verified_coverage = len(path_to_thumb)
        parts = [f"[green]{reused:,}[/] cached", f"[cyan]{generated:,}[/] created"]
        if adapted:
            parts.append(f"[yellow]{adapted:,}[/] adapted")
        if repaired:
            parts.append(f"[yellow]{repaired:,}[/] repaired")
        if pruned:
            parts.append(f"[dim]{pruned:,}[/] pruned")
        if missing_sources:
            parts.append(f"[dim]{missing_sources:,}[/] missing")
        if errors:
            parts.append(f"[red]{errors:,}[/] errors")
        console.print(
            f"  [bold green]✔[/] Thumbnails: [cyan]{verified_coverage:,}/{eligible_existing:,}[/] verified ({', '.join(parts)})"
        )
        if missing_source_samples:
            log.warning(f"Missing source media ({missing_sources} total), e.g.: {missing_source_samples[0]}")
    elif not quiet:
        parts = [f"{generated:,} created", f"{reused:,} cached"]
        if pruned:
            parts.append(f"{pruned:,} pruned")
        if errors:
            parts.append(f"{errors:,} errors")
        console.print(f"  [dim]Thumbnails: {', '.join(parts)}[/dim]")
    if errors > 0:
        log.warning(f"Encountered {errors} errors. Common reasons:")
        for reason in list(error_reasons)[:5]:
            log.warning(f"  - {reason}")
    
    for r in rows:
        r['thumbnail_path'] = path_to_thumb.get(r.get('filepath', ''), '')
        if r.get('related_filepaths'):
            r['related_thumbnails'] = [path_to_thumb.get(p, '') for p in str(r['related_filepaths']).split(';') if p]
        else:
            r['related_thumbnails'] = []

    if saved_state:
        for decision in saved_state.values():
            if isinstance(decision, dict) and decision.get('filepath'):
                decision['thumbnail_path'] = path_to_thumb.get(decision['filepath'], '')

def find_latest_scan_csv(csv_path: str, explicit_scan_file: str | None = None) -> str | None:
    """Locates the newest scan full *.csv file from explicit path or nearby reports directories."""
    if explicit_scan_file and os.path.exists(explicit_scan_file):
        return explicit_scan_file
    search_dirs = [
        os.path.dirname(os.path.abspath(csv_path)),
        os.path.join(os.path.dirname(os.path.abspath(csv_path)), '..', 'reports'),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'reports')
    ]
    for d in search_dirs:
        if os.path.isdir(d):
            candidates = [
                os.path.join(d, f)
                for f in os.listdir(d)
                if (f in ('Scan Report - Full Library.csv', 'Scan - Full.csv', 'scan full.csv') or f.lower().startswith(('scan report - full library ', 'scan full ', 'scan_full_', 'scan - full '))) and f.lower().endswith('.csv')
            ]
            if candidates:
                candidates.sort(key=os.path.getmtime, reverse=True)
                return candidates[0]
    return None


def enrich_exif_dates(rows: list, csv_path: str, scan_csv: str | None = None):
    needed = [r for r in rows if not r.get('exif_date') and r.get('filepath')]
    if not needed:
        return
    scan_csv = find_latest_scan_csv(csv_path, scan_csv)
    if not scan_csv or not os.path.exists(scan_csv):
        return

    needed_paths = {r['filepath'] for r in needed}
    date_map = {}
    try:
        with open(scan_csv, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for s_row in reader:
                fp = s_row.get('filepath', '')
                if fp in needed_paths:
                    d = s_row.get('DateTimeOriginal') or s_row.get('CreateDate') or s_row.get('MediaCreateDate') or s_row.get('GPSDateStamp') or ''
                    if d:
                        date_map[fp] = d
    except Exception:
        pass

    for r in rows:
        if not r.get('exif_date') and r.get('filepath') in date_map:
            r['exif_date'] = date_map[r['filepath']]


def collect_library_stats(scan_csv: str | None, manifest_path: str | None = None) -> dict:
    """Computes library-wide footprint, EXIF date/GPS coverage, and Organize folder breakdown from scan CSV."""
    stats = {
        'library': {
            'total_files': 0,
            'total_bytes': 0,
            'by_category_bytes': {'image': 0, 'video': 0, 'audio': 0, 'other': 0},
        },
        'metadata': {
            'total': 0,
            'has_date': 0,
            'no_date': 0,
            'has_gps': 0,
            'no_gps': 0,
            'no_date_by_cat': {'image': 0, 'video': 0, 'audio': 0, 'other': 0},
            'no_gps_by_cat': {'image': 0, 'video': 0, 'audio': 0, 'other': 0},
        },
        'pending_sorting': {
            'root_path': '',
            'total': 0,
            'image': 0,
            'video': 0,
            'audio': 0,
            'other': 0,
            'folders': [],
        },
    }
    if not scan_csv or not os.path.exists(scan_csv):
        return stats

    manifest_by_name: dict[str, list[tuple[str, int]]] | None = None

    def _get_manifest_size(folder_str: str, fname: str) -> int:
        nonlocal manifest_by_name
        if manifest_by_name is None:
            manifest_by_name = {}
            if manifest_path and os.path.exists(manifest_path):
                try:
                    with open(manifest_path, 'r', encoding='utf-8') as mf:
                        mdata = json.load(mf)
                    for node in mdata.values():
                        if not isinstance(node, dict) or node.get('removed'):
                            continue
                        npath = str(node.get('path') or '').replace('/', '\\').lower()
                        for ch in node.get('children') or []:
                            if isinstance(ch, dict) and ch.get('name'):
                                ch_low = str(ch['name']).lower()
                                manifest_by_name.setdefault(ch_low, []).append((npath, int(ch.get('size') or 0)))
                except Exception:
                    pass
        if not manifest_by_name or not folder_str:
            return 0
        f_norm = folder_str.replace('/', '\\').lower()
        for rel_path, sz in manifest_by_name.get(fname.lower(), ()):
            if f_norm.endswith('\\' + rel_path) or f_norm == rel_path:
                return sz
        return 0

    folder_file_sizes: dict[str, dict[str, int]] = {}
    org_buckets: dict[str, dict] = {}
    org_root_path = ''

    try:
        with open(scan_csv, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                stats['metadata']['total'] += 1
                stats['library']['total_files'] += 1
                status = (row.get('status') or '').strip()
                cat = (row.get('category') or 'other').strip().lower()
                cat_key = cat if cat in ('image', 'video', 'audio') else 'other'
                gps = (row.get('GPSPosition') or '').strip()
                folder_str = (row.get('folder') or '').strip()
                fname = (row.get('filename') or '').strip()
                fp_str = (row.get('filepath') or '').strip()
                if not fname and fp_str:
                    fname = os.path.basename(fp_str)
                if not folder_str and fp_str:
                    folder_str = os.path.dirname(fp_str)

                fsize = 0
                if folder_str and fname:
                    fmap = folder_file_sizes.get(folder_str)
                    if fmap is None:
                        fmap = {}
                        try:
                            with os.scandir(folder_str) as it:
                                for entry in it:
                                    if entry.is_file():
                                        try:
                                            fmap[entry.name.lower()] = entry.stat().st_size
                                        except OSError:
                                            pass
                        except OSError:
                            pass
                        folder_file_sizes[folder_str] = fmap
                    fsize = fmap.get(fname.lower(), 0)
                    if fsize == 0 and not fmap and manifest_path:
                        fsize = _get_manifest_size(folder_str, fname)

                stats['library']['total_bytes'] += fsize
                stats['library']['by_category_bytes'][cat_key] += fsize

                if status == 'has_date':
                    stats['metadata']['has_date'] += 1
                else:
                    stats['metadata']['no_date'] += 1
                    stats['metadata']['no_date_by_cat'][cat_key] += 1

                if gps:
                    stats['metadata']['has_gps'] += 1
                else:
                    stats['metadata']['no_gps'] += 1
                    stats['metadata']['no_gps_by_cat'][cat_key] += 1

                if not folder_str:
                    continue

                parts = Path(folder_str).parts
                org_idx = next((i for i, p in enumerate(parts) if p.lower() == 'organize'), None)
                if org_idx is None:
                    continue

                if not org_root_path:
                    org_root_path = str(Path(*parts[:org_idx + 1]))

                sub_parts = parts[org_idx + 1:]
                is_root = len(sub_parts) == 0
                bucket_key = '__root__' if is_root else '/'.join(sub_parts)
                if bucket_key not in org_buckets:
                    org_buckets[bucket_key] = {
                        'name': 'Root Files' if is_root else bucket_key,
                        'path': folder_str,
                        'is_root': is_root,
                        'total': 0,
                        'image': 0,
                        'video': 0,
                        'audio': 0,
                        'other': 0,
                    }

                b = org_buckets[bucket_key]
                b['total'] += 1
                b[cat_key] += 1

                ps = stats['pending_sorting']
                ps['total'] += 1
                ps[cat_key] += 1
    except Exception as e:
        log.warning(f"Failed to compute library stats from {scan_csv}: {e}")

    stats['pending_sorting']['root_path'] = org_root_path
    stats['pending_sorting']['folders'] = sorted(
        org_buckets.values(),
        key=lambda item: (0 if item['is_root'] else 1, -item['total'], item['name'].lower())
    )
    return stats


def collect_verification_stats(manifest_path: str | None) -> dict:
    """Computes folder (leaf) and file verification coverage from engine/manifest.json."""
    result = {
        'folders': {'total': 0, 'verified': 0, 'needs_reverification': 0, 'unverified': 0, 'pct': 0.0},
        'files': {'total': 0, 'verified': 0, 'needs_reverification': 0, 'unverified': 0, 'pct': 0.0},
    }
    if not manifest_path or not os.path.exists(manifest_path):
        return result

    try:
        with open(manifest_path, 'r', encoding='utf-8') as f:
            manifest = json.load(f)
    except Exception as e:
        log.warning(f"Failed to read manifest for verification stats ({manifest_path}): {e}")
        return result

    deduped: dict[str, dict] = {}
    for key, node in manifest.items():
        if not isinstance(node, dict) or node.get('removed'):
            continue
        norm_key = str(node.get('path') or key).replace('\\', '/').lower()
        existing = deduped.get(norm_key)
        if existing is None:
            deduped[norm_key] = node
        else:
            existing_ver = bool(existing.get('verified')) and not bool(existing.get('needs_reverification'))
            cur_ver = bool(node.get('verified')) and not bool(node.get('needs_reverification'))
            if cur_ver and not existing_ver:
                deduped[norm_key] = node

    for node in deduped.values():
        children = node.get('children') or []
        is_leaf = bool(node.get('is_leaf'))
        is_reverify = bool(node.get('needs_reverification'))
        is_verified = bool(node.get('verified')) and not is_reverify

        if is_leaf:
            result['folders']['total'] += 1
            if is_verified:
                result['folders']['verified'] += 1
            elif is_reverify:
                result['folders']['needs_reverification'] += 1
            else:
                result['folders']['unverified'] += 1

        if is_leaf or len(children) > 0:
            cnt = len(children) if children else int(node.get('item_count') or 0)
            result['files']['total'] += cnt
            if is_verified:
                result['files']['verified'] += cnt
            elif is_reverify:
                result['files']['needs_reverification'] += cnt
            else:
                result['files']['unverified'] += cnt

    for key in ('folders', 'files'):
        tot = result[key]['total']
        ver = result[key]['verified']
        result[key]['pct'] = round((ver / tot) * 100.0, 1) if tot > 0 else 0.0

    return result


def load_logo_assets(script_dir: str) -> dict[str, str]:
    """Returns tightly-cropped wordmark and square 64x64 monogram favicon data URIs."""
    project_root = os.path.dirname(script_dir)
    candidates = {
        'white': [
            os.path.join(project_root, 'folderizer', 'static', 'logo-white.png'),
            os.path.join(project_root, 'logo', 'Pixels White Logo background removed.png'),
            os.path.join(project_root, 'exify', 'logo-white.png'),
        ],
        'black': [
            os.path.join(project_root, 'folderizer', 'static', 'logo-black.png'),
            os.path.join(project_root, 'logo', 'Pixels Black Logo background removed.png'),
            os.path.join(project_root, 'exify', 'logo-black.png'),
        ],
    }

    def encode_wordmark_and_favicon(paths: list[str]) -> tuple[str, str]:
        for p in paths:
            if os.path.exists(p):
                try:
                    from PIL import Image
                    with Image.open(p) as im:
                        im = im.convert('RGBA')
                        bbox = im.getbbox()
                        if bbox:
                            im = im.crop(bbox)

                        buf_word = io.BytesIO()
                        im.save(buf_word, format='PNG', optimize=True)
                        word_uri = f"data:image/png;base64,{base64.b64encode(buf_word.getvalue()).decode('ascii')}"

                        # Extract the 'p' monogram (~62/313 of width) onto a 64x64 square favicon canvas
                        p_w = max(1, int(round(im.width * (62.0 / 313.0))))
                        p_glyph = im.crop((0, 0, p_w, im.height))
                        p_glyph.thumbnail((56, 56), Image.Resampling.LANCZOS)
                        fav_canvas = Image.new('RGBA', (64, 64), (0, 0, 0, 0))
                        ox = (64 - p_glyph.width) // 2
                        oy = (64 - p_glyph.height) // 2
                        fav_canvas.paste(p_glyph, (ox, oy), p_glyph)
                        buf_fav = io.BytesIO()
                        fav_canvas.save(buf_fav, format='PNG', optimize=True)
                        fav_uri = f"data:image/png;base64,{base64.b64encode(buf_fav.getvalue()).decode('ascii')}"
                        return word_uri, fav_uri
                except Exception:
                    with open(p, 'rb') as f:
                        uri = f"data:image/png;base64,{base64.b64encode(f.read()).decode('ascii')}"
                        return uri, uri
        return "", ""

    w_word, w_fav = encode_wordmark_and_favicon(candidates['white'])
    b_word, b_fav = encode_wordmark_and_favicon(candidates['black'])
    return {
        'word_white': w_word,
        'word_black': b_word,
        'fav_white': w_fav,
        'fav_black': b_fav,
    }


def update_resolved_baseline(baseline_path: str, rows: list, saved_state_full: dict) -> dict:
    """Tracks previously seen anomalies so direct on-disk/rule fixes count as Auto-Fixed."""
    now_iso = datetime.now().astimezone().isoformat(timespec="seconds")

    current_keys: dict[str, tuple[str, str]] = {}
    occ_counter: dict[str, int] = {}
    for r in rows:
        eid = (r.get("engine_id") or "").strip()
        fp = (r.get("filepath") or "").strip()
        folder = (r.get("folder") or "").strip()
        desc = (r.get("description") or "").strip()
        rid = (r.get("id") or "").strip()
        if not eid or (not fp and not rid and not folder):
            continue
        legacy_key = f"{eid}::{fp or folder}"
        # Catch-all folder gaps are folder-level anomalies; track by (engine, folder, description)
        # so shifting a single boundary file does not count as resolving the folder anomaly.
        if eid == "E6 Sequence Break" and "Chronological gaps within a folder" in desc and folder:
            base_key = f"{eid}::{folder.lower()}::{desc}"
        else:
            base_key = rid or legacy_key
        occ_counter[base_key] = occ_counter.get(base_key, 0) + 1
        k = base_key if occ_counter[base_key] == 1 else f"{base_key}#{occ_counter[base_key]}"
        current_keys[k] = (eid, legacy_key)

    state_keys: set[str] = set()
    if isinstance(saved_state_full, dict):
        for sk, d in saved_state_full.items():
            state_keys.add(str(sk))
            if isinstance(d, dict) and d.get("engine_id") and d.get("filepath"):
                state_keys.add(f"{d['engine_id']}::{d['filepath']}")

    seen_ids: dict[str, dict] = {}
    if os.path.exists(baseline_path):
        try:
            with open(baseline_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict) and isinstance(raw.get("seen_ids"), dict):
                seen_ids = {k: v for k, v in raw["seen_ids"].items() if isinstance(v, dict)}
        except Exception as e:
            log.warning(f"Could not read resolved baseline ({baseline_path}): {e}")
            seen_ids = {}

    for k, (eid, legacy_key) in current_keys.items():
        if k not in seen_ids:
            seen_ids[k] = {
                "engine_id": eid,
                "legacy_key": legacy_key,
                "first_seen": now_iso,
                "resolved_at": None,
            }
        else:
            if not seen_ids[k].get("legacy_key"):
                seen_ids[k]["legacy_key"] = legacy_key
            if seen_ids[k].get("resolved_at") is not None:
                seen_ids[k]["resolved_at"] = None

    by_engine: dict[str, int] = {}
    resolved_dates: list[str] = []
    total_auto_fixed = 0

    for k, rec in seen_ids.items():
        if k in current_keys:
            continue
        legacy_key = rec.get("legacy_key", "")
        if k in state_keys or (legacy_key and legacy_key in state_keys):
            if rec.get("resolved_at") is not None:
                rec["resolved_at"] = None
            continue
        if not rec.get("resolved_at"):
            rec["resolved_at"] = now_iso
        total_auto_fixed += 1
        eid = rec.get("engine_id") or legacy_key.split("::", 1)[0]
        by_engine[eid] = by_engine.get(eid, 0) + 1
        resolved_dates.append(rec["resolved_at"])

    resolved_dates.sort()
    os.makedirs(os.path.dirname(os.path.abspath(baseline_path)), exist_ok=True)
    tmp_path = f"{baseline_path}.tmp.{os.getpid()}"
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "seen_ids": seen_ids}, f, indent=2)
        os.replace(tmp_path, baseline_path)
    except Exception as e:
        log.warning(f"Could not persist resolved baseline: {e}")
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    return {
        "total_auto_fixed": total_auto_fixed,
        "by_engine": by_engine,
        "resolved_dates": resolved_dates,
    }


def update_metrics_history(history_path: str, rows: list, saved_state_full: dict, library_stats: dict, auto_fixed_count: int = 0) -> list[dict]:
    """Appends or refreshes the current run snapshot in metrics_history.json atomically."""
    now_dt = datetime.now().astimezone()
    pending = len(rows)
    reviewed_total = len(saved_state_full) if isinstance(saved_state_full, dict) else 0
    resolved_total = reviewed_total + max(0, int(auto_fixed_count or 0))
    total_flagged = pending + resolved_total
    triage_pct = round((resolved_total / total_flagged) * 100.0, 1) if total_flagged > 0 else 100.0

    high_cnt = sum(1 for r in rows if (r.get("severity") or "").lower() == "high")
    med_cnt = sum(1 for r in rows if (r.get("severity") or "").lower() == "medium")
    low_cnt = sum(1 for r in rows if (r.get("severity") or "").lower() in ("low", "info"))

    ps = (library_stats or {}).get("pending_sorting") or {}
    meta = (library_stats or {}).get("metadata") or {}
    lib = (library_stats or {}).get("library") or {}
    ver = (library_stats or {}).get("verification") or {}

    snapshot = {
        "timestamp": now_dt.isoformat(timespec="seconds"),
        "total_flagged": total_flagged,
        "pending": pending,
        "reviewed_total": reviewed_total,
        "auto_fixed": max(0, int(auto_fixed_count or 0)),
        "triage_pct": triage_pct,
        "high": high_cnt,
        "medium": med_cnt,
        "low": low_cnt,
        "organize_total": int(ps.get("total", 0) or 0),
        "missing_date": int(meta.get("no_date", 0) or 0),
        "missing_gps": int(meta.get("no_gps", 0) or 0),
        "total_files": int(meta.get("total", 0) or 0),
        "total_bytes": int(lib.get("total_bytes", 0) or 0),
        "verified_files_pct": float((ver.get("files") or {}).get("pct", 0.0) or 0.0),
        "verified_folders_pct": float((ver.get("folders") or {}).get("pct", 0.0) or 0.0),
    }

    snapshots = []
    if os.path.exists(history_path):
        try:
            with open(history_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                snapshots = [s for s in raw.get("snapshots", []) if isinstance(s, dict)]
            elif isinstance(raw, list):
                snapshots = [s for s in raw if isinstance(s, dict)]
        except Exception as e:
            log.warning(f"Could not read metrics history ({history_path}): {e}")
            snapshots = []

    # Collapse back-to-back runs within 15 minutes on the same calendar day
    replaced_recent = False
    if snapshots:
        last_ts = snapshots[-1].get("timestamp", "")
        try:
            last_dt = datetime.fromisoformat(last_ts)
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=now_dt.tzinfo)
            delta_s = abs((now_dt - last_dt).total_seconds())
            if delta_s < 900 and last_dt.date() == now_dt.date():
                snapshots[-1] = snapshot
                replaced_recent = True
        except Exception:
            pass
    if not replaced_recent:
        snapshots.append(snapshot)

    snapshots = snapshots[-365:]
    os.makedirs(os.path.dirname(os.path.abspath(history_path)), exist_ok=True)
    tmp_path = f"{history_path}.tmp.{os.getpid()}"
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "snapshots": snapshots}, f, indent=2)
        os.replace(tmp_path, history_path)
    except Exception as e:
        log.warning(f"Could not persist metrics history: {e}")
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
    return snapshots


def generate_dashboard(csv_path: str, output_path: str, state_file: str | None = None, scan_file: str | None = None, manifest_file: str | None = None, history_file: str | None = None, baseline_file: str | None = None, rotate_cache: bool = False, thumbnail_repair: bool = False, quiet: bool = False) -> None:
    if not os.path.exists(csv_path):
        log.error(f"Input file not found: {csv_path}")
        sys.exit(1)
        
    if not quiet:
        console.print(f"[dim]Reading anomalies from {csv_path}...[/dim]")
    rows = []
    with open(csv_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(row)
            
    if not quiet:
        console.print(f"[dim]Loaded {len(rows)} anomaly records.[/dim]")
    # Load persisted triage decisions (false positives, reviewed) from triage_state.json
    script_dir = os.path.dirname(os.path.abspath(__file__))
    if not state_file:
        default_state = os.path.join(script_dir, "triage_state.json")
        if os.path.exists(default_state):
            state_file = default_state

    saved_state_full = {}
    if state_file and os.path.exists(state_file):
        try:
            with open(state_file, 'r', encoding='utf-8') as f:
                state_data = json.load(f)
            # Load all decisions (both false-positives and reviewed items)
            saved_state_full = state_data.get('decisions', {})
            if not quiet:
                console.print(f"[dim]Loaded {len(saved_state_full)} persisted decision(s) from {state_file}[/dim]")
        except Exception as e:
            log.warning(f"Could not load triage state: {e}")

    resolved_scan_csv = find_latest_scan_csv(csv_path, scan_file)
    enrich_exif_dates(rows, csv_path, resolved_scan_csv)
    resolved_manifest = manifest_file or os.path.join(script_dir, 'manifest.json')
    library_stats = collect_library_stats(resolved_scan_csv, manifest_path=resolved_manifest)
    library_stats['verification'] = collect_verification_stats(resolved_manifest)
    resolved_baseline = baseline_file or os.path.join(script_dir, 'resolved_baseline.json')
    auto_fixed_stats = update_resolved_baseline(resolved_baseline, rows, saved_state_full)
    resolved_history = history_file or os.path.join(script_dir, 'metrics_history.json')
    metrics_history = update_metrics_history(
        resolved_history, rows, saved_state_full, library_stats,
        auto_fixed_count=auto_fixed_stats.get("total_auto_fixed", 0),
    )
    logos = load_logo_assets(script_dir)
    generate_thumbnails(
        rows,
        output_path,
        saved_state=saved_state_full,
        rotate_cache=rotate_cache,
        thumbnail_repair=thumbnail_repair,
        quiet=quiet,
    )
    
    base_dir = os.path.dirname(output_path) or '.'
    os.makedirs(base_dir, exist_ok=True)
    
    ENGINE_META_PY = {
        'E1 Temporal Drift': {
            'name': 'E1 Temporal Drift', 
            'short': 'File date falls outside the date range implied by its folder name',
            'parallel': 'Timeline forensics — building a super-timeline and hunting outliers',
            'tools': ['log2timeline/plaso', 'Timesketch', 'Autopsy']
        },
        'E2 Filename/EXIF Burst': {
            'name': 'E2 Filename/EXIF Burst', 
            'short': 'Filename-implied date conflicts with embedded EXIF date',
            'parallel': 'Metadata tampering / provenance checks — re-encoded or re-shared evidence',
            'tools': ['ExifTool', 'Forensically (ELA)', 'FFprobe']
        },
        'E3 Geolocation': {
            'name': 'E3 Geolocation', 
            'short': 'GPS point outside a file\'s usual cluster, or physically impossible travel',
            'parallel': 'Impossible-travel detection in identity/UEBA security',
            'tools': ['Kepler.gl', 'Maltego', 'MISP']
        },
        'E4 Folder Structure': {
            'name': 'E4 Folder Structure', 
            'short': 'Overlapping folder date-windows, near-empty folders, mixed content types',
            'parallel': 'Data-source hygiene — de-duplicating overlapping log sources',
            'tools': ['rclone check', 'dupeGuru', 'csvkit']
        },
        'E5 Metadata Integrity': {
            'name': 'E5 Metadata Integrity', 
            'short': 'Files sharing exactly same timestamp, or folder/filename/EXIF each implying a different date',
            'parallel': 'File Integrity Monitoring (FIM) — hash-drift-style detection',
            'tools': ['Wazuh/OSSEC', 'Tripwire', 'hashdeep']
        },
        'E6 Sequence Break': {
            'name': 'E6 Sequence Break', 
            'short': 'Screenshots mixed into camera-roll sequences, or unexplained chronological gaps',
            'parallel': 'Timeline continuity gaps — incident-reconstruction gap-hunting',
            'tools': ['Timesketch', 'Velociraptor', 'Plaso']
        },
        'E7 Scattered Dates': {
            'name': 'E7 Scattered Dates', 
            'short': 'Files from the same exact date are scattered across multiple different folders',
            'parallel': 'Forensic artifact scattering — tracking related indicators dispersed across systems',
            'tools': ['Autopsy', 'KAPE']
        }
    }
    
    templates_dir = os.path.join(script_dir, 'templates')
    
    try:
        anomaly_html = os.path.join(templates_dir, 'anomaly', 'report.html')
        if not os.path.exists(anomaly_html):
            anomaly_html = os.path.join(templates_dir, 'anomaly', 'anomaly_report.html')
        if not os.path.exists(anomaly_html):
            anomaly_html = os.path.join(templates_dir, 'anomaly_report.html')
        with open(anomaly_html, 'r', encoding='utf-8') as f:
            html = f.read()

        # Collect CSS parts (modular directory architecture with fallback)
        css_parts = []
        theme_core = os.path.join(templates_dir, 'anomaly', 'css', 'core', 'theme.css')
        if os.path.exists(theme_core):
            css_parts.append(theme_core)
        else:
            common_vars = os.path.join(templates_dir, 'common', 'variables.css')
            common_glass = os.path.join(templates_dir, 'common', 'glassmorphism.css')
            if os.path.exists(common_vars): css_parts.append(common_vars)
            if os.path.exists(common_glass): css_parts.append(common_glass)

        core_css_dir = os.path.join(templates_dir, 'anomaly', 'css', 'core')
        if os.path.exists(core_css_dir):
            layout_core = os.path.join(core_css_dir, 'layout.css')
            if os.path.exists(layout_core):
                css_parts.append(layout_core)
            for f in sorted(os.listdir(core_css_dir)):
                if f.endswith('.css') and f not in ('theme.css', 'layout.css'):
                    css_parts.append(os.path.join(core_css_dir, f))
        else:
            css_parts.extend([
                os.path.join(templates_dir, 'anomaly', 'css', 'layout.css'),
                os.path.join(templates_dir, 'anomaly', 'css', 'components.css'),
            ])

        comp_css_dir = os.path.join(templates_dir, 'anomaly', 'css', 'components')
        if os.path.exists(comp_css_dir):
            for f in sorted(os.listdir(comp_css_dir)):
                if f.endswith('.css'):
                    css_parts.append(os.path.join(comp_css_dir, f))

        eng_css_dir = os.path.join(templates_dir, 'anomaly', 'css', 'engines')
        if os.path.exists(eng_css_dir):
            base_css = os.path.join(eng_css_dir, 'base.css')
            if not os.path.exists(base_css):
                base_css = os.path.join(eng_css_dir, 'cards_base.css')
            if os.path.exists(base_css):
                css_parts.append(base_css)
            for f in sorted(os.listdir(eng_css_dir)):
                if f.endswith('.css') and f not in ('base.css', 'cards_base.css'):
                    css_parts.append(os.path.join(eng_css_dir, f))
        elif os.path.exists(os.path.join(templates_dir, 'anomaly', 'css', 'cards.css')):
            css_parts.append(os.path.join(templates_dir, 'anomaly', 'css', 'cards.css'))

        if any(os.path.exists(p) for p in css_parts):
            style = '\n'.join(Path(p).read_text(encoding='utf-8') for p in css_parts if os.path.exists(p))
        else:
            with open(os.path.join(templates_dir, 'anomaly_style.css'), 'r', encoding='utf-8') as f:
                style = f.read()

        # Collect JS parts (modular directory architecture with fallback)
        js_parts = [
            os.path.join(templates_dir, 'anomaly', 'js', 'state.js'),
            os.path.join(templates_dir, 'anomaly', 'js', 'formatters.js'),
            os.path.join(templates_dir, 'anomaly', 'js', 'charts.js'),
        ]
        eng_js_dir = os.path.join(templates_dir, 'anomaly', 'js', 'engines')
        if os.path.exists(eng_js_dir):
            for f in sorted(os.listdir(eng_js_dir)):
                if f.endswith('.js') and f not in ('router.js', 'card_router.js'):
                    js_parts.append(os.path.join(eng_js_dir, f))
            router = os.path.join(eng_js_dir, 'router.js')
            if not os.path.exists(router):
                router = os.path.join(eng_js_dir, 'card_router.js')
            if os.path.exists(router):
                js_parts.append(router)
        elif os.path.exists(os.path.join(templates_dir, 'anomaly', 'js', 'engine_cards.js')):
            js_parts.append(os.path.join(templates_dir, 'anomaly', 'js', 'engine_cards.js'))

        js_parts.extend([
            os.path.join(templates_dir, 'anomaly', 'js', 'album_bar.js'),
            os.path.join(templates_dir, 'anomaly', 'js', 'command_dock.js'),
            os.path.join(templates_dir, 'anomaly', 'js', 'pending_studio.js'),
            os.path.join(templates_dir, 'anomaly', 'js', 'pending_queue.js'),
            os.path.join(templates_dir, 'anomaly', 'js', 'risk_heatmap.js'),
            os.path.join(templates_dir, 'anomaly', 'js', 'sidebar.js'),
            os.path.join(templates_dir, 'anomaly', 'js', 'app.js'),
        ])

        if any(os.path.exists(p) for p in js_parts):
            app = '\n'.join(Path(p).read_text(encoding='utf-8') for p in js_parts if os.path.exists(p))
        else:
            with open(os.path.join(templates_dir, 'anomaly_app.js'), 'r', encoding='utf-8') as f:
                app = f.read()
    except FileNotFoundError as e:
        log.error(f"Template not found: {e}. Ensure the 'templates' directory exists beside this script.")
        sys.exit(1)

    html = html.replace('__STYLE_CSS__', style)
    html = html.replace('__APP_JS__', app)
    html = html.replace('__ENGINE_META_PY__', _safe_json_for_html(ENGINE_META_PY))
    html = html.replace('__JSON_DATA__', _safe_json_for_html(rows))
    html = html.replace('__SAVED_STATE_FULL__', _safe_json_for_html(saved_state_full))
    html = html.replace('__STATE_FILE_PATH__', _safe_json_for_html(state_file or ''))
    html = html.replace('__LIBRARY_STATS__', _safe_json_for_html(library_stats))
    html = html.replace('__METRICS_HISTORY__', _safe_json_for_html(metrics_history))
    html = html.replace('__AUTO_FIXED_STATS__', _safe_json_for_html(auto_fixed_stats))
    html = html.replace('__LOGO_WHITE_URI__', logos['word_white'])
    html = html.replace('__LOGO_BLACK_URI__', logos['word_black'])
    html = html.replace('__FAVICON_WHITE_URI__', logos['fav_white'])
    html = html.replace('__FAVICON_BLACK_URI__', logos['fav_black'])
    
    if not quiet:
        console.print(f"[dim]Writing dashboard to {output_path}...[/dim]")
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(html)
        
    if not quiet:
        console.print("[bold green][SUCCESS][/bold green] Dashboard generated.")

def parse_args():
    parser = argparse.ArgumentParser(
        description="Generate a professional HTML dashboard from an anomaly report CSV."
    )
    parser.add_argument(
        "-i", "--input", default=DEFAULT_CSV_PATH,
        help=f"Path to input CSV file (default: {DEFAULT_CSV_PATH})"
    )
    parser.add_argument(
        "-o", "--output", default=DEFAULT_OUTPUT_HTML,
        help=f"Path to output HTML file (default: {DEFAULT_OUTPUT_HTML})"
    )
    parser.add_argument(
        "--state-file", default=None,
        help="Path to triage_state.json to embed persisted review decisions into the dashboard"
    )
    parser.add_argument(
        "--scan-file", default=None,
        help="Path to scan full CSV for library metadata coverage and Organize folder breakdown"
    )
    parser.add_argument(
        "--manifest", default=None,
        help="Path to manifest.json for folder and file verification stats"
    )
    parser.add_argument(
        "--history-file", default=None,
        help="Path to metrics_history.json for multi-run overview dashboard trend graphs"
    )
    parser.add_argument(
        "--baseline-file", default=None,
        help="Path to resolved_baseline.json for auto-detecting direct disk/rule anomaly fixes"
    )
    parser.add_argument(
        "--rotate-cache", action="store_true",
        help="Clear cached thumbnails and regenerate fresh ones (including new random video frames)"
    )
    parser.add_argument(
        "--thumbnail-repair", action="store_true",
        help="Verify all required media thumbnails, create missing ones, repair corrupt entries, and adapt undersized caches"
    )
    parser.add_argument(
        "-q", "--quiet", action="store_true",
        help="Suppress informational console output"
    )
    return parser.parse_args()

if __name__ == "__main__":
    args = parse_args()
    try:
        generate_dashboard(
            args.input, args.output, args.state_file, args.scan_file, args.manifest,
            history_file=args.history_file, baseline_file=args.baseline_file,
            rotate_cache=args.rotate_cache, thumbnail_repair=args.thumbnail_repair, quiet=args.quiet
        )
    except KeyboardInterrupt:
        console.print("\n[bold yellow]✖ Thumbnail generation interrupted by user (Ctrl+C).[/bold yellow]")
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(130)
