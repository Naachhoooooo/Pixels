#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
╔------------------------------------------------------------------╗
║   MEDIA METADATA SCANNER  v2.1                                  ║
║                                                                  ║
║   Requirements:                                                  ║
║     • Python 3.10+                                               ║
║     • ExifTool  →  https://exiftool.org/                        ║
║       Windows: rename exiftool(-k).exe → exiftool.exe           ║
║                add its folder to your PATH                       ║
║                                                                  ║
║   What it does:                                                  ║
║     Recursively scans all images/videos in SCAN_DIR and         ║
║     classifies every file as one of:                            ║
║       has_date   — at least one valid date field found          ║
║       no_date    — readable file but zero date metadata         ║
║       corrupted  — ExifTool could not read the file             ║
║       missing    — file disappeared between discovery & scan    ║
║                                                                  ║
║   Performance & Quality:                                         ║
║     • Uses ExifTool -stay_open mode (single persistent process) ║
║     • Streams CSV writes for constant memory usage              ║
║     • Pure, standard-library implementation with clean logging    ║
------------------------------------------------------------------
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import queue
import subprocess
import sys
import threading
import time
from collections import defaultdict
from contextlib import ExitStack
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.progress import Progress, TextColumn, BarColumn
console = Console()
import concurrent.futures
from scan_cache import ScanCache

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass

VERSION = "2.1"

SHUTDOWN_FLAG = threading.Event()


# ----------------------------------------------------------------
#   CONSTANTS
# ----------------------------------------------------------------

IMAGE_EXT    = frozenset({'.jpg', '.jpeg', '.heic', '.heif',
                          '.png', '.webp', '.dng', '.gif', '.bmp'})
VIDEO_EXT    = frozenset({'.mp4', '.mov', '.3gp'})
AUDIO_EXT    = frozenset({'.m4a', '.mp3'})
DOCUMENT_EXT = frozenset({'.pdf'})
ALL_EXT      = IMAGE_EXT | VIDEO_EXT | AUDIO_EXT | DOCUMENT_EXT

DATE_PRIORITY = [
    "DateTimeOriginal", "CreateDate", "MediaCreateDate",
    "TrackCreateDate", "ContentCreateDate", "DateTime",
    "DateCreated", "GPSDateStamp",
]

GPS_TAGS = [
    "GPSLatitude#", "GPSLongitude#",
    "GPSLatitudeRef", "GPSLongitudeRef",
]

NULL_DATES = frozenset({
    "0000:00:00 00:00:00", "0000:00:00",
    "1904:01:01 00:00:00", "1904:01:01",
    "1970:01:01 00:00:00", "1970:01:01",
})

MIN_VALID_YEAR = 1980

CSV_FIELDS = [
    "filepath", "filename", "folder", "extension", "category",
    "status", "DateTimeOriginal", "MediaCreateDate", "CreateDate",
    "GPSDateStamp", "GPSPosition", "error_message",
]

log = logging.getLogger("scanner")


# ----------------------------------------------------------------
#   LOGGING & UI
# ----------------------------------------------------------------


# ----------------------------------------------------------------
#   DATA MODEL
# ----------------------------------------------------------------

@dataclass(slots=True)
class FileResult:
    filepath: str
    filename: str
    folder: str
    extension: str
    category: str
    status: str
    DateTimeOriginal: str
    MediaCreateDate: str
    CreateDate: str
    GPSDateStamp: str
    GPSPosition: str
    error_message: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ScanMetrics:
    """Encapsulates all scan statistics and metric aggregation."""
    status_counts: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    ext_counts: dict[str, dict[str, int]] = field(default_factory=lambda: defaultdict(lambda: defaultdict(int)))
    cat_counts: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    field_counts: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    cat_status_counts: dict[str, dict[str, int]] = field(default_factory=lambda: defaultdict(lambda: defaultdict(int)))
    cat_gps_counts: dict[str, dict[str, int]] = field(default_factory=lambda: defaultdict(lambda: defaultdict(int)))

    def record(self, result: FileResult, exif_record: dict[str, Any] | None):
        self.status_counts[result.status] += 1
        self.ext_counts[result.extension][result.status] += 1
        self.cat_counts[result.category] += 1
        self.cat_status_counts[result.category][result.status] += 1
        
        if result.GPSPosition:
            self.cat_gps_counts[result.category]["has_gps"] += 1
        elif result.status not in ("corrupted", "missing"):
            self.cat_gps_counts[result.category]["no_gps"] += 1
            
        if exif_record:
            for f in DATE_PRIORITY:
                if is_valid_date(_safe_str(exif_record, f)):
                    self.field_counts[f] += 1
                    break
        elif result.status == "has_date":
            for f in ("DateTimeOriginal", "CreateDate", "MediaCreateDate", "GPSDateStamp"):
                if is_valid_date(getattr(result, f, "")):
                    self.field_counts[f] += 1
                    break


