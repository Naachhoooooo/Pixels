#!/usr/bin/env python3
"""
scripts/cluster_report.py — Read-only Date Cluster & Album Matcher for Staging Folders.
Groups files in Personal\\Organize (or any staging folder) by YYYY-MM-DD and checks
reports/folders index *.json for matching existing event folders (date ± 1 day).

Usage:
    python scripts/cluster_report.py
    python scripts/cluster_report.py "Personal/Organize/Hangouts" --min-files 5 --limit 25
"""

import argparse
import json
import os
import subprocess
from collections import defaultdict
from datetime import datetime, timedelta

from pixels_common import get_latest_report, is_excluded_path, resolve_library_path


def load_album_dates() -> dict[str, list[str]]:
    idx_path = get_latest_report("folders index", ext=".json")
    by_date: dict[str, list[str]] = defaultdict(list)
    if not idx_path:
        return by_date
    with open(idx_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    folders = data.get("folders", data) if isinstance(data, dict) else data
    items = folders.items() if isinstance(folders, dict) else [(x.get("folder", ""), x) for x in folders]
    for path, meta in items:
        start = (meta or {}).get("start") if isinstance(meta, dict) else None
        if start and len(str(start)) >= 10:
            by_date[str(start)[:10]].append(path.replace("D:\\RClone - Active\\", ""))
    return by_date


def main():
    ap = argparse.ArgumentParser(description="Read-only date cluster report for staging folders.")
    ap.add_argument("folder", nargs="?", default=r"Personal\Organize", help="Staging folder to cluster")
    ap.add_argument("--min-files", type=int, default=3, help="Minimum files per date cluster")
    ap.add_argument("--limit", type=int, default=30, help="Max clusters to display")
    args = ap.parse_args()

    target = resolve_library_path(args.folder)
    if is_excluded_path(target):
        print(f"SKIPPED: {target} is in engine/exclude_folders.json")
        return

    res = subprocess.run(
        ["exiftool", "-r", "-api", "QuickTimeUTC=1", "-json", "-FileName", "-Directory", "-DateTimeOriginal", "-CreateDate", "-MediaCreateDate", target],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    rows = json.loads(res.stdout) if res.stdout.strip() else []
    clusters: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        dt = str(r.get("DateTimeOriginal") or r.get("CreateDate") or r.get("MediaCreateDate") or "")
        if len(dt) >= 10 and not dt.startswith(("0000", "1904", "1970")):
            clusters[dt[:10].replace(":", "-")].append(r)
        else:
            clusters["NO_DATE"].append(r)

    album_dates = load_album_dates()
    ranked = sorted(
        [(d, items) for d, items in clusters.items() if len(items) >= args.min_files],
        key=lambda x: (-len(x[1]), x[0]),
    )

    print(f"Target   : {target} ({len(rows)} files)")
    print(f"Clusters : {len(ranked)} with >= {args.min_files} files\n")

    for d, items in ranked[: args.limit]:
        matches = []
        if d != "NO_DATE":
            dt_obj = datetime.strptime(d, "%Y-%m-%d")
            for delta in (-1, 0, 1):
                matches.extend(album_dates.get((dt_obj + timedelta(days=delta)).strftime("%Y-%m-%d"), []))
        match_str = f" -> Existing: {', '.join(matches[:3])}" if matches else ""
        print(f"  {d:10} | {len(items):4d} files{match_str}")


if __name__ == "__main__":
    main()
