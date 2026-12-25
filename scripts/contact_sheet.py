#!/usr/bin/env python3
"""
scripts/contact_sheet.py — Unified Contact Sheet Generator for Project Pixels.
Supports folder mode (date/time/outlier filters), explicit --files mode, and --video-strips
(3-frame start/mid/end strips for .mp4/.mov).

Usage:
    python scripts/contact_sheet.py "Personal/VVIET 2022 - 2025/Gokulam 5 May 2025" --no-clean
    python scripts/contact_sheet.py --files "D:\\RClone - Active\\Personal\\Organize\\Hangouts\\a.mp4" --video-strips --output batch.jpg
"""

import argparse
import math
import os
import sys

from PIL import ImageDraw
import cv2

from pixels_common import EXPORTS_DIR, PROJECT_ROOT, get_latest_report, resolve_library_path

sys.path.insert(0, os.path.join(PROJECT_ROOT, "exify"))
try:
    from contact_sheet import MEDIA_EXTS, Image, clean_exports_folder, draw_text_on_image, get_thumbnail
except ImportError:
    print("ERROR: Could not import contact_sheet modules from exify.")
    sys.exit(1)


def load_date_map() -> dict:
    date_map = {}
    latest_scan = get_latest_report("scan full")
    if latest_scan:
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
    return date_map


def parse_ts(raw_ts: str) -> tuple[str, str]:
    if raw_ts and not raw_ts.startswith("0000") and not raw_ts.startswith("1970"):
        clean = raw_ts.strip().split("+")[0].split("Z")[0].strip()
        parts = clean.split(" ")
        if len(parts) == 2:
            d_part = parts[0].replace(":", "-")
            t_part = parts[1]
            return f"{d_part} {t_part}", f"{d_part} {t_part[:5]}"
        return clean, clean
    return "", "NO DATE"


