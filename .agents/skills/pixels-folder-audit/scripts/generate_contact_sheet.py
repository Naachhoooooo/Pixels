#!/usr/bin/env python3
"""
scripts/generate_contact_sheet.py — Safe Contact Sheet Generator for Project Pixels
Compiles high-density tiled contact sheets stamped with filenames and timestamps,
sorted and filterable chronologically by date and time.

Usage:
    # Full chronological contact sheet
    python scripts/generate_contact_sheet.py "Family/Aarambharam 29 March 2021"

    # Filter to a specific date
    python scripts/generate_contact_sheet.py "Family/Aarambharam 29 March 2021" --date 2021-03-30

    # Filter to date/time range
    python scripts/generate_contact_sheet.py "Family/Aarambharam 29 March 2021" --start "2021-03-29 17:00" --end "2021-03-30 20:00"

    # Filter to outlier files only (outside the folder stated date window)
    python scripts/generate_contact_sheet.py "Family/Aarambharam 29 March 2021" --outliers
"""

import argparse
import math
import os
import sys

def find_project_root() -> str:
    curr = os.path.dirname(os.path.abspath(__file__))
    while curr and os.path.dirname(curr) != curr:
        if os.path.exists(os.path.join(curr, "engine")) and os.path.exists(os.path.join(curr, "reports")):
            return curr
        curr = os.path.dirname(curr)
    return r"c:\Users\Nachoo\Downloads\pixels"

PROJECT_ROOT = find_project_root()
EXIFY_DIR = os.path.join(PROJECT_ROOT, "exify")
DEFAULT_EXPORTS = os.path.join(PROJECT_ROOT, "exports")

sys.path.insert(0, EXIFY_DIR)
try:
    from contact_sheet import MEDIA_EXTS, get_thumbnail, draw_text_on_image, clean_exports_folder, Image
except ImportError:
    print("ERROR: Could not import contact_sheet modules from exify.")
    sys.exit(1)