# ----------------------------------------------------------------
#   VALIDATION HELPERS
# ----------------------------------------------------------------

def is_valid_date(val: Any) -> bool:
    if not val or not isinstance(val, str):
        return False
    val = val.strip()
    if not val or val in NULL_DATES:
        return False
    try:
        return int(val[:4]) >= MIN_VALID_YEAR
    except (ValueError, IndexError):
        return False

def get_category(ext: str) -> str:
    if ext in IMAGE_EXT:    return "image"
    if ext in VIDEO_EXT:    return "video"
    if ext in AUDIO_EXT:    return "audio"
    if ext in DOCUMENT_EXT: return "document"
    return "other"

def norm_path(p: str | Path) -> str:
    return str(p).replace("\\", "/").lower()

def extract_gps(record: dict[str, Any]) -> str:
    lat = record.get("GPSLatitude")
    lon = record.get("GPSLongitude")
    if lat is None or lon is None:
        return ""
    try:
        lat, lon = float(lat), float(lon)
    except (ValueError, TypeError):
        return ""
    if lat == 0.0 and lon == 0.0:
        return ""
    
    lat_ref = str(record.get("GPSLatitudeRef", "N")).strip().upper()
    lon_ref = str(record.get("GPSLongitudeRef", "E")).strip().upper()
    if lat_ref == "S": lat = -lat
    if lon_ref == "W": lon = -lon
    return f"{lat:.6f}, {lon:.6f}"

def _safe_str(record: dict[str, Any], key: str) -> str:
    raw = record.get(key, "")
    return str(raw) if raw else ""


# ----------------------------------------------------------------
#   EXIFTOOL PERSISTENT PROCESS
# ----------------------------------------------------------------

