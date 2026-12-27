#!/usr/bin/env python3
"""
scripts/pixels_common.py — Shared discovery & governance helpers for Project Pixels scripts.
Eliminates duplicated root, CSV, JSON, and exclude_folders logic across tools.
"""

import glob
import json
import math
import os
from typing import Dict, List, Optional

LIBRARY_ROOT = r"D:\RClone - Active"


def find_project_root() -> str:
    curr = os.path.dirname(os.path.abspath(__file__))
    while curr and os.path.dirname(curr) != curr:
        if os.path.exists(os.path.join(curr, "engine")) and os.path.exists(os.path.join(curr, "reports")):
            return curr
        curr = os.path.dirname(curr)
    return r"d:\Projects\Pixels"


PROJECT_ROOT = find_project_root()
ENGINE_DIR = os.path.join(PROJECT_ROOT, "engine")
ENGINE_DATA_DIR = os.path.join(ENGINE_DIR, "data")
REPORTS_DIR = os.path.join(PROJECT_ROOT, "reports")
EXPORTS_DIR = os.path.join(PROJECT_ROOT, "exports")


_REPORT_ALIASES = {
    "scan full": ["Scan Report - Full Library", "Scan - Full"],
    "scan no date": ["Scan Report - Missing Date", "Scan - Missing Date"],
    "scan no gps": ["Scan Report - Missing GPS", "Scan - Missing GPS"],
    "scan corrupted": ["Scan Report - Corrupted Files", "Scan - Corrupted"],
    "scan summary": ["Scan Report - Summary", "Scan - Summary"],
    "folders index": ["Folder Report - Index", "Folder Index"],
    "folders tree": ["Folder Report - Tree Structure", "Folder Tree"],
    "folder verification": ["Folder Report - Verification", "Folder Verification"],
    "anomaly report": ["Anomaly Report - Findings", "Anomaly Report"],
}


def get_latest_report(prefix: str, ext: str = ".csv") -> Optional[str]:
    prefixes: List[str] = []
    for alias in _REPORT_ALIASES.get(prefix.lower(), []):
        if alias not in prefixes:
            prefixes.append(alias)
    if prefix not in prefixes:
        prefixes.append(prefix)

    patterns: List[str] = []
    for p in prefixes:
        patterns.extend([
            os.path.join(REPORTS_DIR, f"{p}{ext}"),
            os.path.join(REPORTS_DIR, f"{p} *{ext}"),
            os.path.join(REPORTS_DIR, f"{p.replace(' ', '_')}_*{ext}"),
        ])
    matches: List[str] = []
    for pat in patterns:
        matches.extend(glob.glob(pat))
    return max(matches, key=os.path.getmtime) if matches else None


def load_exclude_folders() -> List[str]:
    path = os.path.join(ENGINE_DATA_DIR, "excluded.json")
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return [os.path.normpath(p).lower() for p in data if isinstance(p, str)]


def is_excluded_path(filepath: str, excludes: Optional[List[str]] = None) -> bool:
    if excludes is None:
        excludes = load_exclude_folders()
    norm = os.path.normpath(filepath).lower()
    return any(norm == ex or norm.startswith(ex + os.sep) for ex in excludes)


def load_devices() -> Dict:
    path = os.path.join(ENGINE_DATA_DIR, "devices.json")
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_places() -> List[Dict]:
    path = os.path.join(ENGINE_DATA_DIR, "places.json")
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f).get("places", [])


def match_place(lat: float, lon: float, places: Optional[List[Dict]] = None) -> Optional[str]:
    if places is None:
        places = load_places()
    best_name, best_dist = None, float("inf")
    for pl in places:
        plat, plon = pl.get("lat"), pl.get("lon")
        rad = pl.get("radius_km", 0.5)
        if plat is None or plon is None:
            continue
        dlat = math.radians(lat - plat)
        dlon = math.radians(lon - plon)
        a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(plat)) * math.cos(math.radians(lat)) * math.sin(dlon / 2) ** 2
        km = 6371.0 * 2 * math.asin(min(1.0, math.sqrt(a)))
        if km <= rad and km < best_dist:
            best_dist = km
            best_name = pl.get("name")
    return best_name


def resolve_library_path(folder_rel_or_abs: str) -> str:
    if os.path.isabs(folder_rel_or_abs):
        return os.path.normpath(folder_rel_or_abs)
    return os.path.normpath(os.path.join(LIBRARY_ROOT, folder_rel_or_abs.replace("/", "\\")))