def generate_sheets_for_folder(
    folder_path: str,
    output_dir: str = DEFAULT_EXPORTS,
    thumb_size: int = 250,
    cols: int = 6,
    rows: int = 6,
    filter_date: str = None,
    start_time: str = None,
    end_time: str = None,
    sort_by: str = "datetime",
    outliers_only: bool = False,
    clean: bool = True
):
    if not os.path.isabs(folder_path):
        folder_path = os.path.join(r"D:\RClone - Active", folder_path.replace("/", "\\"))

    if not os.path.exists(folder_path):
        print(f"ERROR: Directory does not exist: {folder_path}")
        return []

    folder_name = os.path.basename(folder_path.rstrip("/\\"))
    os.makedirs(output_dir, exist_ok=True)
    if clean:
        clean_exports_folder(output_dir)

    # 1. Load timestamp index from latest scan full CSV if available
    date_map = {}
    reports_dir = os.path.join(PROJECT_ROOT, "reports")
    scan_csvs = [f for f in os.listdir(reports_dir) if f.startswith("scan full ") and f.endswith(".csv")]
    if scan_csvs:
        scan_csvs.sort(key=lambda x: os.path.getmtime(os.path.join(reports_dir, x)), reverse=True)
        latest_scan = os.path.join(reports_dir, scan_csvs[0])
        try:
            import pandas as pd
            df_sc = pd.read_csv(latest_scan, usecols=["filepath", "DateTimeOriginal", "CreateDate"], low_memory=False)
            for _, r in df_sc.iterrows():
                fp_norm = os.path.normpath(str(r["filepath"])).lower()
                dto = str(r["DateTimeOriginal"]) if pd.notna(r["DateTimeOriginal"]) else ""
                cd = str(r["CreateDate"]) if pd.notna(r["CreateDate"]) else ""
                date_map[fp_norm] = dto if dto and dto != "nan" else (cd if cd and cd != "nan" else "")
        except Exception as e:
            print(f"Warning: Could not load scan CSV: {e}")

    # 2. Gather media files and parse timestamps
    files_info = []
    for entry in os.scandir(folder_path):
        if entry.is_file() and os.path.splitext(entry.name)[1].lower() in MEDIA_EXTS:
            fp_norm = os.path.normpath(entry.path).lower()
            raw_ts = date_map.get(fp_norm, "")

            # Normalize timestamp for sorting and display
            iso_ts = ""
            display_ts = ""
            if raw_ts and not raw_ts.startswith("0000") and not raw_ts.startswith("1970"):
                clean = raw_ts.strip().split("+")[0].split("Z")[0].strip()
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
                "raw_ts": raw_ts,
                "iso_ts": iso_ts,
                "display_ts": display_ts
            })

    total_found = len(files_info)
    print(f"Found {total_found} total media files in '{folder_name}'")
    if total_found == 0:
        return []

    # 3. Apply Date & Time Filtering
    filter_label_parts = []

    if filter_date:
        norm_filter_date = filter_date.replace(":", "-").strip()
        files_info = [f for f in files_info if f["iso_ts"].startswith(norm_filter_date)]
        filter_label_parts.append(f"date_{norm_filter_date}")
        print(f"  -> Filtered by date '{norm_filter_date}': {len(files_info)} files")

    if start_time:
        norm_start = start_time.replace(":", "-").strip()
        files_info = [f for f in files_info if f["iso_ts"] and f["iso_ts"] >= norm_start]
        filter_label_parts.append(f"from_{norm_start.replace(' ', '_').replace(':', '-')}")
        print(f"  -> Filtered by start time '{norm_start}': {len(files_info)} files")

    if end_time:
        norm_end = end_time.replace(":", "-").strip()
        files_info = [f for f in files_info if f["iso_ts"] and f["iso_ts"] <= norm_end]
        filter_label_parts.append(f"to_{norm_end.replace(' ', '_').replace(':', '-')}")
        print(f"  -> Filtered by end time '{norm_end}': {len(files_info)} files")

    if outliers_only:
        sys.path.insert(0, os.path.join(PROJECT_ROOT, "engine"))
        try:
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
                filter_label_parts.append("outliers")
                print(f"  -> Filtered to {len(files_info)} outliers outside window [{start_w.date()} to {end_w.date()}]")
        except Exception as e:
            print(f"Warning: Could not filter outliers: {e}")

    total_filtered = len(files_info)
    if total_filtered == 0:
        print("No files match the specified date/time filter criteria.")
        return []

    # 4. Chronological Sorting by Date and Time
    if sort_by == "datetime":
        files_info.sort(key=lambda x: (0 if x["iso_ts"] else 1, x["iso_ts"], x["name"]))
        print("Sorted all items chronologically by embedded capture date and time.")
    else:
        files_info.sort(key=lambda x: x["name"])
        print("Sorted items alphabetically by filename.")

    # 5. Generate Contact Sheets
    max_per_sheet = cols * rows
    num_sheets = math.ceil(total_filtered / max_per_sheet)
    padding = 10
    created_sheets = []

    sanitized_folder = "".join(ch if ch.isalnum() or ch in (" ", "_", "-") else "_" for ch in folder_name).replace(" ", "_")
    tag_str = "_" + "_".join(filter_label_parts) if filter_label_parts else ""

    for sheet_idx in range(num_sheets):
        start_idx = sheet_idx * max_per_sheet
        end_idx = min(start_idx + max_per_sheet, total_filtered)
        batch = files_info[start_idx:end_idx]

        actual_cols = min(cols, len(batch))
        actual_rows = math.ceil(len(batch) / cols)
        sheet_width = (actual_cols * thumb_size) + ((actual_cols + 1) * padding)
        sheet_height = (actual_rows * thumb_size) + ((actual_rows + 1) * padding)

        sheet_img = Image.new("RGB", (sheet_width, sheet_height), color=(30, 30, 30))

        for idx, f in enumerate(batch):
            c, r = idx % cols, idx // cols
            x = padding + (c * (thumb_size + padding))
            y = padding + (r * (thumb_size + padding))

            t = get_thumbnail(f["path"], size=(thumb_size, thumb_size))
            if t:
                t = draw_text_on_image(t, f["name"], f.get("display_ts", ""))
                sheet_img.paste(t, (x, y))

        out_filename = f"{sanitized_folder}{tag_str}_{sheet_idx + 1}.jpg"
        out_path = os.path.join(output_dir, out_filename)
        sheet_img.save(out_path, quality=85)
        print(f"Generated sheet {sheet_idx + 1}/{num_sheets}: {out_path}")
        created_sheets.append(out_path)

    return created_sheets

def main():
    parser = argparse.ArgumentParser(description="Safe Chronological & Filterable Contact Sheet Generator")
    parser.add_argument("folder", help="Relative or absolute folder path")
    parser.add_argument("--out", default=DEFAULT_EXPORTS, help="Output directory for generated sheets")
    parser.add_argument("--date", help="Filter files to a specific date (e.g. 2021-03-30)")
    parser.add_argument("--start", help="Filter files on or after this timestamp (e.g. '2021-03-29 17:00')")
    parser.add_argument("--end", help="Filter files on or before this timestamp (e.g. '2021-03-30 20:00')")
    parser.add_argument("--sort", choices=["datetime", "name"], default="datetime", help="Sort order (default: datetime)")
    parser.add_argument("--outliers", action="store_true", help="Filter to only files falling outside the folder window")
    parser.add_argument("--cols", type=int, default=6, help="Columns per sheet (default: 6)")
    parser.add_argument("--rows", type=int, default=6, help="Rows per sheet (default: 6)")
    parser.add_argument("--size", type=int, default=250, help="Thumbnail square size (default: 250)")
    parser.add_argument("--clean", dest="clean", action="store_true", default=True, help="Clean exports folder before generating sheets (default: True)")
    parser.add_argument("--no-clean", dest="clean", action="store_false", help="Keep existing sheets in exports folder")
    args = parser.parse_args()

    generate_sheets_for_folder(
        args.folder,
        output_dir=args.out,
        thumb_size=args.size,
        cols=args.cols,
        rows=args.rows,
        filter_date=args.date,
        start_time=args.start,
        end_time=args.end,
        sort_by=args.sort,
        outliers_only=args.outliers,
        clean=args.clean
    )

if __name__ == "__main__":
    main()
