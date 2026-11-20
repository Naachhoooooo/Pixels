#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "rich>=13.7.0",
#     "typer>=0.12.0",
#     "typing-extensions>=4.10.0",
# ]
# ///
r"""
Storage Telemetry Scanner v2.0.0 (Production Release)

High-performance iterative directory scanner aggregating file counts, byte volumes,
and storage percentage distribution using os.scandir cached filesystem metadata.

USAGE
-----
  uv run get_extensions.py [OPTIONS] <directory>
  python get_extensions.py [OPTIONS] <directory>

EXAMPLES
--------
  # Standard scan of storage library, sorted by disk volume (top 25 formats)
  uv run get_extensions.py "D:\RClone - Active"

  # Sort by file count instead of byte size, displaying top 50 extensions
  uv run get_extensions.py "D:\RClone - Active" --sort count --top 50

  # Scan current directory and export structured telemetry report to JSON
  uv run get_extensions.py . --json telemetry_report.json

  # Exclude custom directories from traversal (in addition to defaults)
  uv run get_extensions.py "D:\RClone - Active" -e .cache -e node_modules -e raw_archives

OPTIONS
-------
  DIRECTORY              Root directory path to scan (e.g. D:\RClone - Active)
  --sort, -s CRITERION   Sort results by 'size' or 'count' (default: size)
  --top, -n N            Limit table output to top N extensions (default: 25)
  --exclude, -e DIRS     Directory names to skip (defaults: .git, $RECYCLE.BIN, System Volume Information)
  --json FILE            Export full forensic telemetry report to a JSON file
  --help                 Show this help message and exit
"""

from collections import defaultdict, deque
from dataclasses import dataclass
import json
import os
from pathlib import Path
import time
from typing import Dict, List, Optional, Set
from typing_extensions import Annotated

import typer
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.table import Table

console = Console()
err_console = Console(stderr=True)

app = typer.Typer(
    rich_markup_mode="rich",
    add_completion=False,
    help="[bold cyan]Storage Telemetry Scanner[/bold cyan]  —  v2.0.0\n\n"
         "High-performance iterative directory scanner aggregating file counts and byte volumes.",
)


@dataclass
class ExtMetrics:
    count: int = 0
    bytes_total: int = 0


@dataclass
class ScanReport:
    metrics: Dict[str, ExtMetrics]
    files_scanned: int
    dirs_scanned: int
    access_errors: int
    elapsed_sec: float


def format_bytes(size: float) -> str:
    """Convert raw bytes to human-readable units safely."""
    for unit in ("B", "KB", "MB", "GB", "TB", "PB"):
        if size < 1024.0:
            return f"{size:,.2f} {unit}" if unit != "B" else f"{int(size):,} B"
        size /= 1024.0
    return f"{size:,.2f} EB"


def scan_directory(target_path: Path, exclude_dirs: Set[str]) -> ScanReport:
    """Iteratively scans directory tree using os.scandir for cached stat performance."""
    metrics: Dict[str, ExtMetrics] = defaultdict(ExtMetrics)
    files_scanned = 0
    dirs_scanned = 0
    access_errors = 0
    start_time = time.perf_counter()

    # Iterative stack avoids recursion depth limits on deep directory trees
    stack = deque([target_path])

    with Progress(
        SpinnerColumn(),
        TextColumn("[bold cyan]Scanning...[/bold cyan] {task.fields[files]:,} files | {task.fields[errors]} locked"),
        TimeElapsedColumn(),
        console=console,
        transient=True,
    ) as progress:
        task = progress.add_task("scan", files=0, errors=0)

        try:
            while stack:
                current_dir = stack.pop()
                dirs_scanned += 1

                try:
                    with os.scandir(current_dir) as it:
                        for entry in it:
                            try:
                                # Never follow symlinks to prevent infinite loops
                                if entry.is_dir(follow_symlinks=False):
                                    if entry.name not in exclude_dirs:
                                        stack.append(Path(entry.path))
                                elif entry.is_file(follow_symlinks=False):
                                    files_scanned += 1
                                    _, ext = os.path.splitext(entry.name)
                                    ext_key = ext.lower() if ext else "<no_ext>"

                                    # entry.stat() uses cached OS directory metadata on Windows/POSIX
                                    file_size = entry.stat(follow_symlinks=False).st_size
                                    item = metrics[ext_key]
                                    item.count += 1
                                    item.bytes_total += file_size

                                    if files_scanned % 2000 == 0:
                                        progress.update(task, files=files_scanned, errors=access_errors)
                            except OSError:
                                access_errors += 1
                except OSError:
                    access_errors += 1
                    progress.update(task, files=files_scanned, errors=access_errors)

        except KeyboardInterrupt:
            err_console.print("\n[bold yellow][!] Scan interrupted by user. Showing partial results.[/bold yellow]")

    elapsed = time.perf_counter() - start_time
    return ScanReport(
        metrics=dict(metrics),
        files_scanned=files_scanned,
        dirs_scanned=dirs_scanned,
        access_errors=access_errors,
        elapsed_sec=elapsed,
    )


