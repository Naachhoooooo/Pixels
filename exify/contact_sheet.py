import os
import glob
import math
import concurrent.futures
from pathlib import Path

# Try to import necessary libraries, but fail gracefully if not available.
try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = None

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

try:
    os.environ["OPENCV_FFMPEG_LOGLEVEL"] = "-8"
    os.environ["FFMPEG_LOGLEVEL"] = "quiet"
    os.environ["OPENCV_LOG_LEVEL"] = "FATAL"
    import cv2
except ImportError:
    cv2 = None

# Common media extensions defined for pixels
MEDIA_EXTS = {
    ".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".bmp", ".dng",
    ".mp4", ".mov", ".m4v", ".3gp"
}

def clean_exports_folder(exports_dir: str, prefix: str = None):
    """Deletes all files in the exports directory matching prefix (or all files if prefix is None)."""
    if not os.path.exists(exports_dir):
        os.makedirs(exports_dir, exist_ok=True)
        return
    for item in os.listdir(exports_dir):
        fp = os.path.join(exports_dir, item)
        if os.path.isfile(fp) or os.path.islink(fp):
            if prefix is None or item.startswith(prefix):
                try:
                    os.unlink(fp)
                except OSError:
                    pass

def get_thumbnail(filepath: str, size=(250, 250)):
    """Extracts a thumbnail from an image or video, preserving aspect ratio by cropping."""
    ext = os.path.splitext(filepath)[1].lower()
    is_video = ext in {'.mp4', '.mov', '.m4v', '.3gp'}
    
    img = None
    try:
        if is_video and cv2:
            cap = cv2.VideoCapture(filepath)
            ret, frame = cap.read()
            if ret:
                frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                img = Image.fromarray(frame_rgb)
            cap.release()
        elif not is_video and Image:
            with Image.open(filepath) as im:
                img = im.copy()
                if img.mode != 'RGB':
                    img = img.convert('RGB')
    except Exception:
        return None

    if img:
        # Crop to square
        width, height = img.size
        new_size = min(width, height)
        left = (width - new_size) / 2
        top = (height - new_size) / 2
        right = (width + new_size) / 2
        bottom = (height + new_size) / 2
        img = img.crop((left, top, right, bottom))
        img.thumbnail(size)
        return img
    return None

def draw_text_on_image(img, top_text, bottom_text=None):
    """Draws a semi-transparent black bar with white text at the bottom."""
    draw = ImageDraw.Draw(img)
    width, height = img.size
    
    try:
        font = ImageFont.truetype("arial.ttf", 14)
        font_small = ImageFont.truetype("arial.ttf", 12)
    except IOError:
        font = ImageFont.load_default()
        font_small = font
        
    banner_height = 40 if bottom_text else 24
    draw.rectangle(
        [(0, height - banner_height), (width, height)],
        fill=(0, 0, 0, 190)
    )
    
    def draw_centered(text, y, fnt):
        bbox = draw.textbbox((0, 0), text, font=fnt)
        w = bbox[2] - bbox[0]
        if w > width - 10:
            text = text[:15] + "..."
            bbox = draw.textbbox((0, 0), text, font=fnt)
            w = bbox[2] - bbox[0]
        x = (width - w) / 2
        draw.text((x, y), text, font=fnt, fill=(255, 255, 255))

    if bottom_text:
        draw_centered(top_text, height - banner_height + 4, font)
        draw_centered(bottom_text, height - banner_height + 22, font_small)
    else:
        draw_centered(top_text, height - banner_height + 4, font)

    return img

