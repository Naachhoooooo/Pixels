#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project Pixels: Workflow Pipeline Orchestrator v4.0

Executes the 6-stage memory analysis, cataloging, anomaly detection,
cryptographic verification, and reporting pipeline end-to-end.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Optional
from typing_extensions import Annotated
import typer
from rich.console import Console

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass

console = Console(force_terminal=True)

app = typer.Typer(
    rich_markup_mode="rich",
    context_settings={"help_option_names": ["-h", "--help"]},
    help=(
        "[bold cyan]Project Pixels Pipeline Orchestrator[/bold cyan]\n\n"
        "Executes metadata extraction, folder indexing, E1-E7 anomaly detection,\n"
        "cryptographic verification, HTML Analyst Console generation, and risk heatmaps."
    ),
)


def locate_newest_scan(output_dir: str, start_time: float) -> str:
    """
    Locates the newest scan full *.csv file within the output directory.
    Filters for files modified after the script's start_time, falling back
    to the latest file overall if none match.
    """
    if not os.path.isdir(output_dir):
        raise FileNotFoundError(f"Output directory does not exist: {output_dir}")

    candidates = []
    for entry in os.scandir(output_dir):
        if entry.is_file() and (
            entry.name in ("Scan Report - Full Library.csv", "Scan - Full.csv", "scan full.csv")
            or entry.name.startswith(("Scan Report - Full Library ", "Scan - Full ", "scan full ", "scan_full_"))
        ) and entry.name.endswith(".csv"):
            mtime = entry.stat().st_mtime
            candidates.append((mtime, entry.path))

    if not candidates:
        raise FileNotFoundError(f"No scan full *.csv report files found in: {output_dir}")

    recent_candidates = [c for c in candidates if c[0] >= start_time - 5.0]
    if recent_candidates:
        recent_candidates.sort(key=lambda x: x[0], reverse=True)
        return recent_candidates[0][1]

    candidates.sort(key=lambda x: x[0], reverse=True)
    return candidates[0][1]


def _atomic_write_json(target_path: Path, data: object):
    """Writes validated JSON atomically via temp file + os.replace."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(target_path.parent),
            prefix=f".{target_path.stem}_",
            suffix=".tmp",
            delete=False,
        ) as tf:
            tmp_path = Path(tf.name)
            json.dump(data, tf, indent=2, ensure_ascii=False)
            tf.flush()
            os.fsync(tf.fileno())
        os.replace(tmp_path, target_path)
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except Exception:
                pass


def _import_downloads_json(script_dir: str, pattern: str, target_filename: str, label: str):
    """Validates and atomically imports the newest matching JSON from Downloads."""
    downloads_dir = Path.home() / "Downloads"
    if not downloads_dir.exists():
        return
    target_path = Path(script_dir) / target_filename

    candidates = list(downloads_dir.glob(pattern))
    if not candidates:
        return

    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    newest = candidates[0]

    try:
        raw_text = newest.read_text(encoding="utf-8")
        parsed = json.loads(raw_text)
        if not isinstance(parsed, dict):
            raise ValueError(f"Expected JSON object in {newest.name}, got {type(parsed).__name__}")
        _atomic_write_json(target_path, parsed)
        console.print(f"  [bold green]✔[/] Auto-imported updated {label}: [cyan]{newest.name}[/]")
        for c in candidates:
            try:
                c.unlink()
            except Exception:
                pass
    except Exception as e:
        console.print(f"  [bold yellow]⚠[/] Failed to import {label} from Downloads ({newest.name}): {e}")


def update_triage_state(script_dir: str):
    """Checks the user's Downloads folder for exported triage states and updates the local copy."""
    _import_downloads_json(script_dir, "triage_state*.json", "triage_state.json", "triage state")


def update_manifest_state(script_dir: str):
    """Checks the user's Downloads folder for exported manifest and updates the local copy."""
    _import_downloads_json(script_dir, "manifest*.json", "manifest.json", "manifest")


def cleanup_old_reports(output_dir: str):
    """Deletes previous report files and folders in the output directory."""
    if not os.path.exists(output_dir):
        return
    for entry in os.scandir(output_dir):
        try:
            if entry.is_dir() and entry.name.startswith("report generated "):
                shutil.rmtree(entry.path)
            elif entry.is_file():
                lname = entry.name.lower()
                if (lname.startswith("scan ") or lname.startswith("scan_") or
                    lname.startswith("anomaly report") or lname.startswith("anomaly_report") or
                    lname.startswith("folder verification") or lname.startswith("heatmap") or
                    lname.startswith("folder ") or lname.startswith("folders ") or lname.startswith("folders_")):
                    os.unlink(entry.path)
        except Exception as e:
            console.print(f"  [bold yellow]⚠[/] Could not delete {entry.path}: {e}")