def generate_video_strips(file_paths: list[str], out_path: str, thumb_w: int = 320, thumb_h: int = 420):
    cols, pad, header_h = 3, 12, 36
    rows = len(file_paths)
    canvas = Image.new("RGB", (cols * (thumb_w + pad) + pad, rows * (thumb_h + header_h + pad) + pad), (20, 20, 24))
    draw = ImageDraw.Draw(canvas)

    for r, path in enumerate(file_paths):
        cap = cv2.VideoCapture(path)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        dur = total / fps
        y0 = pad + r * (thumb_h + header_h + pad)
        draw.text((pad, y0 + 8), f"{os.path.basename(path)}  ({dur:.2f}s, {total} frames)", fill=(230, 230, 240))
        for c, idx in enumerate([0, max(0, total // 2), max(0, total - 2)]):
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, frame = cap.read()
            x0 = pad + c * (thumb_w + pad)
            img_y = y0 + header_h
            if ok and frame is not None:
                im = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                im.thumbnail((thumb_w, thumb_h))
                bg = Image.new("RGB", (thumb_w, thumb_h), (10, 10, 12))
                bg.paste(im, ((thumb_w - im.width) // 2, (thumb_h - im.height) // 2))
                canvas.paste(bg, (x0, img_y))
            else:
                draw.rectangle([x0, img_y, x0 + thumb_w, img_y + thumb_h], outline=(180, 60, 60))
        cap.release()

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    canvas.save(out_path, quality=90)
    print(f"Generated video strip sheet: {out_path}")
    return [out_path]


def generate_sheets(
    folder_path: str | None = None,
    explicit_files: list[str] | None = None,
    output_dir: str = EXPORTS_DIR,
    output_name: str | None = None,
    thumb_size: int = 250,
    cols: int = 6,
    rows: int = 6,
    filter_date: str | None = None,
    start_time: str | None = None,
    end_time: str | None = None,
    sort_by: str = "datetime",
    outliers_only: bool = False,
    video_strips: bool = False,
    clean: bool = False,
):
    os.makedirs(output_dir, exist_ok=True)
    if clean:
        clean_exports_folder(output_dir)

    if explicit_files:
        resolved = [resolve_library_path(p) for p in explicit_files]
        if video_strips:
            out_path = os.path.join(output_dir, output_name or "Video_Strips.jpg")
            return generate_video_strips(resolved, out_path)
        label_title = output_name or "Selected_Files"
        candidates = [(p, os.path.basename(p)) for p in resolved if os.path.isfile(p)]
    else:
        if not folder_path:
            print("ERROR: Provide a folder path or --files.")
            return []
        abs_folder = resolve_library_path(folder_path)
        if not os.path.exists(abs_folder):
            print(f"ERROR: Directory does not exist: {abs_folder}")
            return []
        label_title = os.path.basename(abs_folder.rstrip("/\\"))
        candidates = [
            (e.path, e.name)
            for e in os.scandir(abs_folder)
            if e.is_file() and os.path.splitext(e.name)[1].lower() in MEDIA_EXTS
        ]
        if video_strips:
            vids = [p for p, _ in candidates if os.path.splitext(p)[1].lower() in (".mp4", ".mov", ".m4v", ".3gp")]
            out_path = os.path.join(output_dir, output_name or f"{label_title.replace(' ', '_')}_VideoStrips.jpg")
            return generate_video_strips(vids, out_path)

    date_map = load_date_map()
    files_info = []
    for path, name in candidates:
        raw_ts = date_map.get(os.path.normpath(path).lower(), "")
        iso_ts, display_ts = parse_ts(raw_ts)
        files_info.append({"path": path, "name": name, "raw_ts": raw_ts, "iso_ts": iso_ts, "display_ts": display_ts})

    if not files_info:
        print("No matching media files found.")
        return []

    filter_label_parts = []
    if filter_date:
        nf = filter_date.replace(":", "-").strip()
        files_info = [f for f in files_info if f["iso_ts"].startswith(nf)]
        filter_label_parts.append(f"date_{nf}")
    if start_time:
        ns = start_time.replace(":", "-").strip()
        files_info = [f for f in files_info if f["iso_ts"] and f["iso_ts"] >= ns]
        filter_label_parts.append(f"from_{ns.replace(' ', '_').replace(':', '-')}")
    if end_time:
        ne = end_time.replace(":", "-").strip()
        files_info = [f for f in files_info if f["iso_ts"] and f["iso_ts"] <= ne]
        filter_label_parts.append(f"to_{ne.replace(' ', '_').replace(':', '-')}")

    if outliers_only and folder_path:
        sys.path.insert(0, os.path.join(PROJECT_ROOT, "engine"))
        try:
            import pandas as pd
            from anomaly_engine import extract_folder_window
            start_w, end_w = extract_folder_window(label_title)
            if start_w and end_w:
                files_info = [
                    f for f in files_info
                    if not f["iso_ts"] or pd.to_datetime(f["iso_ts"]) < start_w or pd.to_datetime(f["iso_ts"]) > end_w
                ]
                filter_label_parts.append("outliers")
        except Exception as e:
            print(f"Warning: Outlier filter failed: {e}")

    if not files_info:
        print("No files match the specified criteria.")
        return []

    if sort_by == "datetime":
        files_info.sort(key=lambda x: (0 if x["iso_ts"] else 1, x["iso_ts"], x["name"]))
    else:
        files_info.sort(key=lambda x: x["name"])

    max_per_sheet = cols * rows
    num_sheets = math.ceil(len(files_info) / max_per_sheet)
    padding = 10
    created = []
    sanitized = "".join(ch if ch.isalnum() or ch in (" ", "_", "-") else "_" for ch in label_title).replace(" ", "_")
    tag_str = "_" + "_".join(filter_label_parts) if filter_label_parts else ""

    for sheet_idx in range(num_sheets):
        batch = files_info[sheet_idx * max_per_sheet : (sheet_idx + 1) * max_per_sheet]
        ac = min(cols, len(batch))
        ar = math.ceil(len(batch) / cols)
        sheet_img = Image.new("RGB", (ac * thumb_size + (ac + 1) * padding, ar * thumb_size + (ar + 1) * padding), (30, 30, 30))
        for idx, f in enumerate(batch):
            c, r = idx % cols, idx // cols
            t = get_thumbnail(f["path"], size=(thumb_size, thumb_size))
            if t:
                t = draw_text_on_image(t, f["name"], f.get("display_ts", ""))
                sheet_img.paste(t, (padding + c * (thumb_size + padding), padding + r * (thumb_size + padding)))
        out_fn = output_name if (output_name and num_sheets == 1) else f"{sanitized}{tag_str}_{sheet_idx + 1}.jpg"
        out_path = os.path.join(output_dir, out_fn)
        sheet_img.save(out_path, quality=85)
        print(f"Generated sheet {sheet_idx + 1}/{num_sheets}: {out_path}")
        created.append(out_path)
    return created


def main():
    p = argparse.ArgumentParser(description="Project Pixels Unified Contact Sheet Generator")
    p.add_argument("folder", nargs="?", help="Relative or absolute folder path")
    p.add_argument("--files", nargs="+", help="Explicit list of file paths")
    p.add_argument("--out", default=EXPORTS_DIR, help="Output directory")
    p.add_argument("--output", help="Custom output filename (for single-sheet output)")
    p.add_argument("--date", help="Filter to date YYYY-MM-DD")
    p.add_argument("--start", help="Filter start timestamp")
    p.add_argument("--end", help="Filter end timestamp")
    p.add_argument("--sort", choices=["datetime", "name"], default="datetime")
    p.add_argument("--outliers", action="store_true", help="Only files outside folder window")
    p.add_argument("--video-strips", action="store_true", help="3-frame start/mid/end strips for videos")
    p.add_argument("--cols", type=int, default=6)
    p.add_argument("--rows", type=int, default=6)
    p.add_argument("--size", type=int, default=250)
    p.add_argument("--clean", action="store_true", default=False, help="Clean exports folder before generating")
    args = p.parse_args()

    generate_sheets(
        folder_path=args.folder,
        explicit_files=args.files,
        output_dir=args.out,
        output_name=args.output,
        thumb_size=args.size,
        cols=args.cols,
        rows=args.rows,
        filter_date=args.date,
        start_time=args.start,
        end_time=args.end,
        sort_by=args.sort,
        outliers_only=args.outliers,
        video_strips=args.video_strips,
        clean=args.clean,
    )


if __name__ == "__main__":
    main()
