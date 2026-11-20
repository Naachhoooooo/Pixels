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
RClone Tree Report Generator v2.3.0 (Production Release)

Generates structured, size-annotated file tree reports directly from any RClone cloud remote
with streaming lsjson parsing, concurrent stderr drain (zero pipe deadlocks),
dynamic cloud hash discovery, and timeout controls.

USAGE
-----
  uv run rclone_tree_report.py [OPTIONS] <remote:folder>
  python rclone_tree_report.py [OPTIONS] <remote:folder>

EXAMPLES
--------
  # Standard cloud tree report for a Google Drive remote (extracts cloud MD5 hashes)
  uv run rclone_tree_report.py "GDrive:RClone - Active"

  # Fast structure scan without fetching cloud hashes
  uv run rclone_tree_report.py "GDrive:RClone - Active" --no-hash

  # Query OneDrive or Dropbox with specific hash algorithms
  uv run rclone_tree_report.py "OneDrive:Photos" --hash-type quickxor
  uv run rclone_tree_report.py "Dropbox:Backups" --hash-type dropbox

  # Save formatted tree report directly to file with custom network timeout
  uv run rclone_tree_report.py "s3:mybucket/assets" --output cloud_tree.txt --timeout 120

  # Filter folders/extensions at the cloud API level and export machine-readable JSON
  uv run rclone_tree_report.py "GDrive:Archive" --exclude-dir raw_dumps --exclude-ext .tmp --export-json -o tree.json

OPTIONS
-------
  REMOTE                 Target rclone remote (e.g. GDrive:RClone - Active)
  --output, -o FILE      Save report to FILE (default: print to stdout)
  --no-hash              Skip cloud hash retrieval (faster fetch)
  --hash-type TYPE       Cloud hash algorithm to extract (default: md5)
  --exclude-dir DIRS     Directory names to skip at cloud level (repeatable or space/comma-separated)
  --exclude-ext EXTS     Extensions to skip at cloud level (e.g. .tmp .log)
  --export-json          Export raw tree hierarchy as JSON instead of formatted text
  --precision N          Decimal places for file and folder sizes (default: 5)
  --rclone PATH          Custom path to rclone binary (default: rclone)
  --timeout SEC          Timeout in seconds for rclone fetch process
  --help                 Show this help message and exit
"""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import threading
import time
from typing import Any, Dict, Iterator, List, Optional, Set, Tuple
from typing_extensions import Annotated

import typer

# ─────────────────────────────────────────────
#  Terminal & Encoding Setup
# ─────────────────────────────────────────────

def _init_streams() -> None:
    """Ensure UTF-8 output and enable ANSI escape sequences on Windows."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    if os.name == "nt":
        os.system("")


_init_streams()

IS_STDERR_TTY = sys.stderr.isatty() and os.environ.get("NO_COLOR") is None
RED    = "\033[91m" if IS_STDERR_TTY else ""
GREEN  = "\033[92m" if IS_STDERR_TTY else ""
YELLOW = "\033[93m" if IS_STDERR_TTY else ""
BLUE   = "\033[94m" if IS_STDERR_TTY else ""
RST    = "\033[0m"  if IS_STDERR_TTY else ""

SPINNER_FRAMES = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
BAR_FILL       = "█"
BAR_EMPTY      = "░"
BAR_WIDTH      = 15

_spinner_idx   = 0
_last_line_len = 0


# ─────────────────────────────────────────────
#  Progress Display
# ─────────────────────────────────────────────

def _term_width() -> int:
    return shutil.get_terminal_size(fallback=(100, 24)).columns


def _spin() -> str:
    global _spinner_idx
    frame = SPINNER_FRAMES[_spinner_idx % len(SPINNER_FRAMES)]
    _spinner_idx += 1
    return frame


def _bar(pct: float, width: int = BAR_WIDTH) -> str:
    filled = max(0, min(width, int(width * pct / 100)))
    return f"{BLUE}{BAR_FILL * filled}{RST}{BAR_EMPTY * (width - filled)}"


def _fmt_elapsed(seconds: float) -> str:
    s = max(0, int(seconds))
    if s < 60:
        return f"{s}s"
    m, s = divmod(s, 60)
    if m < 60:
        return f"{m}m {s:02d}s"
    h, m = divmod(m, 60)
    return f"{h}h {m:02d}m {s:02d}s"


