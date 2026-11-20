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
Collision Fixer & Duplicate Resolver v2.2.0 (Multi-Pattern Production Edition)

Recursively detect, verify, and resolve Windows, macOS, Linux, and Android
filename collisions (e.g. 'IMG_001 (1).jpg', 'file - Copy.png', 'IMG_001_1.jpg')
using 2-stage BLAKE2b hashing, virtual dry-run state tracking, and JSONL audit logging.

USAGE
-----
  uv run fix_collision.py [OPTIONS] <directory>
  python fix_collision.py [OPTIONS] <directory>

EXAMPLES
--------
  # Safe dry-run preview (simulates renames & collisions without modifying disk)
  uv run fix_collision.py "D:\RClone - Active" --dry-run

  # Interactive resolution: prompt before renaming and before deleting duplicates
  uv run fix_collision.py "D:\RClone - Active"

  # Headless auto-rename: fix vacant clean filenames, prompt before deleting dupes
  uv run fix_collision.py "D:\RClone - Active" --auto-rename

  # Fully automated resolution with an immutable forensic audit log
  uv run fix_collision.py "D:\RClone - Active" --auto-rename --auto-delete --log-file audit.jsonl

  # Aggressive mode: also clean orphan '_1' / '-1' files where base doesn't exist
  uv run fix_collision.py "D:\RClone - Active" --auto-rename --aggressive-rename

OPTIONS
-------
  DIRECTORY                  Root directory to scan (e.g. D:\RClone - Active)
  --dry-run                  Simulate changes accurately with virtual state; no disk writes
  --auto-rename, --auto      Auto-approve all non-colliding safe renames (no prompts)
  --auto-delete              Auto-approve deleting verified byte-identical duplicates
  --aggressive-rename        Rename orphan '_1'/'-1' files even if base does not exist
  --log-file FILE            Path to write JSON Lines (JSONL) forensic audit log
  --help                     Show this help message and exit
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
from typing_extensions import Annotated

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

console = Console()
err_console = Console(stderr=True)

SAMPLE_SIZE = 65536   # 64 KB fast edge sample
BLOCK_SIZE = 1048576  # 1 MB streaming chunks

# Known multi-part extensions so we don't split ".tar.gz" into base="file.tar"
COMPOUND_EXTS = (".tar.gz", ".tar.bz2", ".tar.xz", ".tar.zst")

# Ordered from most specific to least specific.
# Tuple: (pattern_name, compiled_regex, is_explicit_copy)
DUPE_PATTERNS: List[Tuple[str, re.Pattern, bool]] = [
    # 1. Windows Explorer: "IMG_001 - Copy.jpg", "IMG_001 - Copy (2).jpg"
    (
        "win_copy",
        re.compile(r"^(?P<base>.+?)\s*-\s*Copy(?:\s*\((?P<num>\d+)\))?$", re.IGNORECASE),
        True,
    ),
    # 2. Linux / GNOME: "IMG_001 (copy).jpg", "IMG_001 (another copy).jpg", "IMG_001 (3rd copy).jpg"
    (
        "linux_copy",
        re.compile(r"^(?P<base>.+?)\s*\((?:another\s+|(?P<num>\d+)(?:st|nd|rd|th)\s+)?copy\)$", re.IGNORECASE),
        True,
    ),
    # 3. macOS Finder: "IMG_001 copy.jpg", "IMG_001 copy 2.jpg"
    (
        "mac_copy",
        re.compile(r"^(?P<base>.+?)\s+copy(?:\s+(?P<num>\d+))?$", re.IGNORECASE),
        True,
    ),
    # 4. Windows / Browser / iOS parens (with or without space): "IMG_001 (1).jpg", "IMG_001(2).jpg"
    (
        "paren_num",
        re.compile(r"^(?P<base>.+?)\s*\((?P<num>[1-9]\d{0,2})\)$"),
        True,
    ),
    # 5. Backup / Sync tilde suffix: "IMG_001~1.jpg", "IMG_001 ~2.jpg"
    (
        "tilde_num",
        re.compile(r"^(?P<base>.+?)\s*~(?P<num>[1-9]\d{0,2})$"),
        True,
    ),
    # 6. Android / Lightroom / ExifTool underscore or dash: "IMG_001_1.jpg", "VID-2025-WA0001_2.mp4"
    # Guardrails:
    # - Base must be >= 4 chars so "a_1.jpg" isn't touched.
    # - Number restricted to 1-99 ([1-9]\d?) with no leading zero so "_01" (sequences) and "_2025" (years) are ignored.
    # - Marked is_explicit_copy=False so orphan renames only happen if base exists (or --aggressive-rename is set).
    (
        "delim_num",
        re.compile(r"^(?P<base>.{4,}?)[_-](?P<num>[1-9]\d?)$"),
        False,
    ),
]