def render_table(report: ScanReport, sort_by: str, limit: int) -> None:
    """Renders aligned telemetry table with percentage breakdowns."""
    if not report.metrics:
        console.print("[yellow]No files found.[/yellow]")
        return

    total_bytes = sum(m.bytes_total for m in report.metrics.values())

    # Sort either by total disk usage or file count
    sort_key = (lambda kv: kv[1].bytes_total) if sort_by == "size" else (lambda kv: kv[1].count)
    sorted_items = sorted(report.metrics.items(), key=sort_key, reverse=True)[:limit]

    table = Table(title="TELEMETRY: File Format Distribution", header_style="bold cyan")
    table.add_column("Extension", style="bold white")
    table.add_column("File Count", justify="right", style="yellow")
    table.add_column("Total Size", justify="right", style="green")
    table.add_column("% of Volume", justify="right", style="dim")

    for ext, data in sorted_items:
        pct = (data.bytes_total / total_bytes * 100) if total_bytes > 0 else 0.0
        table.add_row(
            ext,
            f"{data.count:,}",
            format_bytes(data.bytes_total),
            f"{pct:.1f}%",
        )

    console.print(table)


@app.command()
def main(
    target: Annotated[
        Path,
        typer.Argument(
            metavar="DIRECTORY",
            exists=True,
            file_okay=False,
            dir_okay=True,
            readable=True,
            resolve_path=True,
            help="Root directory path to scan [dim](e.g. D:\\RClone - Active)[/dim]",
        ),
    ],
    sort_by: Annotated[
        str,
        typer.Option(
            "--sort",
            "-s",
            metavar="CRITERION",
            help="Sort results by [bold green]'size'[/bold green] or [bold green]'count'[/bold green] [dim](default: size)[/dim]",
        ),
    ] = "size",
    top: Annotated[
        int,
        typer.Option(
            "--top",
            "-n",
            metavar="N",
            help="Limit table output to top N extensions [dim](default: 25)[/dim]",
        ),
    ] = 25,
    exclude: Annotated[
        Optional[List[str]],
        typer.Option(
            "--exclude",
            "-e",
            metavar="DIRS",
            help="Directory names to skip [dim](defaults: .git, $RECYCLE.BIN, System Volume Information)[/dim]",
        ),
    ] = None,
    json_out: Annotated[
        Optional[Path],
        typer.Option(
            "--json",
            metavar="FILE",
            help="Export full forensic telemetry report to a JSON file",
        ),
    ] = None,
) -> None:
    """
    [bold cyan]Storage Telemetry Scanner (Production Grade)[/bold cyan]

    Analyze file type and volume distribution across local or network storage media.
    """
    exclude_set = set(exclude) if exclude else {".git", "$RECYCLE.BIN", "System Volume Information"}

    console.print(f"\n[bold cyan]=== Storage Telemetry Scanner ===[/bold cyan]")
    console.print(f"[dim]Target: {target}[/dim]\n")

    report = scan_directory(target, exclude_set)

    console.print(
        f"[bold green][✓] Scan complete.[/bold green] "
        f"[dim]Processed {report.files_scanned:,} files across {report.dirs_scanned:,} dirs "
        f"in {report.elapsed_sec:.2f}s (Skipped/Locked: {report.access_errors:,}).[/dim]\n"
    )

    render_table(report, sort_by=sort_by.lower(), limit=top)

    if json_out:
        payload = {
            "target": str(target),
            "files_scanned": report.files_scanned,
            "dirs_scanned": report.dirs_scanned,
            "access_errors": report.access_errors,
            "elapsed_sec": round(report.elapsed_sec, 3),
            "extensions": {
                k: {"count": v.count, "bytes": v.bytes_total}
                for k, v in report.metrics.items()
            },
        }
        json_out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        console.print(f"\n[bold cyan]Saved JSON telemetry to:[/bold cyan] {json_out}")


if __name__ == "__main__":
    app()