def _load_scan_cache(app_root: str) -> dict[str, str]:
    """Loads latest scan full CSV timestamp index for instant metadata lookups."""
    date_map = {}
    reports_dir = os.path.join(app_root, "reports")
    if not os.path.exists(reports_dir):
        return date_map
    scan_csvs = [
        f for f in os.listdir(reports_dir)
        if (f in ("Scan Report - Full Library.csv", "Scan - Full.csv", "scan full.csv") or f.startswith("scan full ")) and f.endswith(".csv")
    ]
    if not scan_csvs:
        return date_map
    scan_csvs.sort(key=lambda x: os.path.getmtime(os.path.join(reports_dir, x)), reverse=True)
    latest_scan = os.path.join(reports_dir, scan_csvs[0])
    try:
        import pandas as pd
        df = pd.read_csv(latest_scan, usecols=["filepath", "DateTimeOriginal", "CreateDate"], low_memory=False)
        for _, r in df.iterrows():
            fp_norm = os.path.normpath(str(r["filepath"])).lower()
            dto = str(r["DateTimeOriginal"]) if pd.notna(r["DateTimeOriginal"]) else ""
            cd = str(r["CreateDate"]) if pd.notna(r["CreateDate"]) else ""
            date_map[fp_norm] = dto if dto and dto != "nan" else (cd if cd and cd != "nan" else "")
    except Exception:
        pass
    return date_map