def split_stem_and_ext(filename: str) -> Tuple[str, str]:
    """Splits filename into stem and extension, preserving compound extensions."""
    lower = filename.lower()
    for c_ext in COMPOUND_EXTS:
        if lower.endswith(c_ext) and len(filename) > len(c_ext):
            idx = len(filename) - len(c_ext)
            return filename[:idx], filename[idx:]
    p = Path(filename)
    return p.stem, p.suffix


def match_duplicate_filename(filename: str) -> Optional[Tuple[str, int, str, bool]]:
    """
    Tests filename against all duplicate patterns.
    Returns (target_filename, dupe_index, pattern_type, is_explicit_copy) or None.
    """
    stem, ext = split_stem_and_ext(filename)
    if not ext:
        return None

    for pat_name, regex, is_explicit in DUPE_PATTERNS:
        m = regex.match(stem)
        if m:
            base = m.group("base")
            raw_num = m.groupdict().get("num")
            if raw_num:
                num = int(raw_num)
            elif "another copy" in stem.lower():
                num = 2
            else:
                num = 1
            return f"{base}{ext}", num, pat_name, is_explicit
    return None


@dataclass
class Stats:
    renamed: int = 0
    deleted: int = 0
    skipped: int = 0
    errors: int = 0


@dataclass
class ResolverContext:
    dry_run: bool
    auto_rename: bool = False
    auto_delete: bool = False
    log_path: Optional[Path] = None
    sample_cache: Dict[Path, str] = field(default_factory=dict)
    full_hash_cache: Dict[Path, str] = field(default_factory=dict)
    virtual_existing: Set[Path] = field(default_factory=set)
    virtual_size: Dict[Path, int] = field(default_factory=dict)
    virtual_source_map: Dict[Path, Path] = field(default_factory=dict)

    def log_action(self, action: str, source: Path, target: Optional[Path] = None, detail: str = "") -> None:
        if not self.log_path:
            return
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "dry_run": self.dry_run,
            "action": action,
            "source": str(source),
            "target": str(target) if target else None,
            "detail": detail,
        }
        try:
            with self.log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
        except OSError as e:
            err_console.print(f"[red]✖ Audit log write failed: {e}[/red]")


def format_size(size_in_bytes: float) -> str:
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if size_in_bytes < 1024.0:
            return f"{size_in_bytes:3.1f} {unit}"
        size_in_bytes /= 1024.0
    return f"{size_in_bytes:3.1f} PB"


def compute_sample_hash(filepath: Path, file_size: int) -> str:
    hasher = hashlib.blake2b()
    with filepath.open("rb") as f:
        if file_size <= SAMPLE_SIZE * 2:
            hasher.update(f.read())
        else:
            hasher.update(f.read(SAMPLE_SIZE))
            f.seek(file_size - SAMPLE_SIZE)
            hasher.update(f.read(SAMPLE_SIZE))
    return hasher.hexdigest()


def compute_full_hash(filepath: Path) -> str:
    hasher = hashlib.blake2b()
    with filepath.open("rb") as f:
        while chunk := f.read(BLOCK_SIZE):
            hasher.update(chunk)
    return hasher.hexdigest()


def are_files_identical(cur_path: Path, tgt_path: Path, file_size: int, ctx: ResolverContext) -> bool:
    actual_tgt = ctx.virtual_source_map.get(tgt_path, tgt_path)

    if cur_path not in ctx.sample_cache:
        ctx.sample_cache[cur_path] = compute_sample_hash(cur_path, file_size)
    if actual_tgt not in ctx.sample_cache:
        ctx.sample_cache[actual_tgt] = compute_sample_hash(actual_tgt, file_size)

    if ctx.sample_cache[cur_path] != ctx.sample_cache[actual_tgt]:
        return False

    if cur_path not in ctx.full_hash_cache:
        ctx.full_hash_cache[cur_path] = compute_full_hash(cur_path)
    if actual_tgt not in ctx.full_hash_cache:
        ctx.full_hash_cache[actual_tgt] = compute_full_hash(actual_tgt)

    return ctx.full_hash_cache[cur_path] == ctx.full_hash_cache[actual_tgt]


def prompt_user(prompt_text: str) -> str:
    try:
        return console.input(f"      [yellow]{prompt_text} \\[y]es, \\[n]o, \\[a]ll, \\[q]uit:[/yellow] ").strip().lower()
    except (KeyboardInterrupt, EOFError):
        return "q"


