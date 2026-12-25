#!/usr/bin/env python3
"""
scripts/nodate_campaign.py — 5-Level 100% EXIF Date Coverage Analyzer for Project Pixels.
Reads the latest `scan no date *.csv`, respects `engine/exclude_folders.json` (counting excluded
folders only in telemetry), and classifies Personal/Family targets into Levels 1-5.

Usage:
    python scripts/nodate_campaign.py
    python scripts/nodate_campaign.py --scope Personal --level 1 --limit 30
"""

import argparse
import csv
import os
import re
from collections import Counter, defaultdict

from pixels_common import get_latest_report, is_excluded_path, load_exclude_folders

RX_FILENAME_DATE = re.compile(
    r"^(IMG|VID|PXL|Screenshot|Screen.?Recording|PHOTO|VIDEO|FB_IMG|recorded)[_-]?(\d{8}|\d{4}-\d{2}-\d{2}|\d{13})",
    re.I,
)
RX_SNAP_UUID = re.compile(r"^\d{4}-\d{2}-\d{2}_[0-9a-f-]+-main\.", re.I)
RX_DATED_FOLDER = re.compile(r"\b(19|20)\d{2}\b|\b(Jan|Feb|Mar|Apr|May|June?|July?|Aug|Sept?|Oct|Nov|Dec)\b", re.I)
VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".3gp"}


def classify_level(row: dict, excludes: list) -> str:
    fp = row["filepath"]
    fn = row["filename"]
    folder = row["folder"]
    ext = row["extension"].lower()

    if is_excluded_path(fp, excludes):
        return "Excluded (Telemetry Only)"
    if RX_FILENAME_DATE.match(fn):
        return "Level 1: Filename Date Extractable"
    if ext in VIDEO_EXTS or RX_SNAP_UUID.match(fn) or fn.lower().startswith("snapchat-"):
        return "Level 3: QuickTime MP4/MOV or Social Export"
    if RX_DATED_FOLDER.search(os.path.basename(folder)):
        return "Level 2: Inside Dated Event Folder (Neighbor Interpolation)"
    return "Level 4: Ambiguous / Visual Clue Needed"


def main():
    ap = argparse.ArgumentParser(description="Analyze no_date files by 5-Level EXIF coverage roadmap.")
    ap.add_argument("--scope", choices=["All", "Personal", "Family"], default="All", help="Filter active scope")
    ap.add_argument("--level", type=int, choices=[1, 2, 3, 4], help="Print sample files for a specific level")
    ap.add_argument("--limit", type=int, default=20, help="Max sample rows to print")
    args = ap.parse_args()

    csv_path = get_latest_report("scan no date")
    if not csv_path:
        print("ERROR: No 'scan no date *.csv' found in reports/.")
        return

    excludes = load_exclude_folders()
    counts = Counter()
    by_folder = defaultdict(Counter)
    samples = defaultdict(list)
    total = 0

    with open(csv_path, newline="", encoding="utf-8", errors="replace") as f:
        for row in csv.DictReader(f):
            fp = row["filepath"]
            if args.scope != "All":
                marker = f"\\{args.scope}\\"
                if marker.lower() not in fp.lower():
                    continue
            total += 1
            lvl = classify_level(row, excludes)
            counts[lvl] += 1
            rel_folder = row["folder"].replace("D:\\RClone - Active\\", "")
            top = "\\".join(rel_folder.split("\\")[:2])
            by_folder[lvl][top] += 1
            if len(samples[lvl]) < args.limit:
                samples[lvl].append(fp)

    print(f"Latest scan no date CSV : {csv_path}")
    print(f"Scope                   : {args.scope} ({total} files)\n")
    for lvl in sorted(counts):
        print(f"  {counts[lvl]:5d} | {lvl}")
        for top, c in by_folder[lvl].most_common(5):
            print(f"          - {top}: {c}")

    if args.level:
        prefix = f"Level {args.level}:"
        for lvl, paths in samples.items():
            if lvl.startswith(prefix):
                print(f"\n=== Sample {lvl} (up to {args.limit}) ===")
                for p in paths:
                    print(" ", p)


if __name__ == "__main__":
    main()