class ExifToolProcess:
    def __init__(self, executable: str = "exiftool", batch_timeout: int = 120):
        self._exe = executable
        self._timeout = batch_timeout
        self._proc: subprocess.Popen[str] | None = None
        self._stdout_q: queue.Queue[str | None] = queue.Queue()
        self._stderr_lines: list[str] = []
        self._stderr_lock = threading.Lock()
        self._stderr_cond = threading.Condition(self._stderr_lock)
        self._stderr_last_ts = 0.0
        self._stderr_eof = False
        self._batch_id = 0
        self.last_batch_transient_error = False

    def start(self):
        proc = subprocess.Popen(
            [self._exe, "-stay_open", "True", "-@", "-"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
        )
        stdout_q: queue.Queue[str | None] = queue.Queue()
        stderr_lines: list[str] = []
        with self._stderr_lock:
            self._proc = proc
            self._stdout_q = stdout_q
            self._stderr_lines = stderr_lines
            self._stderr_last_ts = 0.0
            self._stderr_eof = False
        threading.Thread(target=self._drain_stdout, args=(proc.stdout, stdout_q), daemon=True).start()
        threading.Thread(target=self._drain_stderr, args=(proc.stderr, stderr_lines, proc), daemon=True).start()
        log.debug("ExifTool PID %d started", proc.pid)

    def stop(self, force: bool = False):
        proc = self._proc
        if not proc or proc.poll() is not None:
            return
        if force:
            try:
                proc.kill()
                proc.wait(timeout=5)
            except Exception:
                pass
            return
        try:
            assert proc.stdin
            proc.stdin.write("-stay_open\nFalse\n")
            proc.stdin.flush()
            proc.wait(timeout=10)
        except Exception:
            try:
                proc.kill()
                proc.wait(timeout=5)
            except Exception:
                pass

    def restart(self):
        self.stop(force=True)
        if not SHUTDOWN_FLAG.is_set():
            log.warning("Restarting ExifTool worker to recover clean stream...")
            self.start()

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc: Any):
        self.stop(force=SHUTDOWN_FLAG.is_set())

    def _drain_stdout(self, pipe: Any, out_q: queue.Queue[str | None]):
        if pipe is None:
            out_q.put(None)
            return
        for line in pipe:
            out_q.put(line)
        out_q.put(None)

    def _drain_stderr(self, pipe: Any, target_lines: list[str], proc: subprocess.Popen[str]):
        if pipe is None:
            with self._stderr_cond:
                if self._proc is proc:
                    self._stderr_eof = True
                    self._stderr_cond.notify_all()
            return
        for line in pipe:
            cleaned = line.rstrip()
            with self._stderr_cond:
                if self._proc is proc:
                    target_lines.append(cleaned)
                    self._stderr_last_ts = time.monotonic()
                    self._stderr_cond.notify_all()
        with self._stderr_cond:
            if self._proc is proc:
                self._stderr_eof = True
                self._stderr_cond.notify_all()

    def pop_stderr(self, sync_wait_s: float = 0.0) -> list[str]:
        with self._stderr_cond:
            if sync_wait_s > 0.0 and not self._stderr_eof and not SHUTDOWN_FLAG.is_set():
                end_at = time.monotonic() + sync_wait_s
                idle_grace = 0.015
                while not self._stderr_eof and not SHUTDOWN_FLAG.is_set():
                    now = time.monotonic()
                    if now >= end_at:
                        break
                    if self._stderr_lines and (now - self._stderr_last_ts) >= idle_grace:
                        break
                    self._stderr_cond.wait(timeout=min(idle_grace, end_at - now))
            lines = self._stderr_lines.copy()
            self._stderr_lines.clear()
        return lines

    def execute_batch(self, paths: list[Path]) -> dict[str, dict[str, Any]]:
        self.last_batch_transient_error = False
        if not self._proc or self._proc.poll() is not None:
            if SHUTDOWN_FLAG.is_set():
                self.last_batch_transient_error = True
                return {}
            log.warning("ExifTool process died — restarting")
            self.start()

        self.pop_stderr()
        self._batch_id += 1
        bid = self._batch_id
        sentinel = f"{{ready{bid}}}"

        cmds = ["-json", "-q", "-q", "-charset", "filename=UTF8", "-api", "QuickTimeUTC=1"]
        cmds.extend(f"-{tag}" for tag in DATE_PRIORITY)
        cmds.extend(f"-{tag}" for tag in GPS_TAGS)
        cmds.extend(str(p) for p in paths)
        cmds.append(f"-execute{bid}")

        try:
            assert self._proc and self._proc.stdin
            self._proc.stdin.write("\n".join(cmds) + "\n")
            self._proc.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            self.last_batch_transient_error = True
            if SHUTDOWN_FLAG.is_set():
                self.stop(force=True)
                return {}
            log.warning("stdin write failed: %s — batch %d corrupted", exc, bid)
            self.restart()
            return {}

        collected: list[str] = []
        deadline = time.time() + self._timeout
        while True:
            if SHUTDOWN_FLAG.is_set():
                self.last_batch_transient_error = True
                self.stop(force=True)
                return {}
            remaining = deadline - time.time()
            if remaining <= 0:
                self.last_batch_transient_error = True
                log.warning("Batch %d timed out after %ds — restarting worker", bid, self._timeout)
                self.restart()
                return {}
            try:
                line = self._stdout_q.get(timeout=min(remaining, 0.2))
            except queue.Empty:
                if SHUTDOWN_FLAG.is_set():
                    self.last_batch_transient_error = True
                    self.stop(force=True)
                    return {}
                continue
            if line is None:
                self.last_batch_transient_error = True
                if SHUTDOWN_FLAG.is_set():
                    return {}
                log.warning("ExifTool stdout closed during batch %d — restarting worker", bid)
                self.restart()
                return {}
            stripped = line.rstrip("\n\r")
            if stripped.strip() == sentinel:
                break
            collected.append(stripped)

        raw = "\n".join(collected).strip()
        if not raw:
            return {}

        bracket = raw.rfind("]")
        if bracket >= 0:
            raw = raw[:bracket + 1]

        try:
            records = json.loads(raw)
        except json.JSONDecodeError as exc:
            self.last_batch_transient_error = True
            log.warning("JSON parse failed for batch %d: %s — restarting worker", bid, exc)
            self.restart()
            return {}

        lookup: dict[str, dict[str, Any]] = {}
        for rec in records:
            key = norm_path(rec.get("SourceFile", ""))
            if key: lookup[key] = rec
        return lookup


