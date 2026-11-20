import csv
import json
import os
import argparse
import sys
import hashlib
import logging
from rich.console import Console
from rich.progress import Progress, TextColumn, BarColumn

console = Console()
log = logging.getLogger(__name__)
log.setLevel(logging.WARNING)

DEFAULT_CSV_PATH = "anomaly_report.csv"
DEFAULT_OUTPUT_HTML = "analyst_console.html"

def generate_thumbnails(rows: list, output_path: str, saved_state: dict | None = None, quiet: bool = False):
    script_dir = os.path.dirname(os.path.abspath(__file__))
    thumb_dir = os.path.join(os.path.dirname(script_dir), 'cache', 'anomaly')
    
    try:
        from PIL import Image
    except ImportError:
        log.warning("Pillow not found. Skipping thumbnail generation. (Run: pip install Pillow)")
        return
        
    try:
        from pillow_heif import register_heif_opener
        register_heif_opener()
    except ImportError:
        if not quiet:
            log.info("pillow_heif not found. HEIC thumbnails will fail. (Run: pip install pillow-heif)")
        
    try:
        os.environ["OPENCV_FFMPEG_LOGLEVEL"] = "-8"
        os.environ["FFMPEG_LOGLEVEL"] = "quiet"
        os.environ["OPENCV_LOG_LEVEL"] = "FATAL"
        import cv2
    except ImportError:
        cv2 = None
        if not quiet:
            log.info("opencv-python not found. Video thumbnails will be skipped. (Run: pip install opencv-python)")
        
    os.makedirs(thumb_dir, exist_ok=True)
    if not quiet:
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
    generated, reused, errors = 0, 0, 0
    error_reasons = set()
    total = len(unique_paths)
    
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
    for i, filepath in enumerate(unique_paths, 1):
        progress.update(task, completed=i)
            
        if not os.path.exists(filepath):
            continue
            
        ext = os.path.splitext(filepath)[1].lower()
        is_video = ext in ['.mp4', '.mov', '.m4v', '.3gp', '.avi']
        is_img = ext in ['.jpg', '.jpeg', '.png', '.bmp', '.webp', '.heic']
        
        if not is_img and not is_video:
            continue
            
        # Match folderizer's thumbnailer.py logic exactly so they share cache
        from pathlib import Path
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
        
        # Absolute URI so HTML can load it from anywhere
        path_to_thumb[filepath] = "file:///" + thumb_path_abs.replace('\\', '/')
        
        if os.path.exists(thumb_path_abs):
            reused += 1
            continue
            
        try:
            if is_video and cv2:
                cap = cv2.VideoCapture(filepath)
                ret, frame = cap.read()
                if ret:
                    frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    img = Image.fromarray(frame_rgb)
                    img.thumbnail((150, 150))
                    img.save(thumb_path_abs, 'JPEG', quality=60)
                    generated += 1
                cap.release()
            elif is_img:
                with Image.open(filepath) as img:
                    img = img.convert('RGB')
                    img.thumbnail((150, 150))
                    img.save(thumb_path_abs, 'JPEG', quality=60)
                generated += 1
        except Exception as e:
            errors += 1
            error_msg = str(e).split('\n')[0]
            error_reasons.add(f"{ext.upper()}: {error_msg}")
            
    progress.stop()
    if not quiet:
        console.print(f"  [dim]Thumbnail processing complete. Generated: {generated} | Cached: {reused} | Errors: {errors}[/dim]")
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

def enrich_exif_dates(rows: list, csv_path: str):
    needed = [r for r in rows if not r.get('exif_date') and r.get('filepath')]
    if not needed:
        return
    search_dirs = [
        os.path.dirname(os.path.abspath(csv_path)),
        os.path.join(os.path.dirname(os.path.abspath(csv_path)), '..', 'reports'),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'reports')
    ]
    scan_csv = None
    for d in search_dirs:
        if os.path.isdir(d):
            candidates = [os.path.join(d, f) for f in os.listdir(d) if f.startswith('scan full') and f.endswith('.csv')]
            if candidates:
                candidates.sort(key=os.path.getmtime, reverse=True)
                scan_csv = candidates[0]
                break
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

def generate_dashboard(csv_path: str, output_path: str, state_file: str | None = None, quiet: bool = False) -> None:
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

    enrich_exif_dates(rows, csv_path)
    generate_thumbnails(rows, output_path, saved_state=saved_state_full, quiet=quiet)
    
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
            style = '\n'.join(open(p, 'r', encoding='utf-8').read() for p in css_parts if os.path.exists(p))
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
            os.path.join(templates_dir, 'anomaly', 'js', 'sidebar.js'),
            os.path.join(templates_dir, 'anomaly', 'js', 'app.js'),
        ])

        if any(os.path.exists(p) for p in js_parts):
            app = '\n'.join(open(p, 'r', encoding='utf-8').read() for p in js_parts if os.path.exists(p))
        else:
            with open(os.path.join(templates_dir, 'anomaly_app.js'), 'r', encoding='utf-8') as f:
                app = f.read()
    except FileNotFoundError as e:
        log.error(f"Template not found: {e}. Ensure the 'templates' directory exists beside this script.")
        sys.exit(1)

    html = html.replace('__STYLE_CSS__', style)
    html = html.replace('__APP_JS__', app)
    html = html.replace('__ENGINE_META_PY__', json.dumps(ENGINE_META_PY))
    html = html.replace('__JSON_DATA__', json.dumps(rows))
    html = html.replace('__SAVED_STATE_FULL__', json.dumps(saved_state_full))
    html = html.replace('__STATE_FILE_PATH__', json.dumps(state_file or ''))
    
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
        "-q", "--quiet", action="store_true",
        help="Suppress informational console output"
    )
    return parser.parse_args()

if __name__ == "__main__":
    args = parse_args()
    generate_dashboard(args.input, args.output, args.state_file, quiet=args.quiet)