def create_contact_sheet(
    folder_path: str,
    exif_data: list = None,
    filter_date: str = None,
    start_time: str = None,
    end_time: str = None,
    outliers_only: bool = False
) -> dict:
    if not Image:
        return {"ok": False, "error": "Pillow is not installed. Contact sheet generation failed."}
        
    if not os.path.isdir(folder_path):
        return {"ok": False, "error": f"Folder not found: {folder_path}"}
        
    # Security Check: Target folder MUST be in D:\RClone - Active
    WORKSPACE_ROOT = r"D:\RClone - Active"
    if not os.path.abspath(folder_path).lower().startswith(WORKSPACE_ROOT.lower()):
        return {"ok": False, "error": f"Access Denied: Path must be within {WORKSPACE_ROOT}"}

    import sys
    if getattr(sys, 'frozen', False):
        app_root = os.path.dirname(sys.executable)
    else:
        app_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    exports_dir = os.path.join(app_root, "exports")
    clean_exports_folder(exports_dir)
    
    # 1. Build timestamp map: prefer exif_data passed from UI, fallback to scan_full cache
    exif_map = {}
    if exif_data:
        for item in exif_data:
            name = item.get('name')
            dt = item.get('date', '')
            if name and dt:
                exif_map[name.lower()] = dt

    # Load scan cache for any missing entries or if exif_data was not provided
    scan_date_map = _load_scan_cache(app_root)

    # 2. Gather media files and parse timestamps
    files_info = []
    for entry in os.scandir(folder_path):
        if entry.is_file():
            ext = os.path.splitext(entry.name)[1].lower()
            if ext in MEDIA_EXTS:
                fp_norm = os.path.normpath(entry.path).lower()
                raw_date = exif_map.get(entry.name.lower(), "")
                if not raw_date:
                    raw_date = scan_date_map.get(fp_norm, "")

                iso_ts = ""
                display_ts = ""
                if raw_date and not raw_date.startswith("0000") and not raw_date.startswith("1970"):
                    clean = raw_date.strip().split("+")[0].split("Z")[0].strip()
                    parts = clean.split(" ")
                    if len(parts) == 2:
                        d_part = parts[0].replace(":", "-")
                        t_part = parts[1]
                        iso_ts = f"{d_part} {t_part}"
                        display_ts = f"{d_part} {t_part[:5]}"
                    else:
                        iso_ts = clean
                        display_ts = clean
                else:
                    display_ts = "NO DATE"

                files_info.append({
                    "path": entry.path,
                    "name": entry.name,
                    "raw_date": raw_date,
                    "iso_ts": iso_ts,
                    "display_ts": display_ts
                })

    if not files_info:
        return {"ok": False, "error": f"No media files found in {folder_name}"}

    folder_name = os.path.basename(os.path.normpath(folder_path))
    sanitized_folder = "".join(ch if ch.isalnum() or ch in (" ", "_", "-") else "_" for ch in folder_name).replace(" ", "_")
    tag_parts = []

    # 3. Apply Date & Time Filtering
    if filter_date:
        norm_filter_date = filter_date.replace(":", "-").strip()
        files_info = [f for f in files_info if f["iso_ts"].startswith(norm_filter_date)]
        tag_parts.append(f"date_{norm_filter_date}")

    if start_time:
        norm_start = start_time.replace(":", "-").strip()
        files_info = [f for f in files_info if f["iso_ts"] and f["iso_ts"] >= norm_start]
        tag_parts.append(f"from_{norm_start.replace(' ', '_').replace(':', '-')}")

    if end_time:
        norm_end = end_time.replace(":", "-").strip()
        files_info = [f for f in files_info if f["iso_ts"] and f["iso_ts"] <= norm_end]
        tag_parts.append(f"to_{norm_end.replace(' ', '_').replace(':', '-')}")

    if outliers_only:
        try:
            engine_dir = os.path.join(app_root, "engine")
            if engine_dir not in sys.path:
                sys.path.insert(0, engine_dir)
            from anomaly_engine import extract_folder_window
            start_w, end_w = extract_folder_window(folder_name)
            if start_w and end_w:
                import pandas as pd
                outliers = []
                for f in files_info:
                    if f["iso_ts"]:
                        try:
                            f_dt = pd.to_datetime(f["iso_ts"])
                            if f_dt < start_w or f_dt > end_w:
                                outliers.append(f)
                        except Exception:
                            pass
                    else:
                        outliers.append(f)
                files_info = outliers
                tag_parts.append("outliers")
        except Exception:
            pass

    if not files_info:
        return {"ok": False, "error": "No media files match the specified date/time filter criteria."}

    tag_str = "_" + "_".join(tag_parts) if tag_parts else ""

    # 4. Strict Chronological Sorting by Date and Time
    files_info.sort(key=lambda x: (0 if x["iso_ts"] else 1, x["iso_ts"], x["name"]))
    
    # Settings
    thumb_size = 250
    cols = 6
    rows = 6
    max_per_sheet = cols * rows
    padding = 10
    
    chunks = [files_info[i:i + max_per_sheet] for i in range(0, len(files_info), max_per_sheet)]
    sheet_count = 0

    # 5. Parallel Thumbnail Generation per Chunk
    for i, chunk in enumerate(chunks, 1):
        actual_cols = min(cols, len(chunk))
        actual_rows = math.ceil(len(chunk) / cols)
        sheet_width = (actual_cols * thumb_size) + ((actual_cols + 1) * padding)
        sheet_height = (actual_rows * thumb_size) + ((actual_rows + 1) * padding)
        
        sheet_img = Image.new('RGB', (sheet_width, sheet_height), color=(30, 30, 30))

        # Parallel extraction of all thumbnails in this chunk (up to 8 threads)
        paths = [f['path'] for f in chunk]
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(paths) or 1)) as executor:
            thumbnails = list(executor.map(lambda p: get_thumbnail(p, size=(thumb_size, thumb_size)), paths))

        for idx, (file_obj, thumb) in enumerate(zip(chunk, thumbnails)):
            col = idx % cols
            row = idx // cols
            x = padding + (col * (thumb_size + padding))
            y = padding + (row * (thumb_size + padding))
            
            if thumb:
                thumb = draw_text_on_image(thumb, file_obj['name'], file_obj['display_ts'])
                sheet_img.paste(thumb, (x, y))
            else:
                err_img = Image.new('RGB', (thumb_size, thumb_size), color=(50, 0, 0))
                draw = ImageDraw.Draw(err_img)
                draw.text((10, thumb_size / 2), "Failed to read", fill=(255, 100, 100))
                sheet_img.paste(err_img, (x, y))
                
        out_name = f"{sanitized_folder}{tag_str}_{i}.jpg"
        out_path = os.path.join(exports_dir, out_name)
        sheet_img.save(out_path, quality=85)
        sheet_count += 1
        
    return {"ok": True, "count": sheet_count, "exports_dir": exports_dir}