# ----------------------------------------------------------------
#   CSV REPORTS
# ----------------------------------------------------------------

class CSVStreamWriter:
    def __init__(self, path: Path, fieldnames: list[str], quiet: bool = False):
        self.path = path
        self.quiet = quiet
        self.count = 0
        self._fh = open(path, "w", newline="", encoding="utf-8")
        self._writer = csv.DictWriter(self._fh, fieldnames=fieldnames)
        self._writer.writeheader()

    def write(self, row: dict[str, Any]):
        self._writer.writerow(row)
        self.count += 1

    def flush(self):
        self._fh.flush()

    def close(self):
        self._fh.close()
        if self.count == 0:
            if not self.quiet:
                console.print(f"  [bold red]\\[ERROR][/]  {self.path.name}  (0 rows) -> DELETING EMPTY REPORT")
            try:
                self.path.unlink(missing_ok=True)
            except Exception as e:
                pass
        else:
            if not self.quiet:
                console.print(f"  [bold green]\\[SUCCESS][/]  {self.path.name}  ({self.count:,} rows)")

    def __enter__(self): return self
    def __exit__(self, *exc: Any): self.close()


class ReportManager:
    """Manages all output CSV streams safely via ExitStack."""
    
    def __init__(self, output_dir: Path, quiet: bool = False):
        self.out_dir = output_dir
        self.quiet = quiet
        self.stack = ExitStack()
        ts = datetime.now().strftime("%d %b %Y %H%M%S")
        self.p_all     = output_dir / f"scan full {ts}.csv"
        self.p_nodate  = output_dir / f"scan no date {ts}.csv"
        self.p_corrupt = output_dir / f"scan corrupted {ts}.csv"
        self.p_nogps   = output_dir / f"scan no gps {ts}.csv"
        self.p_summary = output_dir / f"scan summary {ts}.txt"
        
        self.w_all: CSVStreamWriter | None = None
        self.w_nodate: CSVStreamWriter | None = None
        self.w_corrupt: CSVStreamWriter | None = None
        self.w_nogps: CSVStreamWriter | None = None

    def __enter__(self):
        self.w_all     = self.stack.enter_context(CSVStreamWriter(self.p_all, CSV_FIELDS, quiet=self.quiet))
        self.w_nodate  = self.stack.enter_context(CSVStreamWriter(self.p_nodate, CSV_FIELDS, quiet=self.quiet))
        self.w_corrupt = self.stack.enter_context(CSVStreamWriter(self.p_corrupt, CSV_FIELDS, quiet=self.quiet))
        self.w_nogps   = self.stack.enter_context(CSVStreamWriter(self.p_nogps, CSV_FIELDS, quiet=self.quiet))
        return self

    def __exit__(self, *exc: Any):
        self.stack.close()

    def route_record(self, result: FileResult):
        row = result.to_dict()
        assert self.w_all and self.w_nodate and self.w_corrupt and self.w_nogps
        
        self.w_all.write(row)
        
        if result.status == "no_date":
            self.w_nodate.write(row)
        elif result.status in ("corrupted", "missing"):
            self.w_corrupt.write(row)
            
        if result.status not in ("corrupted", "missing"):
            if not result.GPSPosition:
                self.w_nogps.write(row)

    def flush(self):
        assert self.w_all and self.w_nodate and self.w_corrupt and self.w_nogps
        self.w_all.flush()
        self.w_nodate.flush()
        self.w_corrupt.flush()
        self.w_nogps.flush()


# ----------------------------------------------------------------
#   CORE LOGIC
# ----------------------------------------------------------------

def discover_files(scan_dir: str, output_dir: str) -> tuple[list[Path], int]:
    """Walk scan_dir for media files, safely skipping output_dir and symlinks."""
    skip_norm = os.path.normcase(os.path.abspath(output_dir))
    found: list[Path] = []
    symlink_count = 0
    
    for root, dirs, filenames in os.walk(scan_dir):
        valid_dirs = []
        for d in dirs:
            p = os.path.join(root, d)
            if os.path.islink(p):
                symlink_count += 1
                log.info("  Skipping symlink (dir): %s", p)
                continue
            if os.path.normcase(os.path.abspath(p)) != skip_norm:
                valid_dirs.append(d)
        valid_dirs.sort(key=lambda d: d.lower())
        dirs[:] = valid_dirs

        for fname in sorted(filenames, key=lambda f: f.lower()):
            p = os.path.join(root, fname)
            if os.path.islink(p):
                symlink_count += 1
                log.info("  Skipping symlink (file): %s", p)
                continue
            if os.path.splitext(fname)[1].lower() in ALL_EXT:
                found.append(Path(p))
    found.sort(key=lambda p: os.path.normcase(str(p)))
    return found, symlink_count


