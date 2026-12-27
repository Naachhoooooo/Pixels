#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
╔══════════════════════════════════════════════════════════════════╗
║   PROJECT PIXELS: FOLDER INDEXER & TREE GENERATOR                ║
║                                                                  ║
║   Compiles high-speed folder catalog (folders_index.json)        ║
║   and hierarchical visual trees (folders_tree.txt & .json)       ║
║   from the newest scan CSV for instant O(1) and fuzzy lookups.   ║
╚══════════════════════════════════════════════════════════════════╝
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from collections import defaultdict
import pandas as pd
from dateutil import parser as dparser
from rich.console import Console

console = Console()

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass

DATE_COLUMNS = ["DateTimeOriginal", "CreateDate", "MediaCreateDate", "GPSDateStamp"]


def extract_folder_window(folder_leaf: str) -> tuple[str | None, str | None, bool]:
    """Extract chronological start and end dates from a folder name string.
    Returns (start_str, end_str, inferred_from_name).
    """
    folder_leaf = str(folder_leaf)
    if re.search(r"(?i)data|upload|backup|takeout|export|dump", folder_leaf):
        return None, None, False

    # 1. Multi-year range: "2020 - 2022", "2025 - 2026"
    m_year_range = re.search(r"\b(20\d{2})\s*-\s*(20\d{2})\b", folder_leaf)
    if m_year_range:
        y1, y2 = int(m_year_range.group(1)), int(m_year_range.group(2))
        return f"{y1}-01-01", f"{y2}-12-31", True

    # 2. Multi-day range with one month/year: "9 - 10 Oct 2024", "4 5 6 July 2024", "1 - 2 Feb 2026"
    m_days_range = re.search(
        r"\b(\d{1,2})(?:\s*[,-]\s*|\s+(?:\d{1,2}\s+)*)(\d{1,2})\s+([A-Za-z]{3,9})\s+(20\d{2}|\d{2})\b",
        folder_leaf
    )
    if m_days_range:
        d_start, d_end, month, year = m_days_range.groups()
        if len(year) == 2:
            year = "20" + year
        try:
            start_date = dparser.parse(f"{d_start} {month} {year}", fuzzy=False)
            end_date = dparser.parse(f"{d_end} {month} {year}", fuzzy=False)
            return start_date.strftime("%Y-%m-%d"), end_date.strftime("%Y-%m-%d"), True
        except (ValueError, OverflowError):
            pass

    # 3. Standard single date with month name: "29 March 2021", "8 Sept 22"
    m_date = re.search(r"\b(\d{1,2})\s+([A-Za-z]{3,9})\s+(20\d{2}|\d{2})\b", folder_leaf)
    if m_date:
        d, m, y = m_date.groups()
        if len(y) == 2:
            y = "20" + y
        try:
            date_obj = dparser.parse(f"{d} {m} {y}", fuzzy=False)
            return date_obj.strftime("%Y-%m-%d"), date_obj.strftime("%Y-%m-%d"), True
        except (ValueError, OverflowError):
            pass

    # 4a. ISO numerical dates: "2024-05-18", "2024.05.18", "2024/05/18"
    m_iso_date = re.search(r"\b((?:19|20)\d{2})[\./-](\d{1,2})[\./-](\d{1,2})\b", folder_leaf)
    if m_iso_date:
        y, m, d = m_iso_date.groups()
        try:
            date_obj = datetime(int(y), int(m), int(d))
            return date_obj.strftime("%Y-%m-%d"), date_obj.strftime("%Y-%m-%d"), True
        except ValueError:
            pass

    # 4b. Standard numerical dates: "12.04.2026", "18-05-2024"
    m_num_date = re.search(r"\b(\d{1,2})[\./-](\d{1,2})[\./-](\d{2,4})\b", folder_leaf)
    if m_num_date:
        try:
            date_obj = dparser.parse(m_num_date.group(0), dayfirst=True, fuzzy=False)
            return date_obj.strftime("%Y-%m-%d"), date_obj.strftime("%Y-%m-%d"), True
        except (ValueError, OverflowError):
            pass

    # 5. Single year: "2023", "2025"
    m_year = re.search(r"\b(201\d|202\d)\b", folder_leaf)
    if m_year:
        y = int(m_year.group(1))
        return f"{y}-01-01", f"{y}-12-31", True

    return None, None, False


