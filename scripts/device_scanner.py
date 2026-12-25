#!/usr/bin/env python3
"""
scripts/device_scanner.py — Read-only EXIF Camera Model Scanner & Device Registry Matcher.
Scans a target folder (default: Personal\\Organize) and maps each EXIF Model against
engine/devices.json (user_devices, friend_devices, demo_or_showroom_devices, unassigned_found_models).

Usage:
    python scripts/device_scanner.py
    python scripts/device_scanner.py "Personal/VVIET 2022 - 2025/Gokulam 5 May 2025"
"""

import argparse
import json
import subprocess
from collections import Counter

from pixels_common import is_excluded_path, load_devices, resolve_library_path


def build_owner_lookup(reg: dict) -> dict[str, str]:
    lookup: dict[str, str] = {}
    for model, info in reg.get("user_devices", {}).items():
        lookup[model] = f"USER ({info.get('role', '')})"
    for owner, info in reg.get("friend_devices", {}).items():
        for key in ("current", "previous", "other_sources"):
            val = info.get(key)
            if isinstance(val, list):
                for item in val:
                    lookup[item.split(" (")[0]] = f"Friend: {owner}"
                    if "(" in item and ")" in item:
                        lookup[item.split("(")[1].split(")")[0]] = f"Friend: {owner}"
            elif isinstance(val, str) and val:
                lookup[val.split(" (")[0]] = f"Friend: {owner}"
                if "(" in val and ")" in val:
                    lookup[val.split("(")[1].split(")")[0]] = f"Friend: {owner}"
    for model in reg.get("demo_or_showroom_devices", {}):
        lookup[model] = "Showroom / Demo"
    for model, info in reg.get("unassigned_found_models", {}).items():
        owner = info.get("owner") or "UNASSIGNED"
        lookup[model] = f"Registry: {owner}"
    return lookup


def main():
    ap = argparse.ArgumentParser(description="Read-only EXIF Model scanner against engine/devices.json.")
    ap.add_argument("folder", nargs="?", default=r"Personal\Organize", help="Folder to scan (default: Personal\\Organize)")
    args = ap.parse_args()

    target = resolve_library_path(args.folder)
    if is_excluded_path(target):
        print(f"SKIPPED: {target} is in engine/exclude_folders.json")
        return

    res = subprocess.run(
        ["exiftool", "-r", "-T", "-Model", target],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    counts = Counter(line.strip() for line in res.stdout.splitlines() if line.strip())
    lookup = build_owner_lookup(load_devices())

    print(f"Scanned : {target}")
    print(f"Files   : {sum(counts.values())}\n")
    for model, cnt in counts.most_common():
        owner = lookup.get(model, "NEW / NOT IN devices.json") if model != "-" else "(No EXIF Model)"
        print(f"  {cnt:5d} | {model:22} | {owner}")


if __name__ == "__main__":
    main()