def print_summary(stats: Stats, total: int) -> None:
    table = Table(title="Resolution Summary", show_header=False, border_style="magenta")
    table.add_column("Metric", style="cyan")
    table.add_column("Count", justify="right", style="bold")
    table.add_row("Total Candidates", str(total))
    table.add_row("Renamed (Fixed)", f"[green]{stats.renamed}[/green]")
    table.add_row("Deleted (Dupes)", f"[green]{stats.deleted}[/green]")
    table.add_row("Skipped (Safe)", f"[yellow]{stats.skipped}[/yellow]")
    if stats.errors > 0:
        table.add_row("Errors", f"[red]{stats.errors}[/red]")
    console.print()
    console.print(table)


app = typer.Typer(
    rich_markup_mode="rich",
    add_completion=False,
    help="[bold magenta]Collision Fixer & Duplicate Resolver[/bold magenta]  —  v2.2.0\n\n"
         "Recursively detect and safely resolve Windows, macOS, Linux, and Android filename duplicate patterns.",
)


@app.command()
def main(
    directory: Annotated[
        Path,
        typer.Argument(
            metavar="DIRECTORY",
            help="Root directory to scan [dim](e.g. D:\\RClone - Active)[/dim]",
            exists=True,
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ],
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run",
            help="Simulate changes accurately with virtual state; no files will be modified",
        ),
    ] = False,
    auto_rename: Annotated[
        bool,
        typer.Option(
            "--auto-rename",
            "--auto",
            help="Auto-approve all non-colliding safe renames [dim](no prompts)[/dim]",
        ),
    ] = False,
    auto_delete: Annotated[
        bool,
        typer.Option(
            "--auto-delete",
            help="Auto-approve deleting verified byte-identical duplicates [dim](no prompts)[/dim]",
        ),
    ] = False,
    aggressive_rename: Annotated[
        bool,
        typer.Option(
            "--aggressive-rename",
            help="Also rename orphan '_1' / '-1' files even when base does not exist [dim](use with caution)[/dim]",
        ),
    ] = False,
    log_file: Annotated[
        Optional[Path],
        typer.Option(
            "--log-file",
            metavar="FILE",
            help="Path to write JSON Lines (JSONL) cryptographic audit log",
        ),
    ] = None,
) -> None:
    """
    [bold magenta]Collision Fixer & Duplicate Resolver (Multi-Pattern Edition)[/bold magenta]

    Safely detects and resolves duplicate suffix patterns across Windows Explorer,
    macOS Finder, Linux GNOME, Android camera rolls, and Lightroom exports.
    """
    console.print(f"\n[bold cyan]🔍 Scanning:[/bold cyan] {directory}")

    # Tuple: (target_path_lower, dupe_num, current_path, target_path, pat_name, is_explicit)
    candidates: List[Tuple[str, int, Path, Path, str, bool]] = []

    try:
        for filepath in directory.rglob("*"):
            if not filepath.is_file() or filepath.is_symlink():
                continue
            parsed = match_duplicate_filename(filepath.name)
            if parsed:
                target_name, num, pat_name, is_explicit = parsed
                target_path = filepath.with_name(target_name)

                # Guardrail: Skip ambiguous '_1' / '-1' files if no base file exists to collide with,
                # unless the user explicitly requested --aggressive-rename.
                if not is_explicit and not aggressive_rename and not target_path.exists():
                    continue

                candidates.append((str(target_path).lower(), num, filepath, target_path, pat_name, is_explicit))
    except KeyboardInterrupt:
        err_console.print("\n[red]Scan aborted by user.[/red]")
        raise typer.Exit(code=130)

    # Sort deterministically: group by target path, explicit copies first, then by duplicate number (1, 2, 3...)
    candidates.sort(key=lambda item: (item[0], not item[5], item[1]))

    total_matches = len(candidates)
    if not total_matches:
        console.print("[green]✔ Library is clean! No files with duplicate patterns found.[/green]\n")
        return

    console.print(f"[yellow]★ Found {total_matches} actionable files matching duplicate patterns.[/yellow]")
    if dry_run:
        console.print(Panel("[bold magenta]DRY RUN MODE ENABLED[/bold magenta] — Virtual state tracking active; no files will be modified.", expand=False))

    stats = Stats()
    ctx = ResolverContext(
        dry_run=dry_run,
        auto_rename=auto_rename,
        auto_delete=auto_delete,
        log_path=log_file,
    )

    pad = len(str(total_matches))

    for idx, (_, _, current_path, target_path, pat_name, _) in enumerate(candidates, 1):
        prefix = f"[dim][{idx:0{pad}d}/{total_matches:0{pad}d}][/dim]"
        tag = f"[dim][{pat_name}][/dim]"

        try:
            size_cur = current_path.stat().st_size
            target_exists = target_path.exists() or (target_path in ctx.virtual_existing)
        except OSError as e:
            err_console.print(f"{prefix} [red]✖ STAT ERROR:[/red] {current_path} ({e})")
            stats.errors += 1
            continue

        # --- SCENARIO 1: COLLISION EXISTS ---
        if target_exists:
            try:
                size_tgt = ctx.virtual_size[target_path] if target_path in ctx.virtual_size else target_path.stat().st_size
            except OSError as e:
                err_console.print(f"{prefix} [red]✖ STAT ERROR:[/red] {target_path} ({e})")
                stats.errors += 1
                continue

            if size_cur != size_tgt:
                console.print(
                    f"{prefix} {tag} [yellow]⚠️ SKIP:[/yellow] {current_path} "
                    f"[dim](Sizes differ: orig {format_size(size_tgt)}, dup {format_size(size_cur)})[/dim]"
                )
                stats.skipped += 1
                ctx.log_action("SKIP_SIZE_MISMATCH", current_path, target_path, pat_name)
                continue

            with console.status(f"{prefix} [cyan]⏳ Hashing:[/cyan] {current_path.name} ({format_size(size_cur)})..."):
                try:
                    is_identical = are_files_identical(current_path, target_path, size_cur, ctx)
                except OSError as e:
                    err_console.print(f"{prefix} [red]✖ READ ERROR:[/red] {current_path} ({e})")
                    stats.errors += 1
                    ctx.log_action("ERROR_HASH", current_path, target_path, str(e))
                    continue

            if not is_identical:
                console.print(f"{prefix} {tag} [yellow]⚠️ SKIP:[/yellow] {current_path} [dim](Hashes differ despite matching size)[/dim]")
                stats.skipped += 1
                ctx.log_action("SKIP_HASH_MISMATCH", current_path, target_path, pat_name)
                continue

            if not ctx.auto_delete:
                console.print(f"{prefix} {tag} [red]❓ EXACT DUPLICATE:[/red] {current_path} == {target_path.name} [dim]({format_size(size_cur)})[/dim]")
                choice = prompt_user("Delete this verified byte-for-byte duplicate?")
                if choice == "q":
                    console.print("      [dim]Aborted by user.[/dim]")
                    break
                elif choice == "a":
                    ctx.auto_delete = True
                    choice = "y"

                if choice != "y":
                    console.print("      [dim]Skipped.[/dim]")
                    stats.skipped += 1
                    continue

            if not dry_run:
                try:
                    current_path.unlink()
                    console.print(f"{prefix} {tag} [green]✔ DELETED DUPLICATE:[/green] {current_path}")
                    stats.deleted += 1
                    ctx.log_action("DELETED", current_path, target_path, pat_name)
                except OSError as e:
                    err_console.print(f"{prefix} [red]✖ DELETE ERROR:[/red] {current_path} ({e})")
                    stats.errors += 1
                    ctx.log_action("ERROR_DELETE", current_path, target_path, str(e))
            else:
                console.print(f"{prefix} {tag} [green]✔ [DRY RUN] DELETE DUPLICATE:[/green] {current_path}")
                stats.deleted += 1
                ctx.log_action("DRY_DELETE", current_path, target_path, pat_name)

        # --- SCENARIO 2: NO COLLISION (SAFE RENAME) ---
        else:
            if not ctx.auto_rename:
                console.print(f"{prefix} {tag} [cyan]❓ SAFE RENAME:[/cyan] {current_path} → [bold]{target_path.name}[/bold]")
                choice = prompt_user(f"Rename to '{target_path.name}'?")
                if choice == "q":
                    console.print("      [dim]Aborted by user.[/dim]")
                    break
                elif choice == "a":
                    ctx.auto_rename = True
                    choice = "y"

                if choice != "y":
                    console.print("      [dim]Skipped.[/dim]")
                    stats.skipped += 1
                    continue

            if not dry_run:
                try:
                    if target_path.exists():
                        raise FileExistsError(f"Target '{target_path}' appeared during execution")
                    current_path.rename(target_path)
                    console.print(f"{prefix} {tag} [green]✔ RENAMED:[/green] {current_path} → {target_path.name}")
                    stats.renamed += 1
                    ctx.log_action("RENAMED", current_path, target_path, pat_name)
                except OSError as e:
                    err_console.print(f"{prefix} [red]✖ RENAME ERROR:[/red] {current_path} ({e})")
                    stats.errors += 1
                    ctx.log_action("ERROR_RENAME", current_path, target_path, str(e))
            else:
                ctx.virtual_existing.add(target_path)
                ctx.virtual_size[target_path] = size_cur
                ctx.virtual_source_map[target_path] = current_path
                console.print(f"{prefix} {tag} [green]✔ [DRY RUN] RENAME:[/green] {current_path} → {target_path.name}")
                stats.renamed += 1
                ctx.log_action("DRY_RENAME", current_path, target_path, pat_name)

    print_summary(stats, total_matches)


if __name__ == "__main__":
    app()