def _fmt_bytes(b: int) -> str:
    if b < 1_024:
        return f"{b} B"
    if b < 1_048_576:
        return f"{b / 1_024:.1f} KB"
    if b < 1_073_741_824:
        return f"{b / 1_048_576:.1f} MB"
    return f"{b / 1_073_741_824:.2f} GB"


def _erase_line() -> None:
    global _last_line_len
    if not IS_STDERR_TTY:
        return
    sys.stderr.write("\r" + " " * _last_line_len + "\r\033[K")
    sys.stderr.flush()
    _last_line_len = 0


def _write_progress(line: str) -> None:
    global _last_line_len
    if not IS_STDERR_TTY:
        return
    tw = _term_width() - 1
    sys.stderr.write("\r" + line + "\033[K")
    sys.stderr.flush()
    _last_line_len = tw


def _done_line(icon: str, msg: str) -> None:
    _erase_line()
    sys.stderr.write(f"  {icon}  {msg}\n")
    sys.stderr.flush()


def progress_indeterminate(label: str, files: int, rx_bytes: int, elapsed: float) -> None:
    if not IS_STDERR_TTY:
        return
    spin     = f"{BLUE}{_spin()}{RST}"
    rate     = files / elapsed if elapsed > 0.1 else 0
    rate_str = f"{rate:,.0f}/s" if rate > 0 else "—"
    line = (
        f"  {spin}  {BLUE}{label:<9}{RST}"
        f"  {YELLOW}{files:,}{RST} files"
        f" | {YELLOW}{_fmt_bytes(rx_bytes)}{RST} rx"
        f" | {_fmt_elapsed(elapsed)}"
        f" | {YELLOW}{rate_str}{RST}"
    )
    _write_progress(line)


def progress_determinate(label: str, done: int, total: int, elapsed: float, extra: str = "") -> None:
    if not IS_STDERR_TTY:
        return
    pct     = (done / total * 100) if total > 0 else 100.0
    spin    = f"{BLUE}{_spin()}{RST}" if done < total else f"{GREEN}✔{RST}"
    bar     = _bar(pct)
    el_str  = _fmt_elapsed(elapsed)
    eta_str = ""
    if 0 < done < total and elapsed > 0.05:
        rate      = done / elapsed
        remaining = (total - done) / rate if rate > 0 else 0
        eta_str   = f" | ETA {_fmt_elapsed(remaining)}"
    line = (
        f"  {spin}  {BLUE}{label:<9}{RST}"
        f" [{bar}]"
        f" {YELLOW}{pct:5.1f}%{RST}"
        f" {done:,}/{total:,}"
        f" | {el_str}{eta_str}{extra}"
    )
    _write_progress(line)


def _normalize_filter_list(items: Optional[List[str]]) -> List[str]:
    """Support repeatable flags, comma-separated, and space-separated tokens."""
    if not items:
        return []
    result: List[str] = []
    for item in items:
        for token in item.replace(",", " ").split():
            cleaned = token.strip()
            if cleaned and cleaned not in result:
                result.append(cleaned)
    return result


# ─────────────────────────────────────────────
#  Phase 1 — rclone Streamed Fetcher
# ─────────────────────────────────────────────

