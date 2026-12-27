#!/usr/bin/env python3
"""
scripts/inspect_folder.py — Project Pixels Forensic Folder Inspector.
Inspects a target folder against ±24h event windows, checks intended.json,
exclude_folders.json, QuickTime atom splits, and duplicate suffixes.

Usage:
    python scripts/inspect_folder.py "Personal/VVIET 2022 - 2025/Gokulam 5 May 2025"
"""

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
import pandas as pd

from pixels_common import ENGINE_DIR, LIBRARY_ROOT, get_latest_report, is_excluded_path, resolve_library_path

sys.path.insert(0, ENGINE_DIR)
try:
    from anomaly_engine import extract_folder_window
except ImportError:
    extract_folder_window = None


def parse_exif_date(val):
    if not val or pd.isna(val) or str(val).strip() in ("", "None", "nan"):
        return None
    s = str(val).strip()
    try:
        return datetime.strptime(s[:19], "%Y:%m:%d %H:%M:%S")
    except Exception:
        return None


def check_atom_split(file_path: str) -> dict:
    cmd = ["exiftool", "-api", "QuickTimeUTC=1", "-s", "-G1", "-a", "-time:all", "-api", "LargeFileSupport=1", file_path]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        tags = {}
        for line in res.stdout.strip().splitlines():
            parts = line.split(":", 1)
            if len(parts) == 2:
                tags[parts[0].strip()] = parts[1].strip()
        return tags
    except Exception as e:
        return {"error": str(e)}


def inspect_single_folder(folder_rel_or_abs: str):
    abs_folder = resolve_library_path(folder_rel_or_abs)
    rel_folder = os.path.relpath(abs_folder, LIBRARY_ROOT).replace("\\", "/")

    print("=" * 70)
    print(f"FORENSIC INSPECTION: {rel_folder}")
    print(f"Absolute Path:       {abs_folder}")
    print("=" * 70)

    if is_excluded_path(abs_folder):
        print("[EXCLUDED] This folder is listed in engine/exclude_folders.json (leave unbothered).")

    if not os.path.exists(abs_folder):
        print(f"ERROR: Folder does not exist on disk: {abs_folder}")
        return

    intended_file = os.path.join(ENGINE_DIR, "data", "intended.json")
    if os.path.exists(intended_file):
        with open(intended_file, "r", encoding="utf-8") as f:
            rule = json.load(f).get("folders", {}).get(rel_folder)
        if rule:
            print(f"[INTENT LAYER] Found codified rule: {json.dumps(rule, indent=2)}")

    leaf_name = os.path.basename(abs_folder)
    win = extract_folder_window(leaf_name) if extract_folder_window else (None, None)
    if win[0] and win[1]:
        buffer_start, buffer_end = win[0] - timedelta(days=1), win[1] + timedelta(days=1)
        print(f"Stated Window:   {win[0].strftime('%Y-%m-%d')} to {win[1].strftime('%Y-%m-%d')}")
        print(f"Buffered Window: {buffer_start.strftime('%Y-%m-%d %H:%M')} to {buffer_end.strftime('%Y-%m-%d %H:%M')}")
    else:
        buffer_start, buffer_end = None, None
        print(f"Stated Window:   No date pattern matched in folder name '{leaf_name}'")

    scan_csv = get_latest_report("scan full")
    if not scan_csv:
        print("WARNING: No scan full CSV found in reports/.")
        return

    print(f"Using Scan CSV:  {os.path.basename(scan_csv)}")
    df = pd.read_csv(scan_csv, low_memory=False)
    folder_norm = rel_folder.lower()
    df["folder_norm"] = df["folder"].astype(str).str.replace("\\", "/").str.strip("/").str.lower()
    matches = df[df["folder_norm"] == folder_norm]
    if matches.empty:
        matches = df[df["folder"].astype(str).str.replace("\\", "/").str.lower().str.endswith(folder_norm)]

    print(f"Total Files:     {len(matches)}")
    if matches.empty:
        return

    in_window, outliers, duplicates_2 = [], [], []
    for _, row in matches.iterrows():
        fname, fpath = str(row.get("filename", "")), str(row.get("filepath", ""))
        dt = (
            parse_exif_date(row.get("DateTimeOriginal"))
            or parse_exif_date(row.get("MediaCreateDate"))
            or parse_exif_date(row.get("CreateDate"))
            or parse_exif_date(row.get("GPSDateStamp"))
        )
        if " (2)." in fname or " (1)." in fname:
            duplicates_2.append(fname)
        if buffer_start and buffer_end and dt:
            (in_window if buffer_start <= dt <= buffer_end else outliers).append((fname, dt, fpath))
        else:
            in_window.append((fname, dt, fpath))

    print(f"\nIn-Window Files: {len(in_window)}")
    print(f"Outlier Files:   {len(outliers)}")
    if duplicates_2:
        print(f"Duplicate Suffix '(1)/(2)' files: {len(duplicates_2)}")
        for d in duplicates_2:
            print(f"  - {d}")

    if outliers:
        print("\n--- OUTLIER FILES FORENSIC BREAKDOWN ---")
        for fname, dt, fpath in outliers:
            print(f"\n[OUTLIER] {fname} (Primary EXIF: {dt})")
            if os.path.splitext(fname)[1].lower() in (".mov", ".mp4", ".3gp", ".m4v"):
                for k, v in check_atom_split(fpath).items():
                    if any(t in k.lower() for t in ("create", "date", "modify")):
                        print(f"  {k:35}: {v}")


def main():
    p = argparse.ArgumentParser(description="Project Pixels Forensic Folder Inspector")
    p.add_argument("folder", nargs="?", help="Relative or absolute path of folder to inspect")
    args = p.parse_args()
    if args.folder:
        inspect_single_folder(args.folder)
    else:
        p.print_help()


if __name__ == "__main__":
    main()
