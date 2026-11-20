#!/usr/bin/env python3
"""
scripts/inspect_folder.py — Project Pixels Forensic Folder Inspector
Inspects a target folder against the Project Pixels ±24h event window standards.
Detects QuickTime atom splits, (2) suffixes, and timeline gaps.

Usage:
    python scripts/inspect_folder.py "Personal/VVIET 2022 - 2025/Bannimandap 10  April 2025"
"""

import argparse
import glob
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
import pandas as pd

def find_project_root() -> str:
    curr = os.path.dirname(os.path.abspath(__file__))
    while curr and os.path.dirname(curr) != curr:
        if os.path.exists(os.path.join(curr, "engine")) and os.path.exists(os.path.join(curr, "reports")):
            return curr
        curr = os.path.dirname(curr)
    return r"c:\Users\Nachoo\Downloads\pixels"

PROJECT_ROOT = find_project_root()
ENGINE_DIR = os.path.join(PROJECT_ROOT, "engine")
REPORTS_DIR = os.path.join(PROJECT_ROOT, "reports")

sys.path.insert(0, ENGINE_DIR)
try:
    from anomaly_engine import extract_folder_window
except ImportError:
    extract_folder_window = None

def get_latest_scan_csv(reports_dir: str) -> str | None:
    patterns = [
        os.path.join(reports_dir, "scan full *.csv"),
        os.path.join(reports_dir, "scan_full_*.csv")
    ]
    files = []
    for p in patterns:
        files.extend(glob.glob(p))
    if not files:
        return None
    return max(files, key=os.path.getmtime)

def parse_exif_date(val):
    if not val or pd.isna(val) or str(val).strip() in ("", "None", "nan"):
        return None
    s = str(val).strip()
    for fmt in ("%Y:%m:%d %H:%M:%S%z", "%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y:%m:%d"):
        try:
            return datetime.strptime(s[:19], "%Y:%m:%d %H:%M:%S")
        except Exception:
            pass
    return None

def check_atom_split(file_path: str):
    """Checks low-level ExifTool timestamps with QuickTimeUTC=1 for atom splits."""
    cmd = [
        "exiftool",
        "-api", "QuickTimeUTC=1",
        "-s", "-G1", "-a",
        "-time:all",
        "-api", "LargeFileSupport=1",
        file_path
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        lines = res.stdout.strip().splitlines()
        tags = {}
        for line in lines:
            parts = line.split(":", 1)
            if len(parts) == 2:
                tag_name = parts[0].strip()
                tag_val = parts[1].strip()
                tags[tag_name] = tag_val
        return tags
    except Exception as e:
        return {"error": str(e)}

def inspect_single_folder(folder_rel_or_abs: str, library_root: str = r"D:\RClone - Active"):
    if os.path.isabs(folder_rel_or_abs):
        abs_folder = folder_rel_or_abs
        rel_folder = os.path.relpath(abs_folder, library_root).replace("\\", "/")
    else:
        rel_folder = folder_rel_or_abs.replace("\\", "/")
        abs_folder = os.path.join(library_root, folder_rel_or_abs.replace("/", "\\"))

    print(f"======================================================================")
    print(f"FORENSIC INSPECTION: {rel_folder}")
    print(f"Absolute Path:       {abs_folder}")
    print(f"======================================================================")

    if not os.path.exists(abs_folder):
        print(f"ERROR: Folder does not exist on disk: {abs_folder}")
        return

    # Check intended.json
    intended_file = os.path.join(ENGINE_DIR, "intended.json")
    if os.path.exists(intended_file):
        with open(intended_file, "r", encoding="utf-8") as f:
            intended = json.load(f).get("folders", {})
        rule = intended.get(rel_folder)
        if rule:
            print(f"[INTENT LAYER] Found codified rule: {json.dumps(rule, indent=2)}")

    # Extract folder window
    leaf_name = os.path.basename(abs_folder)
    if extract_folder_window:
        win = extract_folder_window(leaf_name)
    else:
        win = (None, None)

    if win[0] and win[1]:
        buffer_start = win[0] - timedelta(days=1)
        buffer_end = win[1] + timedelta(days=1)
        print(f"Stated Window:   {win[0].strftime('%Y-%m-%d')} to {win[1].strftime('%Y-%m-%d')}")
        print(f"Buffered Window: {buffer_start.strftime('%Y-%m-%d %H:%M')} to {buffer_end.strftime('%Y-%m-%d %H:%M')}")
    else:
        buffer_start, buffer_end = None, None
        print(f"Stated Window:   No date pattern matched in folder name '{leaf_name}'")

    # Load from latest scan CSV
    scan_csv = get_latest_scan_csv(REPORTS_DIR)
    if not scan_csv:
        print("WARNING: No scan CSV found in reports directory.")
        return

    print(f"Using Scan CSV:  {os.path.basename(scan_csv)}")
    df = pd.read_csv(scan_csv, low_memory=False)
    
    # Filter for folder
    folder_norm = rel_folder.lower()
    df["folder_norm"] = df["folder"].astype(str).str.replace("\\", "/").str.strip("/").str.lower()
    matches = df[df["folder_norm"] == folder_norm]

    if matches.empty:
        matches = df[df["folder"].astype(str).str.replace("\\", "/").str.lower().str.endswith(folder_norm)]

    total_files = len(matches)
    print(f"Total Files:     {total_files}")
    if total_files == 0:
        print("No files indexed for this folder in latest scan.")
        return

    in_window = []
    outliers = []
    duplicates_2 = []

    for _, row in matches.iterrows():
        fname = str(row.get("filename", ""))
        fpath = str(row.get("filepath", ""))
        dto = row.get("DateTimeOriginal")
        mcd = row.get("MediaCreateDate")
        cd = row.get("CreateDate")
        gps = row.get("GPSDateStamp")

        dt = parse_exif_date(dto) or parse_exif_date(mcd) or parse_exif_date(cd) or parse_exif_date(gps)
        
        # Check duplicate marker
        if " (2)." in fname or " (1)." in fname:
            duplicates_2.append(fname)

        if buffer_start and buffer_end and dt:
            if buffer_start <= dt <= buffer_end:
                in_window.append((fname, dt, fpath))
            else:
                outliers.append((fname, dt, fpath))
        else:
            in_window.append((fname, dt, fpath))

    print(f"\nIn-Window Files: {len(in_window)}")
    print(f"Outlier Files:   {len(outliers)}")
    if duplicates_2:
        print(f"Duplicate Suffix '(2)' files detected: {len(duplicates_2)}")
        for d in duplicates_2:
            print(f"  • {d}")

    if outliers:
        print(f"\n--- OUTLIER FILES FORENSIC BREAKDOWN ---")
        for fname, dt, fpath in outliers:
            print(f"\n[OUTLIER] {fname}")
            print(f"  Primary EXIF Date: {dt}")
            ext = os.path.splitext(fname)[1].lower()
            if ext in (".mov", ".mp4", ".3gp", ".m4v"):
                print(f"  Executing Low-Level QuickTime Atom Split Extraction...")
                tags = check_atom_split(fpath)
                for k, v in tags.items():
                    if any(t in k.lower() for t in ("create", "date", "modify")):
                        print(f"    {k:35}: {v}")

def main():
    parser = argparse.ArgumentParser(description="Project Pixels Forensic Folder Inspector")
    parser.add_argument("folder", nargs="?", help="Relative or absolute path of folder to inspect")
    args = parser.parse_args()

    if args.folder:
        inspect_single_folder(args.folder)
    else:
        parser.print_help()

if __name__ == "__main__":
    main()