def rotate_thumbnail_caches(script_dir: str):
    """Clears thumbnail caches across anomaly and folderizer while preserving scan_manifest.json."""
    project_root = Path(script_dir).parent
    targets = [
        (project_root / "cache" / "anomaly", (".jpg", ".jpeg", ".png", ".webp")),
        (project_root / "cache" / "folderizer", (".jpg", ".jpeg", ".png", ".webp", ".mp4")),
    ]
    total_removed = 0
    for cache_dir, exts in targets:
        if not cache_dir.is_dir():
            continue
        for entry in os.scandir(cache_dir):
            if entry.is_file() and entry.name.lower().endswith(exts):
                try:
                    os.unlink(entry.path)
                    total_removed += 1
                except OSError:
                    pass
    console.print(f"  [bold cyan]↻[/] Rotated thumbnail caches: cleared [yellow]{total_removed}[/] cached file(s) (scan_manifest.json preserved)")


def repair_folderizer_cache_hygiene(script_dir: str):
    """Removes 0-byte, temp, or corrupt cached media in cache/folderizer without wiping healthy entries."""
    folderizer_cache = Path(script_dir).parent / "cache" / "folderizer"
    if not folderizer_cache.is_dir():
        return
    try:
        from PIL import Image
    except ImportError:
        Image = None

    cleaned = 0
    for entry in os.scandir(folderizer_cache):
        if not entry.is_file():
            continue
        lname = entry.name.lower()
        remove = False
        try:
            if ".tmp." in lname or entry.stat().st_size == 0:
                remove = True
            elif Image is not None and lname.endswith((".jpg", ".jpeg", ".png", ".webp")):
                try:
                    with Image.open(entry.path) as im:
                        im.load()
                except Exception:
                    remove = True
            if remove:
                os.unlink(entry.path)
                cleaned += 1
        except OSError:
            pass
    if cleaned:
        console.print(f"  [bold cyan]🛠[/] Cleaned [yellow]{cleaned}[/] broken/temp cache file(s) in [dim]cache/folderizer[/]")


def _run_stage(cmd: list[str]) -> None:
    """Runs a pipeline stage subprocess with fast Ctrl+C termination support."""
    proc = subprocess.Popen(cmd, shell=False)
    try:
        while True:
            try:
                ret = proc.wait(timeout=0.25)
                if ret != 0:
                    if ret == 130:
                        raise KeyboardInterrupt
                    raise subprocess.CalledProcessError(ret, cmd)
                return
            except subprocess.TimeoutExpired:
                continue
    except KeyboardInterrupt:
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=1.5)
            except Exception:
                try:
                    proc.kill()
                    proc.wait(timeout=1.0)
                except Exception:
                    pass
        raise


