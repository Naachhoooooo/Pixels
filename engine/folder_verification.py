#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os
import sys
import json
import tempfile
import time
import hashlib
import argparse
import logging
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import defaultdict
from rich.console import Console
from rich.progress import Progress, BarColumn, TextColumn, TimeElapsedColumn

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass

console = Console(force_terminal=True)
log = logging.getLogger("verifier")
# suppress default logging
log.setLevel(logging.WARNING)

IMAGE_EXT    = frozenset({'.jpg', '.jpeg', '.heic', '.heif', '.png', '.webp', '.dng', '.gif', '.bmp'})
VIDEO_EXT    = frozenset({'.mp4', '.mov', '.3gp'})
AUDIO_EXT    = frozenset({'.m4a', '.mp3'})
DOCUMENT_EXT = frozenset({'.pdf'})
ALL_EXT      = IMAGE_EXT | VIDEO_EXT | AUDIO_EXT | DOCUMENT_EXT

def hash_file(filepath: Path, cached_data: dict = None, chunk_size: int = 1024 * 1024 * 4) -> tuple[str, str, str, int, float]:
    """Computes SHA-256 hash for a file. Returns (filename, full_hash, partial_hash, size, mtime)."""
    try:
        stat = filepath.stat()
        size = stat.st_size
        mtime = stat.st_mtime
        
        # Fast path: trust cached hash if size and mtime are identical
        if cached_data and cached_data.get('size') == size and cached_data.get('mtime') == mtime and cached_data.get('hash'):
            return filepath.name, cached_data['hash'], cached_data.get('partial_hash', ''), size, mtime

        # Slow path (full hash)
        h_full = hashlib.sha256()
        h_partial = hashlib.sha256()
        
        with open(filepath, 'rb') as f:
            bytes_read = 0
            while chunk := f.read(chunk_size):
                if bytes_read == 0:
                    h_partial.update(chunk[:1024 * 1024])
                h_full.update(chunk)
                bytes_read += len(chunk)
                
        return filepath.name, h_full.hexdigest(), h_partial.hexdigest(), size, mtime
    except OSError:
        return filepath.name, "missing", "missing", 0, 0.0

def discover_library(scan_dir: str) -> tuple[list[Path], list[Path]]:
    found_files = []
    found_dirs = []
    for root, dirs, filenames in os.walk(scan_dir):
        # Skip hidden/system folders
        dirs[:] = [d for d in dirs if not d.startswith('.') and not d.startswith('$')]
        for d in dirs:
            found_dirs.append(Path(root) / d)
        for fname in filenames:
            p = Path(root) / fname
            if p.suffix.lower() in ALL_EXT:
                found_files.append(p)
    return found_files, found_dirs

def discover_files(scan_dir: str) -> list[Path]:
    files, _ = discover_library(scan_dir)
    return files