def classify_record(record: dict[str, Any] | None, fpath: Path) -> FileResult:
    ext = fpath.suffix.lower()
    category = get_category(ext)
    
    base = dict(
        filepath=str(fpath), filename=fpath.name,
        folder=str(fpath.parent), extension=ext, category=category,
    )
    empty_meta = dict(
        DateTimeOriginal="", MediaCreateDate="",
        CreateDate="", GPSDateStamp="", GPSPosition="",
    )

    if record is None and not fpath.exists():
        return FileResult(**base, status="missing", **empty_meta, error_message="file_not_found_at_scan_time")

    if record is None:
        return FileResult(**base, status="corrupted", **empty_meta, error_message="no_exiftool_output")

    is_err = bool(record.get("Error"))
    has_any = any(is_valid_date(_safe_str(record, f)) for f in DATE_PRIORITY)

    if is_err: status = "corrupted"
    elif has_any: status = "has_date"
    else: status = "no_date"

    return FileResult(
        **base, status=status,
        DateTimeOriginal=_safe_str(record, "DateTimeOriginal"),
        MediaCreateDate=_safe_str(record, "MediaCreateDate"),
        CreateDate=_safe_str(record, "CreateDate"),
        GPSDateStamp=_safe_str(record, "GPSDateStamp"),
        GPSPosition=extract_gps(record),
        error_message=str(record.get("Error", "")),
    )


def check_exiftool(executable: str):
    try:
        result = subprocess.run([executable, "-ver"], capture_output=True, text=True, timeout=15)
        log.info("  ExifTool %s — OK", result.stdout.strip())
    except FileNotFoundError:
        log.error("ExifTool not found at: '%s'", executable)
        log.error("  Please install it or pass --exiftool path/to/exiftool")
        sys.exit(1)
    except Exception as exc:
        log.error("Unexpected error checking ExifTool: %s", exc)
        sys.exit(1)


# ----------------------------------------------------------------
#   SUMMARY
# ----------------------------------------------------------------