def _sync_report_creation_times(output_dir: str) -> None:
    """Ensure Windows CreationTime matches LastWriteTime (defeats NTFS file tunneling)."""
    if os.name != "nt" or not os.path.isdir(output_dir):
        return
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        GENERIC_WRITE = 0x40000000
        FILE_SHARE_READ = 0x00000001
        FILE_SHARE_WRITE = 0x00000002
        OPEN_EXISTING = 3
        FILE_ATTRIBUTE_NORMAL = 0x80
        INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value

        for entry in os.scandir(output_dir):
            if not entry.is_file():
                continue
            mtime_ns = entry.stat().st_mtime_ns
            # Windows FILETIME: 100-ns intervals since 1601-01-01
            ft_val = (mtime_ns // 100) + 116444736000000000
            ft = wintypes.FILETIME(ft_val & 0xFFFFFFFF, ft_val >> 32)
            handle = kernel32.CreateFileW(
                entry.path,
                GENERIC_WRITE,
                FILE_SHARE_READ | FILE_SHARE_WRITE,
                None,
                OPEN_EXISTING,
                FILE_ATTRIBUTE_NORMAL,
                None,
            )
            if handle != INVALID_HANDLE_VALUE:
                try:
                    kernel32.SetFileTime(handle, ctypes.byref(ft), None, ctypes.byref(ft))
                finally:
                    kernel32.CloseHandle(handle)
    except Exception:
        pass


def run_pipeline(args):
    start_time = time.time()

    os.makedirs(args.output_dir, exist_ok=True)
    cleanup_old_reports(args.output_dir)

    script_dir = os.path.dirname(os.path.abspath(__file__))
    data_dir = os.path.join(script_dir, "data")

    # Header Text
    console.print(f"[bold cyan]PROJECT PIXELS[/] [dim]│[/] [bold white]Forensic Memory & Anomaly Pipeline[/] [dim]v4.0[/]")
    console.print(f"[dim]Library Target :[/] [green]{args.scan_dir}[/]")
    console.print(f"[dim]Reports Output :[/] [cyan]{args.output_dir}[/]")

    if getattr(args, "rotate_cache", False):
        rotate_thumbnail_caches(script_dir)
    elif getattr(args, "thumbnail_repair", False):
        repair_folderizer_cache_hygiene(script_dir)

    # Auto-import triage state and manifest from Downloads
    update_triage_state(data_dir)
    update_manifest_state(data_dir)

    custom_anomaly_report = bool(args.anomaly_report)
    if not args.anomaly_report:
        args.anomaly_report = os.path.join(args.output_dir, "Anomaly Report - Findings.csv")

    scanner_path = os.path.join(script_dir, "metadata_scanner.py")
    detector_path = os.path.join(script_dir, "anomaly_engine.py")
    generator_path = os.path.join(script_dir, "html_generator.py")
    verifier_path = os.path.join(script_dir, "folder_verification.py")
    indexer_path = os.path.join(script_dir, "folder_indexer.py")
    state_file = os.path.join(data_dir, "triage_state.json")

    # ── Step 1: Media Metadata Scanner ─────────────────────────────
    t_stage = time.time()
    console.print("\n[bold cyan]● Step 1/4[/] [bold white]Media Metadata Extraction[/]")
    scan_cmd = [
        sys.executable, scanner_path,
        "--scan-dir", args.scan_dir,
        "--output-dir", args.output_dir,
        "--exiftool", args.exiftool,
    ]
    if args.workers is not None:
        scan_cmd.extend(["--workers", str(args.workers)])
    if getattr(args, "fresh_metadata", False):
        scan_cmd.append("--fresh-metadata")
        console.print("  [dim]Fresh metadata mode enabled: bypassing scan cache for full library[/]")
    if args.verbose:
        scan_cmd.append("-v")
    else:
        scan_cmd.append("-q")

    _run_stage(scan_cmd)

    try:
        scan_file = locate_newest_scan(args.output_dir, start_time)
    except Exception as e:
        console.print(f"  [bold red]✖ Failed to locate scan report: {e}[/]")
        raise typer.Exit(code=1)

    # ── Step 2: Anomaly Detection ──────────────────────────────────
    t_stage = time.time()
    console.print("\n[bold cyan]● Step 2/4[/] [bold white]Forensic Anomaly Detection (E1–E7)[/]")
    detect_cmd = [
        sys.executable, detector_path,
        scan_file,
        "-o", args.anomaly_report,
        "--gap-hours", str(args.gap_hours),
        "--state-file", state_file,
    ]
    if args.verbose:
        detect_cmd.append("-v")

    _run_stage(detect_cmd)

    # ── Step 3: Folder Catalog Indexing & Verification ─────────────
    t_stage = time.time()
    console.print("\n[bold cyan]● Step 3/4[/] [bold white]Folder Verification[/]")
    index_cmd = [
        sys.executable, indexer_path,
        "--scan-file", str(scan_file),
        "--output-dir", args.output_dir,
        "--root-dir", args.scan_dir,
    ]
    _run_stage(index_cmd)

    verification_html_out = os.path.join(args.output_dir, "Folder Report - Verification.html")
    ver_cmd = [
        sys.executable, verifier_path,
        "--scan-dir", args.scan_dir,
        "-o", verification_html_out,
        "--manifest", os.path.join(data_dir, "manifest.json")
    ]
    if not args.verbose:
        ver_cmd.append("-q")

    _run_stage(ver_cmd)

    # ── Step 4: HTML Analyst Console & Integrated Risk Heatmap ─────────
    t_stage = time.time()
    console.print("\n[bold cyan]● Step 4/4[/] [bold white]Anomalies Report & Risk Heatmap Dashboard[/]")
    html_out = (
        str(Path(args.anomaly_report).with_suffix(".html"))
        if custom_anomaly_report
        else os.path.join(args.output_dir, "Anomaly Report - Dashboard.html")
    )
    gen_cmd = [
        sys.executable, generator_path,
        "-i", args.anomaly_report,
        "-o", html_out,
        "--state-file", state_file,
        "--scan-file", str(scan_file),
    ]
    if getattr(args, "rotate_cache", False):
        gen_cmd.append("--rotate-cache")
    if getattr(args, "thumbnail_repair", False):
        gen_cmd.append("--thumbnail-repair")
    if not args.verbose and not getattr(args, "thumbnail_repair", False):
        gen_cmd.append("-q")

    _run_stage(gen_cmd)
    console.print(f"  [bold green]✔ [/] Anomalies & Risk Heatmap dashboard generated in [dim]{time.time() - t_stage:.1f}s[/]: [cyan]{Path(html_out).name}[/]")

    # ── Pipeline Finalization ───────────────────────────────────────
    _sync_report_creation_times(args.output_dir)
    total_elapsed = time.time() - start_time
    console.print(f"\n[bold green]✔ [/] All pipeline operations finalized successfully in {total_elapsed:.1f}s.\n")


@app.command(
    epilog=(
        "[bold cyan]Examples:[/bold cyan]\n\n"
        "  • [bold]python run.py[/bold] — Run full pipeline with cached metadata & thumbnails\n\n"
        "  • [bold]python run.py --rotate-cache[/bold] — Regenerate all thumbnails (fresh random video frames)\n\n"
        "  • [bold]python run.py --thumbnail-repair[/bold] — Verify required thumbnails, create missing ones, and repair corrupt/undersized entries\n\n"
        "  • [bold]python run.py --fresh-metadata[/bold] — Re-extract EXIF/QuickTime metadata for every file\n\n"
        "  • [bold]python run.py --workers 8 -v[/bold] — Use 8 ExifTool workers with debug logging"
    )
)
def run(
    scan_dir: Annotated[str, typer.Option("--scan-dir", metavar="DIR", rich_help_panel="Target & Paths", help="Root directory containing media to scan")] = r"D:\RClone - Active",
    output_dir: Annotated[str, typer.Option("--output-dir", metavar="DIR", rich_help_panel="Target & Paths", help="Directory to save scan results and reports")] = str(Path(__file__).parent.parent / "reports"),
    anomaly_report: Annotated[Optional[str], typer.Option("--anomaly-report", metavar="FILE", rich_help_panel="Target & Paths", help="Custom output path for the CSV anomaly report")] = None,
    rotate_cache: Annotated[bool, typer.Option("--rotate-cache", rich_help_panel="Cache & Freshness", help="Clear thumbnail caches and regenerate fresh thumbnails (new random video frames)")] = False,
    thumbnail_repair: Annotated[bool, typer.Option("--thumbnail-repair", rich_help_panel="Cache & Freshness", help="Verify all required media thumbnails, create missing ones, repair corrupt entries, and adapt legacy sizes")] = False,
    fresh_metadata: Annotated[bool, typer.Option("--fresh-metadata", rich_help_panel="Cache & Freshness", help="Bypass scan cache and re-extract metadata for the full library")] = False,
    gap_hours: Annotated[float, typer.Option("--gap-hours", metavar="HOURS", rich_help_panel="Analysis & Performance", help="Hour gap threshold for E6 sequence break detection")] = 4.0,
    exiftool: Annotated[str, typer.Option("--exiftool", metavar="PATH", rich_help_panel="Analysis & Performance", help="ExifTool executable name or full path")] = "exiftool",
    workers: Annotated[Optional[int], typer.Option("--workers", metavar="N", rich_help_panel="Analysis & Performance", help="Concurrent ExifTool processes [dim](default: auto)[/dim]")] = None,
    verbose: Annotated[bool, typer.Option("--verbose", "-v", rich_help_panel="Diagnostics", help="Enable debug-level logging across all scripts")] = False,
):
    """
    [bold cyan]Pixels Pipeline Orchestrator[/bold cyan]

    Run the full media metadata scan, anomaly detection, and HTML dashboard generation pipeline sequentially.
    """
    class _Args:
        pass
    args = _Args()
    args.scan_dir = scan_dir
    args.output_dir = output_dir
    args.anomaly_report = anomaly_report
    args.gap_hours = gap_hours
    args.exiftool = exiftool
    args.workers = workers
    args.rotate_cache = rotate_cache
    args.thumbnail_repair = thumbnail_repair
    args.fresh_metadata = fresh_metadata
    args.verbose = verbose
    try:
        run_pipeline(args)
    except KeyboardInterrupt:
        console.print("\n[bold yellow]✖ Pipeline interrupted by user (Ctrl+C).[/]")
        raise typer.Exit(code=130)


if __name__ == "__main__":
    try:
        app()
    except KeyboardInterrupt:
        console.print("\n[bold yellow]✖ Pipeline interrupted by user (Ctrl+C).[/]")
        sys.exit(130)