def _parse_exif_dates(series: pd.Series) -> pd.Series:
    """Parse EXIF/QuickTime timestamps preserving timezone offsets and filtering <1980 sentinels."""
    s = (
        series.astype(str)
        .str.strip()
        .str.replace(r"^(\d{4}):(\d{2}):(\d{2})", r"\1-\2-\3", regex=True)
    )
    parsed = pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns]")
    non_empty = s.str.len() >= 8
    if not non_empty.any():
        return parsed

    local_tz = datetime.now().astimezone().tzinfo
    tz_mask = non_empty & s.str.contains(r"(?:Z|[+-]\d{2}:?\d{2})$", regex=True, na=False)
    naive_mask = non_empty & ~tz_mask

    if naive_mask.any():
        parsed.loc[naive_mask] = pd.to_datetime(s[naive_mask], format="mixed", errors="coerce")
    if tz_mask.any():
        tz_dt = pd.to_datetime(s[tz_mask], format="mixed", utc=True, errors="coerce")
        valid_tz = tz_dt.notna()
        if valid_tz.any():
            parsed.loc[tz_dt[valid_tz].index] = tz_dt[valid_tz].dt.tz_convert(local_tz).dt.tz_localize(None)

    valid_year = (parsed.dt.year >= 1980) & (parsed.dt.year <= 2100)
    return parsed.where(valid_year, pd.NaT)


def _matches_folder_rule(folder_path: str, rule_path: str) -> bool:
    """Match a folder path against an intended.json rule path on segment boundaries."""
    norm_f = str(folder_path).replace("\\", "/").strip("/").lower()
    norm_r = str(rule_path).replace("\\", "/").strip("/").lower()
    return bool(norm_r) and (norm_f == norm_r or norm_f.endswith("/" + norm_r))


def locate_latest_scan_file(reports_dir: Path) -> Path:
    """Find newest Scan Report - Full Library.csv (or legacy scan full CSV) in reports_dir."""
    exact_candidates = [p for name in ("Scan Report - Full Library.csv", "Scan - Full.csv", "scan full.csv") if (p := reports_dir / name).is_file()]
    candidates = exact_candidates + list(reports_dir.glob("scan full *.csv")) + list(reports_dir.glob("scan_full_*.csv"))
    if not candidates:
        raise FileNotFoundError(f"No scan full CSV found in {reports_dir}")
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0]