def fetch_entries(
    remote: str,
    rclone_bin: str,
    include_hash: bool,
    exclude_dirs: List[str],
    exclude_exts: List[str],
    timeout: Optional[int] = None,
) -> List[Dict[str, Any]]:
    cmd = [rclone_bin, "lsjson", remote, "--recursive", "--no-modtime"]
    if include_hash:
        cmd.append("--hash")

    for d in exclude_dirs:
        clean_d = d.strip("/")
        if clean_d:
            cmd.extend(["--exclude", f"{clean_d}/**", "--exclude", f"*/{clean_d}/**"])

    for e in exclude_exts:
        ext = e if e.startswith(".") else f".{e}"
        cmd.extend(["--exclude", f"*{ext}", "--exclude", f"*{ext.upper()}"])

    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except FileNotFoundError:
        sys.stderr.write(f"\n  {RED}✖{RST}  rclone binary not found at '{rclone_bin}'.\n")
        sys.stderr.write("     Install: https://rclone.org/install/ or pass --rclone /path/to/rclone\n\n")
        raise typer.Exit(code=1)
    except OSError as exc:
        sys.stderr.write(f"\n  {RED}✖{RST}  Failed to launch rclone: {exc}\n\n")
        raise typer.Exit(code=1)

    stderr_chunks: List[bytes] = []

    def _drain_stderr() -> None:
        assert proc.stderr is not None
        while True:
            data = proc.stderr.read(8192)
            if not data:
                break
            stderr_chunks.append(data)

    stderr_thread = threading.Thread(target=_drain_stderr, daemon=True)
    stderr_thread.start()

    chunks: List[bytes] = []
    bytes_rx = 0
    files_found = 0
    t_start = time.time()
    t_last_ui = 0.0
    CHUNK_SIZE = 65_536

    try:
        assert proc.stdout is not None
        while True:
            if timeout and (time.time() - t_start) > timeout:
                proc.kill()
                _erase_line()
                sys.stderr.write(f"\n  {RED}✖{RST}  rclone timed out after {timeout}s.\n\n")
                raise typer.Exit(code=1)

            chunk = proc.stdout.read(CHUNK_SIZE)
            if not chunk:
                break
            chunks.append(chunk)
            bytes_rx += len(chunk)
            text = chunk.decode("utf-8", errors="replace")
            files_found += text.count('"IsDir":false') + text.count('"IsDir": false')
            now = time.time()
            if now - t_last_ui >= 0.067:
                progress_indeterminate("Fetching", files_found, bytes_rx, now - t_start)
                t_last_ui = now

        progress_indeterminate("Fetching", files_found, bytes_rx, time.time() - t_start)
        proc.wait()
        stderr_thread.join(timeout=2.0)

    except KeyboardInterrupt:
        proc.terminate()
        try:
            proc.wait(timeout=3.0)
        except subprocess.TimeoutExpired:
            proc.kill()
        _erase_line()
        sys.stderr.write(f"\n\n  {YELLOW}[!]  Interrupted by user (Ctrl+C). Exiting...{RST}\n\n")
        raise typer.Exit(code=130)

    if proc.returncode != 0:
        _erase_line()
        err = b"".join(stderr_chunks).decode("utf-8", errors="replace").strip()
        sys.stderr.write(f"\n  {RED}✖{RST}  rclone failed (exit code {proc.returncode}):\n{err}\n\n")
        raise typer.Exit(code=proc.returncode or 1)

    raw = b"".join(chunks)
    try:
        entries = json.loads(raw.decode("utf-8")) if raw.strip() else []
    except json.JSONDecodeError as exc:
        _erase_line()
        sys.stderr.write(f"\n  {RED}✖{RST}  Failed to parse rclone JSON output: {exc}\n\n")
        raise typer.Exit(code=1)

    elapsed = time.time() - t_start
    file_count = sum(1 for e in entries if not e.get("IsDir", False))
    _done_line(
        f"{GREEN}✔{RST}",
        f"Fetched   {YELLOW}{file_count:,}{RST} files  ·  {YELLOW}{_fmt_bytes(len(raw))}{RST} rx  ·  {_fmt_elapsed(elapsed)}",
    )
    return entries


# ─────────────────────────────────────────────
#  Phase 2 & 3 — Tree Builder & Iterative Sizer
# ─────────────────────────────────────────────

def build_tree(entries: List[Dict[str, Any]], hash_type: str = "md5") -> Tuple[Dict[str, Any], Set[str]]:
    root: Dict[str, Any] = {"__files__": [], "__dirs__": {}, "__size__": 0}
    total = len(entries)
    t_start = time.time()
    t_last = 0.0
    seen_hashes: Set[str] = set()
    target_hash = hash_type.lower()

    for idx, entry in enumerate(entries):
        path = str(entry.get("Path", "")).replace("\\", "/").strip("/")
        if not path or path == ".":
            continue

        parts = [p for p in path.split("/") if p]
        node = root

        for part in parts[:-1]:
            if part not in node["__dirs__"]:
                node["__dirs__"][part] = {"__files__": [], "__dirs__": {}, "__size__": 0}
            node = node["__dirs__"][part]

        if entry.get("IsDir", False):
            dirname = parts[-1]
            if dirname not in node["__dirs__"]:
                node["__dirs__"][dirname] = {"__files__": [], "__dirs__": {}, "__size__": 0}
        else:
            raw_hashes = entry.get("Hashes") or {}
            hashes_lower = {k.lower(): v for k, v in raw_hashes.items() if v}
            seen_hashes.update(hashes_lower.keys())

            hash_val = hashes_lower.get(target_hash, "")
            size_val = max(0, int(entry.get("Size", 0) or 0))
            node["__files__"].append({
                "name": parts[-1],
                "size": size_val,
                "hash": hash_val,
            })

        now = time.time()
        if now - t_last >= 0.067:
            progress_determinate("Building", idx + 1, total, now - t_start)
            t_last = now

    progress_determinate("Building", total, total, time.time() - t_start)
    _done_line(
        f"{GREEN}✔{RST}",
        f"Built     {YELLOW}{total:,}{RST} entries  ·  {_fmt_elapsed(time.time() - t_start)}",
    )
    return root, seen_hashes


