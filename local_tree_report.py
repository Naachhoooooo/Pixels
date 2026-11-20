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
Local Tree Report Generator v2.3.0 (Production Release)

Generates structured, size-annotated file tree reports from local directories
with parallel file hashing (MD5/SHA1/SHA256), iterative non-recursive sizing,
and self-exclusion protection.

USAGE
-----
  uv run local_tree_report.py [OPTIONS] <directory>
  python local_tree_report.py [OPTIONS] <directory>

EXAMPLES
--------
  # Standard tree scan of a local library (computes sizes & MD5 hashes)
  uv run local_tree_report.py "D:\RClone - Active"

  # Fast structure scan without computing file hashes
  uv run local_tree_report.py "D:\RClone - Active" --no-hash

  # Save formatted tree report directly to file (automatically excluded from scan)
  uv run local_tree_report.py "D:\RClone - Active" --output tree_report.txt

  # Compute SHA-256 hashes instead of MD5 with 16 parallel workers
  uv run local_tree_report.py "D:\RClone - Active" --hash-type sha256 --workers 16

  # Filter specific folders/extensions and export machine-readable JSON
  uv run local_tree_report.py "D:\RClone - Active" --exclude-dir .git --exclude-dir node_modules --export-json -o tree.json

OPTIONS
-------
  DIRECTORY              Local directory path to scan (e.g. D:\RClone - Active)
  --output, -o FILE      Save report to FILE (default: print to stdout)
  --no-hash              Skip file hash computation (much faster scan)
  --hash-type TYPE       Hash algorithm: md5, sha1, sha256 (default: md5)
  --exclude-dir DIRS     Directory names to skip (repeatable or comma/space-separated)
  --exclude-ext EXTS     Extensions to skip (e.g. .tmp .log)
  --export-json          Export raw tree hierarchy as JSON instead of formatted text
  --precision N          Decimal places for file and folder sizes (default: 5)
  --workers N            Number of parallel worker threads for hashing
  --chunk-mb MB          Chunk size in megabytes for file hashing (default: 4)
  --help                 Show this help message and exit
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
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