class ManifestTracker:
    def __init__(self, manifest_path: str):
        self.manifest_path = manifest_path
        self.state = {}
        self.load()

    def load(self):
        if os.path.exists(self.manifest_path):
            try:
                with open(self.manifest_path, 'r', encoding='utf-8') as f:
                    self.state = json.load(f)
            except Exception as e:
                log.warning(f"Could not load manifest: {e}")
                self.state = {}

    def save(self):
        tmp_path = None
        try:
            parent_dir = os.path.dirname(os.path.abspath(self.manifest_path))
            os.makedirs(parent_dir, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=parent_dir,
                prefix=".manifest_",
                suffix=".tmp",
                delete=False,
            ) as tf:
                tmp_path = tf.name
                json.dump(self.state, tf, indent=2, ensure_ascii=False)
                tf.flush()
                os.fsync(tf.fileno())
            os.replace(tmp_path, self.manifest_path)
        except Exception as e:
            log.error(f"Failed to save manifest: {e}")
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass

    def update_from_scan(self, folders_data: dict, scan_dir: str):
        """
        folders_data: { relative_folder_path: { files: [{"name": .., "hash": .., "size": ..}] } }
        """
        # Build canonical casing lookup from current disk scan (prevents Windows NTFS case-only duplicate keys)
        scanned_norm_to_actual: dict[str, str] = {}
        for rel in folders_data.keys():
            scanned_norm_to_actual[rel.lower()] = rel
            if rel != 'root':
                parts = rel.split('/')
                for i in range(1, len(parts)):
                    parent = '/'.join(parts[:i])
                    scanned_norm_to_actual.setdefault(parent.lower(), parent)

        for old_key in list(self.state.keys()):
            old_f = self.state.get(old_key)
            if not isinstance(old_f, dict):
                continue
            actual_key = scanned_norm_to_actual.get(old_key.lower())
            if actual_key and actual_key != old_key:
                if actual_key not in self.state:
                    old_f['path'] = actual_key
                    old_f['name'] = os.path.basename(actual_key) or actual_key
                    old_f['removed'] = False
                    self.state[actual_key] = old_f
                else:
                    target_f = self.state[actual_key]
                    if not target_f.get('verified') and old_f.get('verified'):
                        for attr in ('verified', 'last_verified', 'last_verified_fingerprint', 'last_verified_children', 'needs_reverification'):
                            target_f[attr] = old_f.get(attr)
                del self.state[old_key]

        # Check actual existence on disk (and exact canonical casing when present)
        for key, f in self.state.items():
            actual_key = scanned_norm_to_actual.get(key.lower())
            if actual_key == key:
                f['removed'] = False
            elif actual_key and actual_key != key:
                f['removed'] = True
            elif os.path.isdir(os.path.join(scan_dir, f['path'])):
                f['removed'] = False
            else:
                f['removed'] = True
            
        for rel_path, data in folders_data.items():
            files = sorted(data['files'], key=lambda x: x['name'])
            
            # Compute folder fingerprint
            # format: child_name, type, hash
            fp_hasher = hashlib.sha256()
            for child in files:
                fp_hasher.update(f"{child['name']}|F|{child['hash']}".encode('utf-8'))
            fingerprint = fp_hasher.hexdigest()
            
            if rel_path in self.state:
                folder = self.state[rel_path]
                folder['removed'] = False
                folder['children'] = files
                
                # Check for changes if it was previously verified
                if folder.get('verified'):
                    if fingerprint != folder.get('last_verified_fingerprint'):
                        folder['needs_reverification'] = True
                        folder['verified'] = False
                folder['fingerprint'] = fingerprint
                folder['item_count'] = len(files)
            else:
                # Check for cryptographic folder migration (moved or renamed folder)
                migrated_from = None
                empty_fp = hashlib.sha256().hexdigest()
                if fingerprint not in ("-", empty_fp):
                    for old_path, old_f in list(self.state.items()):
                        if old_f.get('removed'):
                            old_fp = old_f.get('last_verified_fingerprint') or old_f.get('fingerprint')
                            if old_fp == fingerprint:
                                migrated_from = old_path
                                break

                if migrated_from:
                    old_f = self.state[migrated_from]
                    self.state[rel_path] = {
                        "name": os.path.basename(rel_path) or rel_path,
                        "path": rel_path,
                        "is_leaf": True,
                        "item_count": len(files),
                        "fingerprint": fingerprint,
                        "children": files,
                        "verified": old_f.get('verified', False),
                        "last_verified": old_f.get('last_verified'),
                        "last_verified_fingerprint": old_f.get('last_verified_fingerprint') or fingerprint,
                        "last_verified_children": old_f.get('last_verified_children') or files,
                        "needs_reverification": old_f.get('needs_reverification', False),
                        "removed": False,
                        "migrated_from": migrated_from
                    }
                    del self.state[migrated_from]
                    log.info("Migrated folder metadata: %s -> %s", migrated_from, rel_path)
                else:
                    self.state[rel_path] = {
                        "name": os.path.basename(rel_path) or rel_path,
                        "path": rel_path,
                        "is_leaf": True, # Will compute parents later
                        "item_count": len(files),
                        "fingerprint": fingerprint,
                        "children": files,
                        "verified": False,
                        "last_verified": None,
                        "last_verified_fingerprint": None,
                        "last_verified_children": [],
                        "needs_reverification": False,
                        "removed": False
                    }
                
        # Compute parent relationships and leaf status
        folder_paths = set(self.state.keys())
        for path in list(folder_paths):
            parts = path.split('/')
            for i in range(1, len(parts)):
                parent = '/'.join(parts[:i])
                if parent not in self.state:
                    self.state[parent] = {
                        "name": parts[i-1],
                        "path": parent,
                        "is_leaf": False,
                        "item_count": 0,
                        "fingerprint": "-",
                        "children": [],
                        "verified": False,
                        "last_verified": None,
                        "last_verified_fingerprint": None,
                        "last_verified_children": [],
                        "needs_reverification": False,
                        "removed": False
                    }
                else:
                    self.state[parent]["is_leaf"] = False