def finalize_tree_iterative(root: Dict[str, Any]) -> Tuple[int, int]:
    """
    Iteratively sort files/directories, compute cumulative directory sizes,
    and count total files and directories without recursion limits.
    """
    stack: List[Tuple[Dict[str, Any], bool]] = [(root, False)]
    total_files = 0
    total_dirs = 0

    while stack:
        node, visited = stack.pop()
        if not visited:
            node["__files__"].sort(key=lambda x: x["name"].lower())
            if node["__dirs__"]:
                sorted_dirs = dict(sorted(node["__dirs__"].items(), key=lambda x: x[0].lower()))
                node["__dirs__"] = sorted_dirs
            stack.append((node, True))
            for child in node["__dirs__"].values():
                stack.append((child, False))
        else:
            file_bytes = sum(f["size"] for f in node["__files__"])
            dir_bytes = sum(c["__size__"] for c in node["__dirs__"].values())
            node["__size__"] = file_bytes + dir_bytes
            total_files += len(node["__files__"])
            total_dirs += len(node["__dirs__"])

    return total_files, total_dirs


# ─────────────────────────────────────────────
#  Phase 4 — Render Tree (Streaming Generator)
# ─────────────────────────────────────────────

def fmt_size(b: int, precision: int) -> str:
    mb = b / 1_048_576
    if mb >= 1.0:
        return f"{mb:.{precision}f} MB"
    kb = b / 1_024
    return f"{kb:.{precision}f} KB"


def render_tree(
    root: Dict[str, Any],
    precision: int,
    include_hash: bool,
    total_nodes: int,
    use_colors: bool,
) -> Iterator[str]:
    C_BLUE   = "\033[94m" if use_colors else ""
    C_YELLOW = "\033[93m" if use_colors else ""
    C_RST    = "\033[0m"  if use_colors else ""

    done = 0
    t_start = time.time()
    t_last = 0.0

    yield f"{C_BLUE}/{C_RST}    [{C_YELLOW}{fmt_size(root['__size__'], precision)}{C_RST}]"

    stack: List[Tuple[Tuple[str, str, Any], str, bool]] = []

    def _push_children(node: Dict[str, Any], child_prefix: str) -> None:
        dirs = list(node["__dirs__"].items())
        files = node["__files__"]
        children: List[Tuple[str, str, Any]] = (
            [("dir", k, v) for k, v in dirs]
            + [("file", f["name"], f) for f in files]
        )
        for i, item in enumerate(reversed(children)):
            is_last = (i == 0)
            stack.append((item, child_prefix, is_last))

    _push_children(root, "")

    while stack:
        (kind, name, val), prefix, is_last = stack.pop()
        connector = "└── " if is_last else "├── "
        child_prefix = prefix + ("    " if is_last else "│   ")

        if kind == "dir":
            yield f"{prefix}{connector}{C_BLUE}{name}/{C_RST}    [{C_YELLOW}{fmt_size(val['__size__'], precision)}{C_RST}]"
            _push_children(val, child_prefix)
        else:
            file_hash = val.get("hash", "")
            hash_part = f"  [{file_hash}]" if (include_hash and file_hash) else ""
            yield (
                f"{prefix}{connector}{name}    "
                f"[{C_YELLOW}{fmt_size(val['size'], precision)}{C_RST}]{hash_part}"
            )

        done += 1
        now = time.time()
        if now - t_last >= 0.067:
            progress_determinate("Rendering", done, total_nodes, now - t_start)
            t_last = now


def make_header(remote: str, total_bytes: int, precision: int, include_hash: bool, hash_type: str) -> str:
    now = datetime.now().strftime("%Y-%m-%d  %H:%M:%S")
    sep = "─" * 68
    hash_info = f"Cloud Hash ({hash_type.upper()}) included" if include_hash else "not fetched (--no-hash)"
    rows = [
        sep,
        "  RClone Tree Report",
        f"  Remote    :  {remote}",
        f"  Generated :  {now}",
        f"  Total     :  {fmt_size(total_bytes, precision)}",
        f"  Hashes    :  {hash_info}",
        sep,
        "",
    ]
    return "\n".join(rows)


