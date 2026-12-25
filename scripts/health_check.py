#!/usr/bin/env python3
"""
scripts/health_check.py — Read-only Governance, Path & Skill Integrity Validator for Project Pixels.
Validates engine/*.json files, checks that all intended.json and exclude_folders.json paths exist
on disk under D:\\RClone - Active, checks skills/ frontmatter, and prints latest metrics_history.json.

Usage:
    python scripts/health_check.py
"""

import glob
import json
import os

from pixels_common import ENGINE_DIR, LIBRARY_ROOT, PROJECT_ROOT

GOV_FILES = [
    "intended.json",
    "devices.json",
    "places.json",
    "exclude_folders.json",
    "triage_state.json",
    "metrics_history.json",
    "resolved_baseline.json",
]


def main():
    issues = 0
    print("=== 1. Governance JSON Validation ===")
    loaded = {}
    for fn in GOV_FILES:
        p = os.path.join(ENGINE_DIR, fn)
        if not os.path.exists(p):
            print(f"  [MISSING] {fn}")
            issues += 1
            continue
        try:
            with open(p, "r", encoding="utf-8") as f:
                loaded[fn] = json.load(f)
            print(f"  [OK]      {fn}")
        except Exception as e:
            print(f"  [INVALID] {fn}: {e}")
            issues += 1

    print("\n=== 2. Path Checks on D:\\RClone - Active ===")
    if os.path.exists(LIBRARY_ROOT):
        intended = loaded.get("intended.json", {}).get("folders", {})
        stale = [k for k in intended if not os.path.isdir(os.path.join(LIBRARY_ROOT, k.replace("/", "\\")))]
        print(f"  intended.json rules : {len(intended)} (stale/missing: {len(stale)})")
        for s in stale:
            print(f"    [STALE] {s}")
            issues += 1

        excludes = loaded.get("exclude_folders.json", [])
        bad_ex = [p for p in excludes if not os.path.isdir(p)]
        print(f"  exclude_folders     : {len(excludes)} (missing: {len(bad_ex)})")
        for b in bad_ex:
            print(f"    [MISSING] {b}")
            issues += 1
    else:
        print(f"  [SKIP] Library root not mounted: {LIBRARY_ROOT}")

    print("\n=== 3. Skills Validation ===")
    skills = sorted(glob.glob(os.path.join(PROJECT_ROOT, "skills", "*", "SKILL.md")))
    print(f"  Skills found: {len(skills)}")
    for s in skills:
        txt = open(s, "r", encoding="utf-8").read()
        has_name = any(l.startswith("name:") for l in txt.splitlines()[:6])
        if not has_name:
            print(f"    [INVALID FRONTMATTER] {s}")
            issues += 1
        if "generate_contact_sheet.py" in txt or "pixels-folder-audit/scripts" in txt:
            print(f"    [STALE SCRIPT REF] {s}")
            issues += 1

    snaps = loaded.get("metrics_history.json", {}).get("snapshots", [])
    if snaps:
        latest = snaps[-1]
        print("\n=== 4. Latest Metrics Snapshot ===")
        print(
            f"  {latest.get('timestamp')} | total={latest.get('total_files')} | "
            f"missing_date={latest.get('missing_date')} | organize={latest.get('organize_total')} | "
            f"pending={latest.get('pending')}"
        )

    print(f"\nHealth check finished with {issues} issue(s).")


if __name__ == "__main__":
    main()
