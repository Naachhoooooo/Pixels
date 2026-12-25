#!/usr/bin/env python3
"""
scripts/hasher.py — Read-only Cryptographic Hash & Exact-Duplicate Checker for Project Pixels.
Computes SHA-256 (or BLAKE2b) hashes for files or directories, and flags byte-identical files.

Usage:
    python scripts/hasher.py "D:\\RClone - Active\\Personal\\VVIET 2022 - 2025\\Gokulam 5 May 2025"
    python scripts/hasher.py file1.jpg file2.jpg --algo blake2b
"""

import argparse
import hashlib
import os
from collections import defaultdict

from pixels_common import resolve_library_path


def hash_file(path: str, algo: str = "sha256") -> str:
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def main():
    ap = argparse.ArgumentParser(description="Read-only SHA-256 / BLAKE2b hasher for files or folders.")
    ap.add_argument("targets", nargs="+", help="File(s) or folder(s) to hash")
    ap.add_argument("--algo", choices=["sha256", "blake2b"], default="sha256")
    ap.add_argument("-r", "--recursive", action="store_true", help="Recurse into subdirectories")
    args = ap.parse_args()

    by_hash: dict[str, list[str]] = defaultdict(list)
    for t in args.targets:
        p = resolve_library_path(t)
        if os.path.isfile(p):
            digest = hash_file(p, args.algo)
            by_hash[digest].append(p)
            print(f"{digest}  {p}")
        elif os.path.isdir(p):
            if args.recursive:
                for root, _, files in os.walk(p):
                    for fn in sorted(files):
                        fp = os.path.join(root, fn)
                        digest = hash_file(fp, args.algo)
                        by_hash[digest].append(fp)
                        print(f"{digest}  {fp}")
            else:
                for fn in sorted(os.listdir(p)):
                    fp = os.path.join(p, fn)
                    if os.path.isfile(fp):
                        digest = hash_file(fp, args.algo)
                        by_hash[digest].append(fp)
                        print(f"{digest}  {fp}")
        else:
            print(f"MISSING: {p}")

    dupes = {h: paths for h, paths in by_hash.items() if len(paths) > 1}
    if dupes:
        print(f"\n=== Exact Byte-Identical Groups ({len(dupes)}) ===")
        for h, paths in dupes.items():
            print(f"  {h[:16]}... ({len(paths)} copies):")
            for fp in paths:
                print(f"    - {fp}")


if __name__ == "__main__":
    main()
