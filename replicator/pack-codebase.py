#!/usr/bin/env python3
"""
pack-codebase.py
Packs all source code files in a directory into a single structured text file
optimized for sharing with LLMs (e.g., Google Gemini, Claude, ChatGPT).
"""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
import sys

DEFAULT_EXCLUDE_DIRS = {
    "__pycache__",
    ".git",
    ".github",
    ".idea",
    ".vscode",
    "logs",
    "log",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "dist",
    "build",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
}

DEFAULT_EXCLUDE_EXTENSIONS = {
    ".pyc",
    ".pyo",
    ".pyd",
    ".log",
    ".jsonl",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".ico",
    ".svg",
    ".webp",
    ".mp4",
    ".mov",
    ".avi",
    ".mkv",
    ".zip",
    ".tar",
    ".gz",
    ".7z",
    ".rar",
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".bin",
    ".db",
    ".sqlite",
    ".sqlite3",
}

DEFAULT_EXCLUDE_FILENAMES = {
    "launch.bat",
    "rclone-excludes.txt",
}

LANGUAGE_MAP = {
    ".py": "python",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".ini": "ini",
    ".cfg": "ini",
    ".md": "markdown",
    ".txt": "text",
    ".sh": "bash",
    ".bash": "bash",
    ".ps1": "powershell",
    ".bat": "batch",
    ".cmd": "batch",
    ".js": "javascript",
    ".ts": "typescript",
    ".html": "html",
    ".css": "css",
    ".rs": "rust",
    ".go": "go",
    ".sql": "sql",
}


def is_binary(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            chunk = f.read(1024)
            if b"\x00" in chunk:
                return True
            return False
    except Exception:
        return True


def collect_files(target_dir: Path, output_file: Path, self_scripts: set[Path]) -> list[Path]:
    collected: list[Path] = []
    output_resolved = output_file.resolve()

    for item in sorted(target_dir.rglob("*")):
        if not item.is_file():
            continue

        item_resolved = item.resolve()
        if item_resolved == output_resolved or item_resolved in self_scripts:
            continue

        # Check excluded directory names in path parts
        if any(part in DEFAULT_EXCLUDE_DIRS for part in item.parts):
            continue

        if item.suffix.lower() in DEFAULT_EXCLUDE_EXTENSIONS:
            continue

        if item.name.lower() in DEFAULT_EXCLUDE_FILENAMES:
            continue

        if is_binary(item):
            continue

        collected.append(item)

    return sorted(collected, key=lambda p: str(p.relative_to(target_dir)).lower())


def build_pack(target_dir: Path, output_file: Path) -> tuple[int, int, int]:
    self_path = Path(__file__).resolve()
    sibling_scripts = {self_path, target_dir / "pack-codebase.py", target_dir / "pack_codebase.py", target_dir / "pack-codebase.ps1"}

    files = collect_files(target_dir, output_file, sibling_scripts)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    total_lines = 0
    total_bytes = 0

    lines_out: list[str] = []
    lines_out.append(f"# Codebase Pack: {target_dir.name}")
    lines_out.append(f"- Generated: {timestamp}")
    lines_out.append(f"- Root Path: {target_dir.resolve()}")
    lines_out.append(f"- Files Count: {len(files)}")
    lines_out.append("")
    lines_out.append("## Table of Contents")
    for f in files:
        rel = f.relative_to(target_dir).as_posix()
        try:
            fc = f.read_text(encoding="utf-8", errors="replace")
            f_lines = len(fc.splitlines())
            f_bytes = len(fc.encode("utf-8"))
            total_lines += f_lines
            total_bytes += f_bytes
            lines_out.append(f"- `{rel}` ({f_lines:,} lines, {f_bytes:,} bytes)")
        except Exception as e:
            lines_out.append(f"- `{rel}` (error reading: {e})")

    lines_out.append(f"\n- **Total Metrics**: {len(files)} files, {total_lines:,} lines, {total_bytes / 1024:.1f} KB")
    lines_out.append("\n" + "=" * 80 + "\n")

    for f in files:
        rel = f.relative_to(target_dir).as_posix()
        ext = f.suffix.lower()
        lang = LANGUAGE_MAP.get(ext, "")
        try:
            content = f.read_text(encoding="utf-8", errors="replace")
            file_line_count = len(content.splitlines())
            file_byte_count = len(content.encode("utf-8"))
        except Exception as e:
            content = f"[Error reading file: {e}]"
            file_line_count = 0
            file_byte_count = 0

        lines_out.append(f"### File: {rel} ({file_line_count} lines, {file_byte_count:,} bytes)")
        lines_out.append(f"```{lang}")
        lines_out.append(content.rstrip("\r\n"))
        lines_out.append("```\n")
        lines_out.append("-" * 60 + "\n")

    full_output = "\n".join(lines_out)
    output_file.write_text(full_output, encoding="utf-8")
    return len(files), total_lines, len(full_output.encode("utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Pack codebase files into a single text file for sharing with Gemini or other LLMs."
    )
    script_dir = Path(__file__).parent.resolve()
    parser.add_argument(
        "directory",
        nargs="?",
        default=str(script_dir),
        help=f"Target codebase directory (default: {script_dir})",
    )
    parser.add_argument(
        "-o",
        "--output",
        default="codebase.txt",
        help="Output file path (default: codebase.txt in the target directory)",
    )

    args = parser.parse_args()
    target_dir = Path(args.directory).resolve()

    if not target_dir.is_dir():
        print(f"Error: '{target_dir}' is not a valid directory.", file=sys.stderr)
        sys.exit(1)

    out_path = Path(args.output)
    if not out_path.is_absolute():
        out_path = target_dir / out_path

    print(f"Packing codebase in '{target_dir}'...")
    count, lines, size = build_pack(target_dir, out_path)
    print(f"Done! Packed {count} files ({lines:,} lines, {size / 1024:.1f} KB) into '{out_path}'.")


if __name__ == "__main__":
    main()