def _safe_json_for_html(raw_json: str) -> str:
    """Validate and escape JSON for safe embedding inside HTML <script> tags."""
    try:
        parsed = json.loads(raw_json)
    except Exception:
        parsed = {}
    return (
        json.dumps(parsed, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def generate_html(manifest_path: str, output_path: str, scan_dir: str = ""):
    script_dir = os.path.dirname(os.path.abspath(__file__))
    templates_dir = os.path.join(script_dir, 'templates')
    
    try:
        with open(manifest_path, 'r', encoding='utf-8') as f:
            manifest_json = f.read()
    except Exception as e:
        log.error(f"Failed to read manifest for HTML generation: {e}")
        manifest_json = "{}"

    try:
        verif_html = os.path.join(templates_dir, 'verification', 'folder.html')
        if not os.path.exists(verif_html):
            verif_html = os.path.join(templates_dir, 'verification', 'report.html')
        if not os.path.exists(verif_html):
            verif_html = os.path.join(templates_dir, 'verification', 'folder_verification.html')
        if not os.path.exists(verif_html):
            verif_html = os.path.join(templates_dir, 'folder_verification.html')
        with open(verif_html, 'r', encoding='utf-8') as f:
            html = f.read()

        theme_css = os.path.join(templates_dir, 'verification', 'css', 'theme.css')
        modal_css = os.path.join(templates_dir, 'verification', 'css', 'modal.css')
        if not os.path.exists(modal_css):
            modal_css = os.path.join(templates_dir, 'verification', 'css', 'diff_modal.css')

        css_parts = []
        if os.path.exists(theme_css):
            css_parts.append(theme_css)
        else:
            css_parts.extend([
                os.path.join(templates_dir, 'common', 'variables.css'),
                os.path.join(templates_dir, 'common', 'glassmorphism.css'),
            ])
        css_parts.append(os.path.join(templates_dir, 'verification', 'css', 'tree.css'))
        css_parts.append(modal_css)

        if all(os.path.exists(p) for p in css_parts):
            style = '\n'.join(Path(p).read_text(encoding='utf-8') for p in css_parts)
        else:
            with open(os.path.join(templates_dir, 'verification_style.css'), 'r', encoding='utf-8') as f:
                style = f.read()

        tree_js = os.path.join(templates_dir, 'verification', 'js', 'tree.js')
        if not os.path.exists(tree_js):
            tree_js = os.path.join(templates_dir, 'verification', 'js', 'tree_builder.js')

        modal_js = os.path.join(templates_dir, 'verification', 'js', 'modal.js')
        if not os.path.exists(modal_js):
            modal_js = os.path.join(templates_dir, 'verification', 'js', 'diff_modal.js')

        js_parts = [
            os.path.join(templates_dir, 'verification', 'js', 'app.js'),
            tree_js,
            os.path.join(templates_dir, 'verification', 'js', 'charts.js'),
            os.path.join(templates_dir, 'verification', 'js', 'sidebar.js'),
            modal_js,
            os.path.join(templates_dir, 'verification', 'js', 'views.js'),
        ]
        if all(os.path.exists(p) for p in js_parts):
            app = '\n'.join(Path(p).read_text(encoding='utf-8') for p in js_parts)
        else:
            with open(os.path.join(templates_dir, 'verification_app.js'), 'r', encoding='utf-8') as f:
                app = f.read()
    except FileNotFoundError as e:
        log.error(f"Template not found: {e}. Ensure the 'templates' directory exists.")
        sys.exit(1)

    safe_scan_dir = json.dumps(scan_dir.replace('\\', '/')).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')[1:-1]
    html = html.replace('__STYLE_CSS__', style)
    html = html.replace('__APP_JS__', app)
    html = html.replace('__MANIFEST_DATA__', _safe_json_for_html(manifest_json))
    html = html.replace('__SCAN_DIR__', safe_scan_dir)
    
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(html)
    log.info(f"Verification HTML saved to {output_path}")


def run_verification(scan_dir: str, manifest_path: str, output_html: str, workers: int = 4, quiet: bool = False):
    t_start = time.time()
    if not quiet:
        console.print(f"[dim]Discovering files and folders in {scan_dir}...[/dim]")
    files, dirs = discover_library(scan_dir)
    total = len(files)
    total_folders = len(dirs)
    if not quiet:
        console.print(f"[dim]Found {total} files across {total_folders} folders. Hashing...[/dim]")

    # Calculate end folders breakdown
    folder_file_counts = defaultdict(int)
    for p in files:
        folder_file_counts[p.parent] += 1
    media_folders_count = len(folder_file_counts)
    structural_folders = max(0, total_folders - media_folders_count)
    folder_done_counts = defaultdict(int)
    leaf_folders_verified = 0

    tracker = ManifestTracker(manifest_path)
    
    file_cache = {}
    for rel_path, folder in tracker.state.items():
        for child in folder.get('children', []):
            key_dir = 'root' if rel_path == '.' else rel_path
            key = child['name'] if key_dir == 'root' else f"{key_dir}/{child['name']}"
            file_cache[key.lower()] = child

    # Group by relative folder - initialize with all discovered directories
    folders_data = defaultdict(lambda: {'files': []})
    for d in dirs:
        rel_dir = os.path.relpath(d, scan_dir).replace('\\', '/')
        if rel_dir and rel_dir != '.':
            folders_data[rel_dir]  # ensure directory entry exists
    
    with Progress(
        TextColumn("[cyan]  Verifying Folders"),
        BarColumn(bar_width=35),
        TextColumn("[cyan]{task.percentage:>3.1f}%"),
        TextColumn("[bold cyan]{task.fields[verified]}/{task.fields[total_folders]} folders[/]"),
        TimeElapsedColumn(),
        console=console,
        transient=True
    ) as progress:
        task = progress.add_task("Verifying", total=total, verified=0, total_folders=total_folders)
        with ThreadPoolExecutor(max_workers=workers) as executor:
            future_to_path = {executor.submit(hash_file, p, file_cache.get((p.name if os.path.relpath(p.parent, scan_dir).replace('\\', '/') == '.' else f"{os.path.relpath(p.parent, scan_dir).replace('\\', '/')}/{p.name}").lower())): p for p in files}
            
            for future in as_completed(future_to_path):
                p = future_to_path[future]
                try:
                    name, file_hash, partial, size, mtime = future.result()
                    rel_dir = os.path.relpath(p.parent, scan_dir).replace('\\', '/')
                    if rel_dir == '.': rel_dir = 'root'
                    folders_data[rel_dir]['files'].append({
                        "name": name,
                        "hash": file_hash,
                        "partial_hash": partial,
                        "size": size,
                        "mtime": mtime
                    })
                except Exception as e:
                    console.print(f"[bold red]Error hashing {p}: {e}[/bold red]")
                
                folder_done_counts[p.parent] += 1
                if folder_done_counts[p.parent] == folder_file_counts[p.parent]:
                    leaf_folders_verified += 1
                
                # Advance verified count proportionally across all folders
                current_verified = leaf_folders_verified + int((leaf_folders_verified / max(1, media_folders_count)) * structural_folders)
                progress.update(task, advance=1, verified=min(current_verified, total_folders))
                
    if not quiet:
        console.print("[bold green][SUCCESS][/bold green] Hashing complete.")
        console.print("[dim]Updating manifest state...[/dim]")
    tracker.update_from_scan(folders_data, scan_dir)
    tracker.save()
    
    total_media_folders = sum(1 for f in tracker.state.values() if f.get('item_count', 0) > 0 and not f.get('removed'))
    verified_folders = sum(1 for f in tracker.state.values() if f.get('item_count', 0) > 0 and not f.get('removed') and f.get('verified') and not f.get('needs_reverification'))
    pct_verified = (verified_folders / total_media_folders * 100) if total_media_folders else 0.0
    pct_str = f"{pct_verified:.1f}%" if not pct_verified.is_integer() else f"{int(pct_verified)}%"

    if not quiet:
        console.print("[dim]Generating verification HTML...[/dim]")
    generate_html(manifest_path, output_html, scan_dir)
    console.print(f"  [bold green]✔ [/] Cryptographically hashed [cyan]{len(files):,}[/] files across [cyan]{total_media_folders:,}[/] end folders in [dim]{time.time() - t_start:.1f}s[/]")
    console.print(f"  [bold green]✔ [/] Verified end folders: [bold yellow]{verified_folders:,}[/] of [cyan]{total_media_folders:,}[/] folders — [bold yellow]{pct_str}[/]: [cyan]manifest.json[/]")
    console.print(f"  [bold green]✔ [/] Folder Verification HTML created: [cyan]{Path(output_html).name}[/]")


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scan-dir", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("-o", "--output", required=True)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("-q", "--quiet", action="store_true", help="Suppress informational console messages")
    return parser.parse_args()

if __name__ == "__main__":
    args = parse_args()
    run_verification(args.scan_dir, args.manifest, args.output, args.workers, quiet=args.quiet)