def build_summary(
    total: int, metrics: ScanMetrics, rm: ReportManager,
    scan_dir: str, scan_elapsed: float, symlinks_skipped: int
) -> str:
    def pct(n: int) -> str: return f"{n / total * 100:5.1f}%" if total else "   n/a"

    has_d = metrics.status_counts.get("has_date", 0)
    no_d  = metrics.status_counts.get("no_date", 0)
    corr  = metrics.status_counts.get("corrupted", 0) + metrics.status_counts.get("missing", 0)
    
    assert rm.w_nodate and rm.w_corrupt and rm.w_nogps

    lines = [
        f"  MEDIA METADATA SCAN SUMMARY  (v{VERSION})",
        f"  Directory : {scan_dir}",
        f"  Completed : {datetime.now():%Y-%m-%d %H:%M:%S}",
        f"  Duration  : {scan_elapsed:.0f}s  ({scan_elapsed/60:.1f} min)",
        "",
        f"  TOTAL FILES SCANNED   : {total:>8,}",
        f"  `- Corrupted / Unread : {corr:>8,}  ({pct(corr)})",
    ]
    
    if symlinks_skipped > 0:
        lines.append(f"  `- Symlinks Skipped   : {symlinks_skipped:>8,}  (not scanned)")
        
    lines += [
        "",
        "  EXIF Date",
        f"  |- Has date metadata  : {has_d:>8,}  ({pct(has_d)})",
        f"  `- No date metadata   : {no_d:>8,}  ({pct(no_d)})",
    ]
    
    for cat in ("image", "video", "audio", "document"):
        if cat in metrics.cat_status_counts:
            c_has_d = metrics.cat_status_counts[cat].get("has_date", 0)
            c_no_d  = metrics.cat_status_counts[cat].get("no_date", 0)
            if c_has_d or c_no_d:
                lines.append(f"  |- {cat.capitalize():<10} with date: {c_has_d:>8,}")
                lines.append(f"  `- {cat.capitalize():<10} w/o date : {c_no_d:>8,}")

    total_has_gps = sum(d.get("has_gps", 0) for d in metrics.cat_gps_counts.values())
    lines += [
        "", "  GPS Tracking",
        f"  |- Has GPS coordinates: {total_has_gps:>8,}  ({pct(total_has_gps)})",
        f"  `- No GPS coordinates : {rm.w_nogps.count:>8,}  ({pct(rm.w_nogps.count)})",
    ]
    
    for cat in ("image", "video", "audio", "document"):
        if cat in metrics.cat_gps_counts:
            c_has_gps = metrics.cat_gps_counts[cat].get("has_gps", 0)
            c_no_gps  = metrics.cat_gps_counts[cat].get("no_gps", 0)
            if c_has_gps or c_no_gps:
                lines.append(f"  |- {cat.capitalize():<10} with GPS : {c_has_gps:>8,}")
                lines.append(f"  `- {cat.capitalize():<10} w/o GPS  : {c_no_gps:>8,}")

    lines += ["", "  TOTALS BY MEDIA CATEGORY", f"  {'Category':<12} {'Count':>8}", "  " + "─" * 24]
    for cat in ("image", "video", "audio", "document"):
        if cnt := metrics.cat_counts.get(cat, 0):
            lines.append(f"  {cat:<12} {cnt:>8,}")

    lines += ["", "  DATE FIELD USAGE  (source that provided the date)", f"  {'Field':<30} {'Files':>8}", "  " + "─" * 42]
    for field_name in DATE_PRIORITY:
        if c := metrics.field_counts.get(field_name, 0):
            flag = "  ← PRIMARY" if field_name in ("DateTimeOriginal", "MediaCreateDate") else ""
            lines.append(f"  {field_name:<30} {c:>8,}{flag}")

    lines += ["", "  BY EXTENSION", f"  {'Ext':<8} {'Total':>7} {'has_date':>9} {'no_date':>9} {'corrupted':>10}", "  " + "─" * 52]
    for ext in sorted(metrics.ext_counts):
        d = metrics.ext_counts[ext]
        t = sum(d.values())
        c = d.get("corrupted", 0) + d.get("missing", 0)
        lines.append(f"  {ext:<8} {t:>7,} {d.get('has_date', 0):>9,} {d.get('no_date', 0):>9,} {c:>10,}")

    lines += [
        "", "  OUTPUT FILES",
        f"  |- Full scan report        : {rm.p_all.name}",
        f"  |- Files without EXIF Date : {rm.p_nodate.name}",
        f"  │   — {rm.w_nodate.count:,} files have no usable date metadata",
        f"  |- Files without GPS       : {rm.p_nogps.name}",
        f"  │   — {rm.w_nogps.count:,} files have no GPS coordinates",
        f"  `- Corrupted files         : {rm.p_corrupt.name}",
        f"      — {rm.w_corrupt.count:,} files could not be read by ExifTool"
    ]
    return "\n".join(lines)


# ----------------------------------------------------------------
#   SCAN ORCHESTRATION
# ----------------------------------------------------------------

def process_batch_worker(batch: list[Path], et_pool: queue.Queue) -> list[tuple[FileResult, dict[str, Any] | None, bool]]:
    et: ExifToolProcess = et_pool.get()
    results = []
    try:
        rec_map = et.execute_batch(batch)
        transient_err = et.last_batch_transient_error
        # Barrier-sync stderr only if ExifTool omitted files from JSON output
        sync_s = 0.05 if (not transient_err and len(rec_map) < len(batch)) else 0.0
        corrupted_paths = set()
        for line in et.pop_stderr(sync_wait_s=sync_s):
            if "Error:" in line and " - " in line:
                err_path = line.split(" - ", 1)[1].strip()
                corrupted_paths.add(norm_path(err_path))

        for fpath in batch:
            key = norm_path(fpath)
            record = rec_map.get(key)
            if key in corrupted_paths:
                if record is None:
                    record = {}
                if not record.get("Error"):
                    record["Error"] = "Corrupted (Detected via stderr)"
            elif transient_err and record is None:
                record = {"Error": "ExifTool batch timed out or stream error (uncached)"}
            result = classify_record(record, fpath)
            should_cache = (not transient_err) or (norm_path(fpath) in rec_map)
            results.append((result, record, should_cache))
    finally:
        et_pool.put(et)
    return results

