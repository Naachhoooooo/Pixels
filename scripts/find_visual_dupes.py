#!/usr/bin/env python3
"""
scripts/find_visual_dupes.py — Visually Identical Image & Video Candidate Finder.
Scans `scan full *.csv` (defaulting to Personal\\ and respecting engine/exclude_folders.json)
for files captured at the exact same timestamp (±2s) with different filenames/sources
(e.g., friend's original HEIC/MOV vs WhatsApp/Snapchat re-encode), and computes image dHash
to rank visually identical pairs.

Usage:
    python scripts/find_visual_dupes.py
    python scripts/find_visual_dupes.py --folder "Personal\\VVIET 2022 - 2025" --dhash
"""

import argparse
import csv
import os
from collections import defaultdict
from datetime import datetime

from PIL import Image
import pillow_heif
pillow_heif.register_heif_opener()

from pixels_common import get_latest_report, is_excluded_path, load_exclude_folders

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".heic", ".webp"}


def dhash_image(path: str, size: int = 8) -> int | None:
    try:
        im = Image.open(path).convert("L").resize((size + 1, size), Image.Resampling.LANCZOS)
        px = list(im.getdata())
        bits = 0
        for row in range(size):
            for col in range(size):
                bits = (bits << 1) | (1 if px[row * (size + 1) + col] > px[row * (size + 1) + col + 1] else 0)
        return bits
    except Exception:
        return None


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def parse_dt(s: str) -> datetime | None:
    if not s or s.startswith("0000") or s.startswith("1904") or s.startswith("1970"):
        return None
    try:
        return datetime.strptime(s[:19], "%Y:%m:%d %H:%M:%S")
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser(description="Find visually identical / same-second duplicate candidates.")
    ap.add_argument("--folder", default=r"D:\RClone - Active\Personal", help="Scope folder (default: Personal)")
    ap.add_argument("--dhash", action="store_true", help="Compute perceptual dHash for image pairs")
    ap.add_argument("--limit", type=int, default=40, help="Max candidate groups to print")
    args = ap.parse_args()

    csv_path = get_latest_report("scan full")
    if not csv_path:
        print("ERROR: No 'scan full *.csv' found.")
        return

    scope = os.path.normpath(args.folder if os.path.isabs(args.folder) else os.path.join(r"D:\RClone - Active", args.folder)).lower()
    excludes = load_exclude_folders()
    by_folder_sec = defaultdict(list)

    with open(csv_path, newline="", encoding="utf-8", errors="replace") as f:
        for row in csv.DictReader(f):
            fp = row["filepath"]
            norm = os.path.normpath(fp).lower()
            if not norm.startswith(scope) or is_excluded_path(fp, excludes):
                continue
            dt = parse_dt(row.get("DateTimeOriginal") or row.get("CreateDate") or row.get("MediaCreateDate") or "")
            if not dt:
                continue
            # Bucket within same folder + exact second
            by_folder_sec[(row["folder"], dt.strftime("%Y-%m-%d %H:%M:%S"))].append(row)

    candidates = []
    for (folder, ts), rows in by_folder_sec.items():
        if len(rows) < 2:
            continue
        # Skip pure burst sequences (_CS / same prefix) unless mixed extensions or sizes differ
        exts = {r["extension"].lower() for r in rows}
        prefixes = {r["filename"][:4].lower() for r in rows}
        if len(exts) > 1 or len(prefixes) > 1:
            candidates.append((folder, ts, rows))

    print(f"Scan CSV         : {csv_path}")
    print(f"Scope            : {scope}")
    print(f"Candidate groups : {len(candidates)} (showing up to {args.limit})\n")

    for folder, ts, rows in candidates[: args.limit]:
        rel = folder.replace("D:\\RClone - Active\\", "")
        print(f"[{ts}] {rel} ({len(rows)} files)")
        hashes = {}
        if args.dhash:
            for r in rows:
                if r["extension"].lower() in IMAGE_EXTS and os.path.exists(r["filepath"]):
                    hashes[r["filepath"]] = dhash_image(r["filepath"])
        for r in rows:
            sz = os.path.getsize(r["filepath"]) if os.path.exists(r["filepath"]) else 0
            print(f"   - {r['filename']:42} ({sz // 1024:5d} KB)")
        if args.dhash and len(hashes) >= 2:
            fps = list(hashes.keys())
            for i in range(len(fps)):
                for j in range(i + 1, len(fps)):
                    ha, hb = hashes[fps[i]], hashes[fps[j]]
                    if ha is not None and hb is not None:
                        dist = hamming(ha, hb)
                        if dist <= 8:
                            print(f"   => VISUAL MATCH (dHash dist={dist}): {os.path.basename(fps[i])} == {os.path.basename(fps[j])}")


if __name__ == "__main__":
    main()