def build_folder_index_and_tree(scan_file: Path, output_dir: Path, root_path: str = r"D:\RClone - Active", timestamp: str | None = None):
    t0 = time.time()
    suffix = f" {timestamp}" if timestamp else ""

    # Read needed columns with optimized types
    usecols = ["filepath", "folder", "category", "status", "DateTimeOriginal", "MediaCreateDate", "CreateDate", "GPSDateStamp", "GPSPosition"]
    df = pd.read_csv(scan_file, usecols=lambda c: c in usecols, dtype=str).fillna("")

    # Resolve effective EXIF timestamp
    dt_series = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns]")
    for col in ["DateTimeOriginal", "CreateDate", "MediaCreateDate", "GPSDateStamp"]:
        if col in df.columns:
            parsed = _parse_exif_dates(df[col])
            mask = dt_series.isna() & parsed.notna()
            dt_series[mask] = parsed[mask]
    df["dt"] = dt_series

    # Identify GPS presence
    df["has_gps"] = df["GPSPosition"].astype(str).str.strip().str.len() > 3

    norm_root = root_path.replace("/", "\\").rstrip("\\")

    intended_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "intended.json")
    intended_rules = {}
    if os.path.exists(intended_file):
        try:
            with open(intended_file, "r", encoding="utf-8") as f:
                intended_rules = json.load(f).get("folders", {})
        except Exception:
            pass

    # Pre-parse folder windows
    unique_folders = df["folder"].unique()
    folders_data: dict[str, dict[str, Any]] = {}

    for folder_str in unique_folders:
        fpath = str(folder_str).strip()
        if not fpath:
            continue

        leaf = os.path.basename(fpath.rstrip("\\/"))
        parent = os.path.dirname(fpath.rstrip("\\/"))

        # Depth relative to root
        rel = fpath[len(norm_root):].lstrip("\\/") if fpath.lower().startswith(norm_root.lower()) else fpath
        depth = len([p for p in rel.split("\\") if p])

        w_start, w_end, inferred = extract_folder_window(leaf)

        for rule_path, rule in intended_rules.items():
            if _matches_folder_rule(fpath, rule_path):
                r_type = rule.get("type")
                if rule.get("start") and rule.get("end"):
                    w_start = str(rule["start"])[:10]
                    w_end = str(rule["end"])[:10]
                    inferred = True
                elif r_type in ("overnight_event", "multi_day_trip", "multi_day_event", "single_event", "extended_event") and rule.get("extend_to"):
                    ext_date = str(rule["extend_to"])[:10]
                    w_end = max(w_end, ext_date) if w_end else ext_date
                    inferred = True
                break

        f_df = df[df["folder"] == fpath]
        total_items = len(f_df)
        has_dates = f_df["dt"].dropna()
        earliest_exif = has_dates.min().strftime("%Y-%m-%d %H:%M:%S") if not has_dates.empty else None
        latest_exif = has_dates.max().strftime("%Y-%m-%d %H:%M:%S") if not has_dates.empty else None

        cats = f_df["category"].value_counts()
        no_date_cnt = int((f_df["status"] == "no_date").sum())
        has_gps_cnt = int(f_df["has_gps"].sum())

        folders_data[fpath] = {
            "leaf_name": leaf,
            "parent_path": parent,
            "depth": depth,
            "event_window": {
                "start": w_start,
                "end": w_end,
                "inferred_from_name": inferred
            },
            "actual_exif_span": {
                "earliest": earliest_exif,
                "latest": latest_exif
            },
            "counts": {
                "total": total_items,
                "images": int(cats.get("image", 0)),
                "videos": int(cats.get("video", 0)),
                "audio": int(cats.get("audio", 0)),
                "documents": int(cats.get("document", 0)),
                "other": int(cats.get("other", 0)),
                "no_date": no_date_cnt,
                "has_gps": has_gps_cnt
            }
        }

    # Ensure all intermediate ancestor directories up to norm_root exist in folders_data
    folders_by_lower: dict[str, str] = {k.rstrip("\\/").lower(): k for k in folders_data}
    norm_root_lower = norm_root.lower()
    for fpath in list(folders_data.keys()):
        curr = fpath
        while curr and curr.lower().startswith(norm_root_lower + "\\") and curr.lower() != norm_root_lower:
            p_dir = os.path.dirname(curr.rstrip("\\/"))
            p_dir_lower = p_dir.rstrip("\\/").lower()
            if p_dir and p_dir_lower != curr.lower():
                if p_dir_lower not in folders_by_lower and p_dir_lower != norm_root_lower:
                    p_leaf = os.path.basename(p_dir.rstrip("\\/"))
                    p_parent = os.path.dirname(p_dir.rstrip("\\/"))
                    p_rel = p_dir[len(norm_root):].lstrip("\\/")
                    p_depth = len([x for x in p_rel.split("\\") if x])
                    folders_data[p_dir] = {
                        "leaf_name": p_leaf,
                        "parent_path": p_parent,
                        "depth": p_depth,
                        "event_window": {"start": None, "end": None, "inferred_from_name": False},
                        "actual_exif_span": {"earliest": None, "latest": None},
                        "counts": {
                            "total": 0, "images": 0, "videos": 0, "audio": 0,
                            "documents": 0, "other": 0, "no_date": 0, "has_gps": 0
                        }
                    }
                    folders_by_lower[p_dir_lower] = p_dir
                curr = p_dir
            else:
                break

    # 1. Output folders_index.json
    index_payload = {
        "generated_at": datetime.now().isoformat(),
        "scan_source": scan_file.name,
        "root_path": norm_root,
        "total_folders": len(folders_data),
        "folders": folders_data
    }
    index_path = output_dir / f"Folder Report - Index{suffix}.json"
    with open(index_path, "w", encoding="utf-8") as f:
        json.dump(index_payload, f, indent=2, ensure_ascii=False)

    # 2. Build Tree Structure (nested dict and text lines) using case-insensitive parent links
    tree_lines = [norm_root]
    tree_node_graph = {"name": norm_root, "path": norm_root, "type": "root", "children": []}

    # Group children by normalized lowercase parent
    children_by_parent: dict[str, list[str]] = defaultdict(list)
    for fpath in folders_data:
        parent_norm = folders_data[fpath]["parent_path"].rstrip("\\/").lower()
        children_by_parent[parent_norm].append(fpath)

    for p in children_by_parent:
        children_by_parent[p].sort(key=lambda x: folders_data[x]["leaf_name"].lower())

    def render_subtree(parent_path: str, prefix: str = "", graph_parent: dict[str, Any] = None):
        children = children_by_parent.get(parent_path.rstrip("\\/").lower(), [])
        for i, child_path in enumerate(children):
            is_last = (i == len(children) - 1)
            connector = "└── " if is_last else "├── "
            child_prefix = prefix + ("    " if is_last else "│   ")

            c_info = folders_data[child_path]
            cnt = c_info["counts"]["total"]
            
            # Label annotation
            extra = []
            if c_info["event_window"]["inferred_from_name"]:
                extra.append(f"Window: {c_info['event_window']['start']}")
            elif c_info["actual_exif_span"]["earliest"]:
                extra.append(f"EXIF: {c_info['actual_exif_span']['earliest'][:10]}")
            extra_str = f" [{' | '.join(extra)}]" if extra else ""

            tree_lines.append(f"{prefix}{connector}{c_info['leaf_name']} ({cnt:,} items){extra_str}")

            child_node = {
                "name": c_info["leaf_name"],
                "path": child_path,
                "counts": c_info["counts"],
                "event_window": c_info["event_window"],
                "children": []
            }
            if graph_parent is not None:
                graph_parent["children"].append(child_node)

            render_subtree(child_path, child_prefix, child_node)

    # Top-level folders directly under root
    render_subtree(norm_root, "", tree_node_graph)

    # Handle any isolated roots or non-standard paths
    top_orphans = [p for p in children_by_parent if p not in folders_by_lower and p != norm_root_lower]
    for orphan in top_orphans:
        tree_lines.append(f"\n[Additional Root: {orphan}]")
        render_subtree(orphan, "", tree_node_graph)

    tree_txt_path = output_dir / f"Folder Report - Tree Structure{suffix}.txt"
    tree_txt_path.write_text("\n".join(tree_lines), encoding="utf-8")

    tree_json_path = output_dir / f"Folder Report - Tree Structure{suffix}.json"
    with open(tree_json_path, "w", encoding="utf-8") as f:
        json.dump(tree_node_graph, f, indent=2, ensure_ascii=False)

    console.print(f"  [bold green]✔ [/] Folder catalog indexed: [cyan]{index_path.name}[/]")
    console.print(f"  [bold green]✔ [/] Visual hierarchy tree created: [cyan]{tree_txt_path.name}[/]")
    console.print(f"  [bold green]✔ [/] Folder tree graph created: [cyan]{tree_json_path.name}[/]")


def main():
    parser = argparse.ArgumentParser(description="Compile fast folder catalog and tree indexes.")
    parser.add_argument("--scan-file", "-s", type=str, default=None, help="Path to scan_full_*.csv")
    parser.add_argument("--output-dir", "-o", type=str, default=None, help="Output directory for indexes")
    parser.add_argument("--root-dir", "-r", type=str, default=r"D:\RClone - Active", help="Root directory")
    parser.add_argument("--timestamp", "-t", type=str, default=None, help="Timestamp string to append to filenames")
    args = parser.parse_args()

    script_dir = Path(__file__).parent
    default_reports = script_dir.parent / "reports"
    out_dir = Path(args.output_dir) if args.output_dir else default_reports
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.scan_file:
        s_file = Path(args.scan_file)
    else:
        s_file = locate_latest_scan_file(out_dir)

    build_folder_index_and_tree(s_file, out_dir, args.root_dir, args.timestamp)


if __name__ == "__main__":
    main()