def progress_indeterminate(label: str, files: int, elapsed: float) -> None:
    if not IS_STDERR_TTY:
        return
    spin     = f"{BLUE}{_spin()}{RST}"
    rate     = files / elapsed if elapsed > 0.1 else 0
    rate_str = f"{rate:,.0f}/s" if rate > 0 else "—"
    line = (
        f"  {spin}  {BLUE}{label:<9}{RST}"
        f"  {YELLOW}{files:,}{RST} entries"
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
#  Phase 1 — Walk Directory Tree
# ─────────────────────────────────────────────

def walk_tree(
    root: str,
    exclude_dirs: List[str],
    exclude_exts: List[str],
    ignore_abs_path: Optional[str] = None,
) -> Tuple[List[Tuple[str, str, int]], Set[str]]:
    """
    Iteratively walk the directory tree using os.scandir() with case-insensitive filtering.
    """
    files: List[Tuple[str, str, int]] = []
    dirs: Set[str] = set()
    stack: List[str] = [root]
    found = 0
    t_start = time.time()
    t_last = 0.0

    ex_dirs = {d.lower() for d in exclude_dirs}
    ex_exts = {
        (ext.lower() if ext.startswith(".") else f".{ext.lower()}")
        for ext in exclude_exts
    }
    ignore_norm = os.path.normcase(os.path.abspath(ignore_abs_path)) if ignore_abs_path else None

    try:
        while stack:
            current = stack.pop()
            try:
                with os.scandir(current) as it:
                    for entry in it:
                        found += 1
                        now = time.time()
                        if now - t_last >= 0.067:
                            progress_indeterminate("Scanning", found, now - t_start)
                            t_last = now

                        try:
                            is_dir = entry.is_dir(follow_symlinks=False)
                            is_file = entry.is_file(follow_symlinks=False)
                        except OSError:
                            continue

                        if is_dir:
                            if entry.name.lower() in ex_dirs:
                                continue
                            rel = os.path.relpath(entry.path, root).replace("\\", "/")
                            if rel and rel != ".":
                                dirs.add(rel)
                            stack.append(entry.path)

                        elif is_file:
                            if ignore_norm and os.path.normcase(os.path.abspath(entry.path)) == ignore_norm:
                                continue
                            _, ext = os.path.splitext(entry.name)
                            if ext.lower() in ex_exts:
                                continue
                            try:
                                size = entry.stat(follow_symlinks=False).st_size
                            except OSError:
                                size = 0
                            rel = os.path.relpath(entry.path, root).replace("\\", "/")
                            files.append((entry.path, rel, size))

            except PermissionError:
                _erase_line()
                sys.stderr.write(f"  {RED}⚠{RST}  Skipping (permission denied): {current}\n")
                sys.stderr.flush()
            except OSError as exc:
                _erase_line()
                sys.stderr.write(f"  {RED}⚠{RST}  Skipping ({exc.strerror or exc}): {current}\n")
                sys.stderr.flush()

    except KeyboardInterrupt:
        _erase_line()
        sys.stderr.write(f"\n\n  {YELLOW}[!]  Scan interrupted by user (Ctrl+C). Exiting...{RST}\n\n")
        raise typer.Exit(code=130)

    return files, dirs


# ─────────────────────────────────────────────
#  Phase 2 — Parallel Hashing
# ─────────────────────────────────────────────

def _hash_file(abs_path: str, chunk_size: int, cancel_event: threading.Event, hash_algo: str) -> str:
    """Compute hash of a single file with cooperative cancellation."""
    if cancel_event.is_set():
        return ""
    try:
        h = hashlib.new(hash_algo)
        with open(abs_path, "rb") as f:
            while not cancel_event.is_set():
                block = f.read(chunk_size)
                if not block:
                    break
                h.update(block)
        return h.hexdigest() if not cancel_event.is_set() else ""
    except OSError:
        return ""


def hash_files(
    file_list: List[Tuple[str, str, int]],
    workers: int,
    chunk_mb: int,
    hash_algo: str = "md5",
) -> Dict[str, str]:
    """Submit all files to a ThreadPoolExecutor and collect results safely."""
    if not file_list:
        return {}

    chunk_size = max(1, chunk_mb) * 1_048_576
    total = len(file_list)
    hashes: Dict[str, str] = {}
    done = 0
    bytes_done = 0
    t_start = time.time()
    t_last = 0.0
    cancel_event = threading.Event()

    pool = ThreadPoolExecutor(max_workers=workers)
    try:
        future_map = {
            pool.submit(_hash_file, abs_path, chunk_size, cancel_event, hash_algo): (rel, size)
            for abs_path, rel, size in file_list
        }

        for future in as_completed(future_map):
            rel, size = future_map[future]
            hashes[rel] = future.result()
            done += 1
            bytes_done += size
            now = time.time()
            if now - t_last >= 0.067:
                rate_str = f" | {YELLOW}{_fmt_bytes(bytes_done)}{RST}"
                progress_determinate("Hashing", done, total, now - t_start, rate_str)
                t_last = now

        progress_determinate("Hashing", total, total, time.time() - t_start, f" | {YELLOW}{_fmt_bytes(bytes_done)}{RST}")

    except KeyboardInterrupt:
        cancel_event.set()
        pool.shutdown(wait=False, cancel_futures=True)
        _erase_line()
        sys.stderr.write(f"\n\n  {YELLOW}[!]  Hashing interrupted by user (Ctrl+C). Exiting...{RST}\n\n")
        raise typer.Exit(code=130)
    finally:
        pool.shutdown(wait=False)

    return hashes


# ─────────────────────────────────────────────
#  Phase 3 — Build & Finalize In-Memory Tree
# ─────────────────────────────────────────────

def build_tree(
    file_list: List[Tuple[str, str, int]],
    dir_set: Set[str],
    hashes: Dict[str, str],
    include_hash: bool,
) -> Dict[str, Any]:
    """Construct a nested dict tree."""
    root: Dict[str, Any] = {"__files__": [], "__dirs__": {}, "__size__": 0}

    def _get_node(parts: List[str]) -> Dict[str, Any]:
        node = root
        for part in parts:
            if not part or part == ".":
                continue
            if part not in node["__dirs__"]:
                node["__dirs__"][part] = {"__files__": [], "__dirs__": {}, "__size__": 0}
            node = node["__dirs__"][part]
        return node

    for rel in sorted(dir_set):
        parts = [p for p in rel.split("/") if p]
        _get_node(parts)

    total = len(file_list)
    t_start = time.time()
    t_last = 0.0

    for idx, (_abs_path, rel, size) in enumerate(file_list):
        parts = [p for p in rel.split("/") if p]
        node = _get_node(parts[:-1])
        file_hash = hashes.get(rel, "") if include_hash else ""
        node["__files__"].append({
            "name": parts[-1],
            "size": size,
            "hash": file_hash,
        })

        now = time.time()
        if now - t_last >= 0.067:
            progress_determinate("Building", idx + 1, total, now - t_start)
            t_last = now

    progress_determinate("Building", total, total, time.time() - t_start)
    return root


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


def make_header(folder: str, total_bytes: int, precision: int, include_hash: bool, workers: int, hash_type: str) -> str:
    now = datetime.now().strftime("%Y-%m-%d  %H:%M:%S")
    sep = "─" * 68
    hash_info = f"{hash_type.upper()} included ({workers} parallel workers)" if include_hash else "not computed (--no-hash)"
    rows = [
        sep,
        "  Local Tree Report",
        f"  Folder    :  {folder}",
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
    help="[bold cyan]Local Tree Report Generator[/bold cyan]  —  v2.3.0\n\n"
         "Generate structured, size-annotated file tree reports from a local directory.",
)


@app.command()
def main(
    folder:      Annotated[Path,                typer.Argument(metavar="DIRECTORY", exists=True, file_okay=False, dir_okay=True, readable=True, resolve_path=True, help="Local directory path to scan [dim](e.g. D:\\RClone - Active)[/dim]")],
    output:      Annotated[Optional[Path],      typer.Option("--output", "-o", metavar="FILE", help="Save report to FILE [dim](default: stdout)[/dim]")] = None,
    no_hash:     Annotated[bool,                typer.Option("--no-hash",                      help="Skip hashes [dim](faster scan)[/dim]")] = False,
    hash_type:   Annotated[str,                 typer.Option("--hash-type",    metavar="TYPE", help="Hash algorithm: md5, sha1, sha256 [dim](default: md5)[/dim]")] = "md5",
    exclude_dir: Annotated[Optional[List[str]], typer.Option("--exclude-dir",  metavar="DIRS", help="Directory names to skip [dim](repeatable or comma/space-separated)[/dim]")] = None,
    exclude_ext: Annotated[Optional[List[str]], typer.Option("--exclude-ext",  metavar="EXTS", help="Extensions to skip [dim](e.g. .tmp .log)[/dim]")] = None,
    export_json: Annotated[bool,                typer.Option("--export-json",                  help="Export raw tree data as JSON instead of text")] = False,
    precision:   Annotated[int,                 typer.Option("--precision",    metavar="N",    help="Decimal places for file sizes")] = 5,
    workers:     Annotated[int,                 typer.Option("--workers",      metavar="N",    help="Number of parallel worker threads")] = min(32, (os.cpu_count() or 4) * 2),
    chunk_mb:    Annotated[int,                 typer.Option("--chunk-mb",     metavar="MB",   help="Chunk size for hashing in megabytes")] = 4,
) -> None:
    """
    [bold cyan]Local Tree Report Generator (Production Grade)[/bold cyan]

    Generate a structured, size-annotated file tree report from a local directory with parallel hashing.
    """
    exclude_dirs = _normalize_filter_list(exclude_dir)
    exclude_exts = [e.lstrip(".") for e in _normalize_filter_list(exclude_ext)]
    include_hash = not no_hash
    precision    = max(0, precision)
    workers      = max(1, workers)
    chunk_mb     = max(1, chunk_mb)
    hash_algo    = hash_type.lower()

    if hash_algo not in hashlib.algorithms_available:
        sys.stderr.write(f"\n  {RED}✖{RST}  Unsupported hash algorithm: '{hash_type}'\n\n")
        raise typer.Exit(code=1)

    folder_abs = os.path.abspath(str(folder))
    output_abs = os.path.abspath(str(output)) if output else None
    t_total    = time.time()

    if not os.path.isdir(folder_abs):
        sys.stderr.write(f"\n  {RED}✖{RST}  Not a directory: {folder_abs}\n\n")
        raise typer.Exit(code=1)

    sep = "─" * 68
    sys.stderr.write(f"\n  {BLUE}{sep}{RST}\n")
    sys.stderr.write(f"  {BLUE}Local Tree Report Generator{RST}  —  v2.3.0\n")
    sys.stderr.write(f"  {BLUE}{sep}{RST}\n")
    sys.stderr.write(f"  Folder     :  {folder_abs}\n")
    sys.stderr.write(f"  Hashes     :  {f'{hash_algo.upper()}  ({workers} workers)' if include_hash else 'disabled  (--no-hash)'}\n")
    sys.stderr.write(f"  Precision  :  {precision} decimal places\n")
    if exclude_dirs:
        sys.stderr.write(f"  Skipping   :  Dirs {exclude_dirs}\n")
    if exclude_exts:
        sys.stderr.write(f"  Skipping   :  Exts {exclude_exts}\n")
    sys.stderr.write(f"  {BLUE}{sep}{RST}\n\n")
    sys.stderr.flush()

    # Phase 1: Walk
    sys.stderr.write(f"  {BLUE}[1/4]{RST}  Scanning directory tree ...\n")
    sys.stderr.flush()
    t1 = time.time()
    file_list, dir_set = walk_tree(folder_abs, exclude_dirs, exclude_exts, ignore_abs_path=output_abs)
    _done_line(
        f"{GREEN}✔{RST}",
        f"Scanned   {YELLOW}{len(file_list):,}{RST} files  ·  {YELLOW}{len(dir_set):,}{RST} folders  ·  {_fmt_elapsed(time.time() - t1)}",
    )

    # Phase 2: Hash
    hashes: Dict[str, str] = {}
    if include_hash and file_list:
        total_bytes_raw = sum(s for _, _, s in file_list)
        sys.stderr.write(
            f"\n  {BLUE}[2/4]{RST}  Hashing {len(file_list):,} files  ({_fmt_bytes(total_bytes_raw)})  ·  {workers} workers ...\n"
        )
        sys.stderr.flush()
        t2 = time.time()
        hashes = hash_files(file_list, workers, chunk_mb, hash_algo=hash_algo)
        _done_line(
            f"{GREEN}✔{RST}",
            f"Hashed    {YELLOW}{len(file_list):,}{RST} files  ·  {YELLOW}{_fmt_bytes(total_bytes_raw)}{RST}  ·  {_fmt_elapsed(time.time() - t2)}",
        )
    else:
        reason = "(--no-hash)" if not include_hash else "(0 files)"
        sys.stderr.write(f"\n  {BLUE}[2/4]{RST}  Hashing skipped  {reason}\n")
        sys.stderr.flush()

    # Phase 3: Build + Size Tree
    sys.stderr.write(f"\n  {BLUE}[3/4]{RST}  Building tree & computing sizes ...\n")
    sys.stderr.flush()
    t3 = time.time()
    tree = build_tree(file_list, dir_set, hashes, include_hash)
    file_count, dir_count = finalize_tree_iterative(tree)
    total_bytes = tree["__size__"]
    _done_line(
        f"{GREEN}✔{RST}",
        f"Built     {YELLOW}{file_count:,}{RST} files  ·  {YELLOW}{dir_count:,}{RST} folders  ·  {_fmt_elapsed(time.time() - t3)}",
    )

    # Phase 4: Render / Export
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
            header = make_header(folder_abs, total_bytes, precision, include_hash, workers, hash_algo)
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