def make_footer(file_count: int, dir_count: int, total_bytes: int, precision: int, total_elapsed: float) -> str:
    sep = "─" * 68
    rows = [
        "",
        sep,
        f"  Files      :  {file_count:,}",
        f"  Folders    :  {dir_count:,}",
        f"  Total size :  {fmt_size(total_bytes, precision)}",
        f"  Generated  :  {_fmt_elapsed(total_elapsed)}  total",
        sep,
        "",
    ]
    return "\n".join(rows)


# ─────────────────────────────────────────────
#  CLI Entry Point
# ─────────────────────────────────────────────

app = typer.Typer(
    rich_markup_mode="rich",
    add_completion=False,
    help="[bold cyan]RClone Tree Report Generator[/bold cyan]  —  v2.3.0\n\n"
         "Generate structured, size-annotated file tree reports directly from an RClone remote.",
)


@app.command()
def main(
    remote:      Annotated[str,                 typer.Argument(metavar="REMOTE", help="Target rclone remote [dim](e.g. GDrive:RClone - Active)[/dim]")],
    output:      Annotated[Optional[Path],      typer.Option("--output", "-o", metavar="FILE", help="Save report to FILE [dim](default: stdout)[/dim]")] = None,
    no_hash:     Annotated[bool,                typer.Option("--no-hash",                      help="Skip hashes [dim](faster fetch)[/dim]")] = False,
    hash_type:   Annotated[str,                 typer.Option("--hash-type",    metavar="TYPE", help="Cloud hash algorithm to extract [dim](default: md5)[/dim]")] = "md5",
    exclude_dir: Annotated[Optional[List[str]], typer.Option("--exclude-dir",  metavar="DIRS", help="Directory names to skip at cloud level [dim](repeatable or comma/space-separated)[/dim]")] = None,
    exclude_ext: Annotated[Optional[List[str]], typer.Option("--exclude-ext",  metavar="EXTS", help="Extensions to skip at cloud level [dim](e.g. .tmp .log)[/dim]")] = None,
    export_json: Annotated[bool,                typer.Option("--export-json",                  help="Export raw tree data as JSON instead of text")] = False,
    precision:   Annotated[int,                 typer.Option("--precision",    metavar="N",    help="Decimal places for file sizes")] = 5,
    rclone:      Annotated[str,                 typer.Option("--rclone",       metavar="PATH", help="Path to rclone binary [dim](default: rclone)[/dim]")] = "rclone",
    timeout:     Annotated[Optional[int],       typer.Option("--timeout",      metavar="SEC",  help="Timeout in seconds for rclone fetch")] = None,
) -> None:
    """
    [bold cyan]RClone Tree Report Generator (Production Grade)[/bold cyan]

    Generate a structured, size-annotated file tree report from an RClone remote with streaming lsjson.
    """
    exclude_dirs = _normalize_filter_list(exclude_dir)
    exclude_exts = [e.lstrip(".") for e in _normalize_filter_list(exclude_ext)]
    include_hash = not no_hash
    precision    = max(0, precision)
    remote_clean = remote.rstrip("/")
    t_total      = time.time()

    sep = "─" * 68
    sys.stderr.write(f"\n  {BLUE}{sep}{RST}\n")
    sys.stderr.write(f"  {BLUE}rclone Tree Report Generator{RST}  —  v2.3.0\n")
    sys.stderr.write(f"  {BLUE}{sep}{RST}\n")
    sys.stderr.write(f"  Remote     :  {remote_clean}\n")
    sys.stderr.write(f"  Hashes     :  {f'Cloud Hash ({hash_type.upper()})' if include_hash else 'disabled  (--no-hash)'}\n")
    sys.stderr.write(f"  Precision  :  {precision} decimal places\n")
    if exclude_dirs:
        sys.stderr.write(f"  Skipping   :  Dirs {exclude_dirs}\n")
    if exclude_exts:
        sys.stderr.write(f"  Skipping   :  Exts {exclude_exts}\n")
    sys.stderr.write(f"  {BLUE}{sep}{RST}\n\n")
    sys.stderr.flush()

    # Phase 1: Fetch
    sys.stderr.write(f"  {BLUE}[1/4]{RST}  Fetching file listing ...\n")
    sys.stderr.flush()
    entries = fetch_entries(remote_clean, rclone, include_hash, exclude_dirs, exclude_exts, timeout)

    # Phase 2: Build Tree
    sys.stderr.write(f"\n  {BLUE}[2/4]{RST}  Building directory tree ...\n")
    sys.stderr.flush()
    tree, seen_hashes = build_tree(entries, hash_type=hash_type)

    if include_hash and entries:
        if not seen_hashes:
            sys.stderr.write(f"\n  {YELLOW}⚠{RST}  Warning: This remote did not return any file hashes.\n")
            sys.stderr.flush()
        elif hash_type.lower() not in seen_hashes:
            avail = ", ".join(sorted(seen_hashes))
            sys.stderr.write(f"\n  {YELLOW}⚠{RST}  Warning: Remote does not provide '{hash_type}' hashes.\n")
            sys.stderr.write(f"     Available hashes on this remote: {avail} (use --hash-type)\n")
            sys.stderr.flush()

    # Phase 3: Compute Sizes & Sort
    sys.stderr.write(f"\n  {BLUE}[3/4]{RST}  Computing folder sizes ...\n")
    sys.stderr.flush()
    t3 = time.time()
    file_count, dir_count = finalize_tree_iterative(tree)
    total_bytes = tree["__size__"]
    _done_line(
        f"{GREEN}✔{RST}",
        f"Sizes     {YELLOW}{file_count:,}{RST} files  ·  {YELLOW}{dir_count:,}{RST} folders  ·  {_fmt_elapsed(time.time() - t3)}",
    )

    # Phase 4: Export / Render
    try:
        if export_json:
            sys.stderr.write(f"\n  {BLUE}[4/4]{RST}  Exporting to JSON ...\n")
            sys.stderr.flush()
            t4 = time.time()
            sys.stderr.write("\n")

            if output:
                output.parent.mkdir(parents=True, exist_ok=True)
                with open(output, "w", encoding="utf-8") as f:
                    json.dump(tree, f, indent=2, ensure_ascii=False)
                    f.write("\n")
                size_kb = output.stat().st_size / 1024
                sys.stderr.write(f"  {GREEN}✔{RST}  Saved JSON →  {output}  ({size_kb:,.1f} KB)\n")
            else:
                json.dump(tree, sys.stdout, indent=2, ensure_ascii=False)
                sys.stdout.write("\n")
                sys.stdout.flush()
                sys.stderr.write(f"  {GREEN}✔{RST}  JSON printed to stdout\n")

            _done_line(f"{GREEN}✔{RST}", f"Exported JSON  ·  {_fmt_elapsed(time.time() - t4)}")
            sys.stderr.write(f"  {GREEN}✔{RST}  Done  —  {_fmt_elapsed(time.time() - t_total)}  total\n\n")

        else:
            sys.stderr.write(f"\n  {BLUE}[4/4]{RST}  Rendering tree ...\n")
            sys.stderr.flush()
            t4 = time.time()

            use_colors = sys.stdout.isatty() and (output is None) and (os.environ.get("NO_COLOR") is None)
            header = make_header(remote_clean, total_bytes, precision, include_hash, hash_type)
            total_nodes = file_count + dir_count
            sys.stderr.write("\n")

            if output:
                output.parent.mkdir(parents=True, exist_ok=True)
                out_stream = open(output, "w", encoding="utf-8")
            else:
                out_stream = sys.stdout

            try:
                out_stream.write(header + "\n")
                for line in render_tree(tree, precision, include_hash, total_nodes, use_colors):
                    out_stream.write(line + "\n")
                progress_determinate("Rendering", total_nodes, total_nodes, time.time() - t4)
                _done_line(
                    f"{GREEN}✔{RST}",
                    f"Rendered  {YELLOW}{total_nodes:,}{RST} nodes  ·  {_fmt_elapsed(time.time() - t4)}",
                )
                footer = make_footer(file_count, dir_count, total_bytes, precision, time.time() - t_total)
                out_stream.write(footer + "\n")
                out_stream.flush()
            finally:
                if output:
                    out_stream.close()
                    size_kb = output.stat().st_size / 1024
                    sys.stderr.write(f"  {GREEN}✔{RST}  Saved  →  {output}  ({size_kb:,.1f} KB)\n")
                else:
                    sys.stderr.write(f"  {GREEN}✔{RST}  Report printed to stdout\n")

            sys.stderr.write(f"  {GREEN}✔{RST}  Done  —  {_fmt_elapsed(time.time() - t_total)}  total\n\n")

    except BrokenPipeError:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        sys.exit(0)


if __name__ == "__main__":
    app()