def run_scan(args: argparse.Namespace):
    log.info("[Pre-flight checks]")
    check_exiftool(args.exiftool)

    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    log.info("  Reports → %s", out)

    log.info("[1/3] Discovering files …")
    t0 = time.time()
    all_files, symlinks_skipped = discover_files(args.scan_dir, args.output_dir)
    total = len(all_files)

    if symlinks_skipped > 0:
        log.info("  Found %s target files (skipped %s symlinks)  (%.1fs)", f"{total:,}", f"{symlinks_skipped:,}", time.time() - t0)
    else:
        log.info("  Found %s target files  (%.1fs)", f"{total:,}", time.time() - t0)

    if total == 0:
        log.info("  No media files found under %r. Exiting.", args.scan_dir)
        return

    # ── Scan cache: load persisted ExifTool results from previous runs ──
    cache = ScanCache()
    cache.load()

    # Split discovered files: cache hits bypass ExifTool entirely unless --fresh-metadata is set.
    cached_items:   list[tuple[Path, dict]] = []
    uncached_files: list[Path] = []
    if getattr(args, "fresh_metadata", False):
        uncached_files = list(all_files)
        log.info(
            "  Fresh metadata mode: bypassing scan cache and extracting all %s files",
            f"{len(uncached_files):,}",
        )
    else:
        for f in all_files:
            hit = cache.get(f)
            if hit is not None:
                cached_items.append((f, hit))
            else:
                uncached_files.append(f)

    if cached_items:
        log.info(
            "  Cache: %s hits (skipping ExifTool), %s misses (will scan)",
            f"{len(cached_items):,}",
            f"{len(uncached_files):,}",
        )

    log.info("[2/3] Extracting metadata …")
    batch_count = -(-len(uncached_files) // args.batch_size) if uncached_files else 0
    log.info("  Batch size: %d  →  %s batches", args.batch_size, f"{batch_count:,}")
    log.info("  Workers: %d", args.workers)
    if not args.quiet:
        print()

    metrics = ScanMetrics()
    t_scan = time.time()
    processed = 0
    all_results: list[FileResult] = []

    et_pool = queue.Queue()
    workers_list: list[ExifToolProcess] = []
    with ExitStack() as stack:
        rm = stack.enter_context(ReportManager(out, quiet=args.quiet))
        for _ in range(args.workers):
            et = ExifToolProcess(args.exiftool, args.batch_timeout)
            stack.enter_context(et)
            et_pool.put(et)
            workers_list.append(et)

        # ── Unified extraction progress (replaying cache + ExifTool workers) ──
        with Progress(
            TextColumn("[cyan]  Extracting"),
            BarColumn(bar_width=40),
            TextColumn("[cyan]{task.percentage:>3.1f}%"),
            TextColumn("[dim]{task.completed}/{task.total}[/dim]"),
            console=console,
            transient=True
        ) as progress:
            task = progress.add_task("Extracting", total=total)
            for _fpath, cached_dict in cached_items:
                result = FileResult(**cached_dict)
                metrics.record(result, None)
                all_results.append(result)
                processed += 1
                if processed % 1000 == 0 or processed == total:
                    progress.update(task, completed=processed)

            # ── ExifTool path — only for new/changed files ──
            if uncached_files:
                executor = concurrent.futures.ThreadPoolExecutor(max_workers=args.workers)
                futures = []
                for batch_start in range(0, len(uncached_files), args.batch_size):
                    batch = uncached_files[batch_start : batch_start + args.batch_size]
                    futures.append(executor.submit(process_batch_worker, batch, et_pool))

                try:
                    for future in concurrent.futures.as_completed(futures):
                        batch_results = future.result()
                        for result, record, should_cache in batch_results:
                            metrics.record(result, record)
                            all_results.append(result)
                            # Skip caching synthetic timeout/stream failures
                            if should_cache and not SHUTDOWN_FLAG.is_set():
                                cache.put(Path(result.filepath), result.to_dict())

                        processed += len(batch_results)
                        progress.update(task, completed=processed)
                except KeyboardInterrupt:
                    SHUTDOWN_FLAG.set()
                    for f in futures:
                        f.cancel()
                    for w in workers_list:
                        w.stop(force=True)
                    executor.shutdown(wait=False, cancel_futures=True)
                    print("\n  [Interrupted] Stopping workers & saving cache...", flush=True)
                    # Save whatever we have so far before exiting
                    cache.log_stats()
                    cache.save()
                    raise
                else:
                    executor.shutdown(wait=True)

        # Emit CSV rows in canonical path order regardless of cache state or worker completion timing
        all_results.sort(key=lambda r: os.path.normcase(r.filepath))
        for result in all_results:
            rm.route_record(result)
        rm.flush()

    scan_elapsed = time.time() - t_scan

    log.info("  Scan complete in %.0fs (%.1f min).", scan_elapsed, scan_elapsed/60)

    # Persist cache to disk (only writes if new results were added)
    cache.log_stats()
    cache.save()

    log.info("[3/3] Writing summary …")
    summary = build_summary(total, metrics, rm, args.scan_dir, scan_elapsed, symlinks_skipped)
    if not args.quiet:
        print(f"\n{summary}\n")

    rm.p_summary.write_text(summary + "\n", encoding="utf-8")
    pct_nodate = (rm.w_nodate.count / total * 100) if total else 0.0
    pct_nogps = (rm.w_nogps.count / total * 100) if total else 0.0

    console.print(f"  [bold green]✔ [/] Extracted metadata across [cyan]{total:,}[/] files: [bold yellow]{len(uncached_files):,}[/] newly extracted in [dim]{scan_elapsed:.1f}s[/]: [cyan]{rm.p_all.name}[/]")
    console.print(f"  [bold green]✔ [/] Files without EXIF date: [bold yellow]{rm.w_nodate.count:,}[/] files — [bold yellow]{pct_nodate:.1f}%[/]: [cyan]{rm.p_nodate.name}[/]")
    console.print(f"  [bold green]✔ [/] Files without GPS coordinates: [bold yellow]{rm.w_nogps.count:,}[/] files — [bold yellow]{pct_nogps:.1f}%[/]: [cyan]{rm.p_nogps.name}[/]")
    if rm.w_corrupt.count > 0:
        console.print(f"  [bold red]✖ [/] Corrupted files: [bold red]{rm.w_corrupt.count:,}[/] files found: [cyan]{rm.p_corrupt.name}[/]")
    else:
        console.print(f"  [bold green]✔ [/] Corrupted files: [bold green]0[/] corrupted files found")


# ----------------------------------------------------------------
#   CLI
# ----------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description=f"Media Metadata Scanner v{VERSION} — scan media files for date and GPS metadata.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    script_dir = os.path.dirname(os.path.abspath(__file__))
    default_output = os.path.join(os.path.dirname(script_dir), "reports")
    p.add_argument("--scan-dir", default=r"D:\RClone - Active", help="Root directory to scan (default: %(default)s)")
    p.add_argument("--output-dir", default=default_output, help="Directory for report files (default: %(default)s)")
    p.add_argument("--exiftool", default="exiftool", help="ExifTool executable or full path")
    p.add_argument("--batch-size", type=int, default=500, help="Files per ExifTool batch")
    p.add_argument("--batch-timeout", type=int, default=120, help="Per-batch read timeout in seconds")
    p.add_argument("--workers", type=int, default=min(8, (os.cpu_count() or 1)), help="Number of concurrent ExifTool processes")
    p.add_argument("--fresh-metadata", action="store_true", help="Ignore scan cache and re-extract metadata for the full library")
    p.add_argument("-v", "--verbose", action="store_true", help="Enable debug-level logging")
    p.add_argument("-q", "--quiet", action="store_true", help="Suppress informational messages")
    return p.parse_args()


def setup_logging(verbose: bool, quiet: bool):
    if verbose: level = logging.DEBUG
    elif quiet: level = logging.WARNING
    else: level = logging.INFO
    
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    log.setLevel(level)
    
    if log.hasHandlers():
        log.handlers.clear()
        
    log.addHandler(handler)


def main():
    args = parse_args()
    setup_logging(args.verbose, args.quiet)
    try:
        run_scan(args)
    except KeyboardInterrupt:
        print("\n\n  [Interrupted] Partial CSV results are already on disk.")
        sys.exit(130)


if __name__ == "__main__":
    main()
