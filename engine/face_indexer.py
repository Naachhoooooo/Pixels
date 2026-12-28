#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project Pixels — Incremental Face Indexer (engine/face_indexer.py)

Extracts 512-D InsightFace (buffalo_l) embeddings for new/modified images under
D:\\RClone - Active (respecting engine/data/excluded.json), matches faces against
engine/data/people.json centroids, and updates cache/vision/faces.sqlite +
cache/vision/face_index.npz.

Usage:
    python engine/face_indexer.py --stats
    python engine/face_indexer.py --reassign
    python engine/face_indexer.py --prune
    python engine/face_indexer.py --batch-limit 500
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageOps

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vision_store import (  # noqa: E402
    AVATARS_DIR,
    DEFAULT_MATCH_THRESHOLD,
    FACE_INDEX_NPZ,
    FACES_DB,
    VISION_DIR,
    build_avatar_filename_map,
    compute_content_hash,
    ensure_faces_schema,
    is_excluded_path,
    load_excluded_paths,
    load_people_registry,
    match_embeddings_to_people,
    rebuild_face_index_npz,
    sync_people_stats,
)

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".bmp", ".tif", ".tiff"}
DEFAULT_SCAN_DIR = r"D:\RClone - Active"


def _walk_images(scan_dir: str, excludes: List[str]) -> List[Tuple[str, int, int]]:
    items: List[Tuple[str, int, int]] = []
    stack = [scan_dir]
    while stack:
        curr = stack.pop()
        if is_excluded_path(curr, excludes):
            continue
        try:
            with os.scandir(curr) as it:
                for entry in it:
                    if entry.is_dir(follow_symlinks=False):
                        if not is_excluded_path(entry.path, excludes):
                            stack.append(entry.path)
                    elif entry.is_file(follow_symlinks=False):
                        if os.path.splitext(entry.name)[1].lower() in IMAGE_EXTS:
                            st = entry.stat()
                            items.append((entry.path, st.st_size, st.st_mtime_ns))
        except OSError:
            continue
    items.sort(key=lambda x: x[0].lower())
    return items


def _read_bgr_image(filepath: str, max_side: int = 1600) -> Optional[np.ndarray]:
    try:
        with Image.open(filepath) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            if max(im.size) > max_side:
                im.thumbnail((max_side, max_side), Image.Resampling.BILINEAR)
            rgb = np.asarray(im, dtype=np.uint8)
            return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    except Exception:
        return None


def _init_insightface():
    from insightface.app import FaceAnalysis

    providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
    app = FaceAnalysis(name="buffalo_l", root=str(VISION_DIR), providers=providers)
    app.prepare(ctx_id=0, det_size=(640, 640))
    return app


def print_stats() -> None:
    if not FACES_DB.is_file():
        print(f"Missing {FACES_DB}. Run vision_store.py or face_indexer.py first.")
        return
    raw, ids, names, _ = load_people_registry()
    named_ids = [p["id"] for p in raw.get("people", []) if p.get("name") and not str(p["name"]).startswith("person_")]
    conn = sqlite3.connect(str(FACES_DB))
    ensure_faces_schema(conn)
    try:
        n_files = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        n_hashed = conn.execute("SELECT COUNT(*) FROM files WHERE content_hash IS NOT NULL AND content_hash != ''").fetchone()[0]
        n_faces = conn.execute("SELECT COUNT(*) FROM faces").fetchone()[0]
        n_matched = conn.execute("SELECT COUNT(*) FROM faces WHERE person_id IS NOT NULL AND person_id != ''").fetchone()[0]
        n_unassigned_hi = conn.execute(
            "SELECT COUNT(*) FROM faces WHERE (person_id IS NULL OR person_id = '') AND det_score >= 0.70 AND bbox_w >= 60 AND bbox_h >= 60"
        ).fetchone()[0]
        n_named_faces = 0
        if named_ids:
            ph = ",".join("?" * len(named_ids))
            n_named_faces = conn.execute(f"SELECT COUNT(*) FROM faces WHERE person_id IN ({ph})", named_ids).fetchone()[0]
        top_people = conn.execute(
            "SELECT person_id, COUNT(*) AS c FROM faces WHERE person_id IS NOT NULL AND person_id != '' "
            "GROUP BY person_id ORDER BY c DESC LIMIT 12"
        ).fetchall()
    finally:
        conn.close()

    id_to_name = dict(zip(ids, names))
    db_mb = FACES_DB.stat().st_size / (1024 * 1024)
    npz_mb = FACE_INDEX_NPZ.stat().st_size / (1024 * 1024) if FACE_INDEX_NPZ.is_file() else 0.0
    avatars = len(list(AVATARS_DIR.glob("*.jpg"))) if AVATARS_DIR.is_dir() else 0

    print(f"Vision Cache Stats -> {VISION_DIR}")
    print(f"  faces.sqlite    : {db_mb:.2f} MB ({n_files:,} files, {n_hashed:,} hashed, {n_faces:,} faces)")
    print(f"  face_index.npz  : {npz_mb:.2f} MB")
    print(f"  avatars/        : {avatars:,} JPEG(s)")
    print(
        f"  Assigned faces  : {n_matched:,} / {n_faces:,} ({(n_matched / n_faces * 100) if n_faces else 0:.1f}%) "
        f"[named={n_named_faces:,}, unnamed={n_matched - n_named_faces:,}, hi-conf unknowns={n_unassigned_hi:,}]"
    )
    print("  Top people      :", ", ".join(f"{id_to_name.get(pid, pid)}={cnt:,}" for pid, cnt in top_people))


def _relink_and_clean_db(
    conn: sqlite3.Connection,
    disk_items: List[Tuple[str, int, int]],
    excludes: List[str],
    prune_unmatched_missing: bool = False,
) -> Dict[str, int]:
    """
    Remove excluded paths and relink moved/renamed files before running InsightFace.
    Relinks via content_hash first, then unique (size, mtime_ns, ext) match.
    """
    ensure_faces_schema(conn)
    db_rows = conn.execute("SELECT filepath, size, mtime_ns, status, content_hash FROM files").fetchall()

    # 1. Remove excluded paths from existing DB
    excluded_fps = [fp for fp, _, _, _, _ in db_rows if is_excluded_path(fp, excludes)]
    if excluded_fps:
        conn.executemany("DELETE FROM faces WHERE filepath = ?", [(fp,) for fp in excluded_fps])
        conn.executemany("DELETE FROM files WHERE filepath = ?", [(fp,) for fp in excluded_fps])
        conn.commit()
        db_rows = [r for r in db_rows if not is_excluded_path(r[0], excludes)]

    existing_map: Dict[str, Tuple[int, int, str, Optional[str]]] = {
        fp: (int(sz or 0), int(mt or 0), str(st or ""), ch)
        for fp, sz, mt, st, ch in db_rows
    }
    pending = [(fp, sz, mt) for fp, sz, mt in disk_items if existing_map.get(fp, (None, None))[0:2] != (sz, mt)]

    # Identify missing-on-disk DB files
    missing_rows = [
        (fp, sz, mt, st, ch)
        for fp, (sz, mt, st, ch) in ((fp, existing_map[fp]) for fp in existing_map)
        if not os.path.isfile(fp)
    ]

    # Build lookup tables for relinking missing DB rows
    missing_by_hash: Dict[Tuple[str, str], List[Tuple[str, int, int, str]]] = {}
    missing_by_stat: Dict[Tuple[int, int, str], List[Tuple[str, int, int, str, Optional[str]]]] = {}
    for fp, sz, mt, st, ch in missing_rows:
        ext = os.path.splitext(fp)[1].lower()
        if ch:
            missing_by_hash.setdefault((ch, ext), []).append((fp, sz, mt, st))
        missing_by_stat.setdefault((sz, mt, ext), []).append((fp, sz, mt, st, ch))

    # Build lookup of existing on-disk hashed files for duplicate-copy cloning
    existing_by_hash: Dict[Tuple[str, str], str] = {}
    for fp, (_, _, _, ch) in existing_map.items():
        if ch and os.path.isfile(fp):
            existing_by_hash.setdefault((ch, os.path.splitext(fp)[1].lower()), fp)

    # Group pending by (sz, mt, ext) to verify 1-to-1 stat uniqueness
    pending_stat_counts: Dict[Tuple[int, int, str], int] = {}
    for fp, sz, mt in pending:
        k = (sz, mt, os.path.splitext(fp)[1].lower())
        pending_stat_counts[k] = pending_stat_counts.get(k, 0) + 1

    relinked = 0
    cloned = 0
    consumed_missing: set[str] = set()
    still_pending: List[Tuple[str, int, int]] = []

    for new_fp, sz, mt in pending:
        ext = os.path.splitext(new_fp)[1].lower()
        stat_key = (sz, mt, ext)
        old_fp = None
        new_hash: Optional[str] = None

        # Tier A: exact content_hash match against missing DB rows (only compute hash if any hashed missing rows exist)
        if missing_by_hash or existing_by_hash:
            new_hash = compute_content_hash(new_fp)
            if new_hash and (new_hash, ext) in missing_by_hash:
                candidates = [c for c in missing_by_hash[(new_hash, ext)] if c[0] not in consumed_missing]
                if candidates:
                    old_fp = candidates[0][0]

        # Tier B: unique 1-to-1 (size, mtime_ns, ext) match for legacy rows without content_hash
        if old_fp is None and pending_stat_counts.get(stat_key, 0) == 1:
            candidates = [c for c in missing_by_stat.get(stat_key, []) if c[0] not in consumed_missing]
            if len(candidates) == 1:
                old_fp = candidates[0][0]
                if new_hash is None:
                    new_hash = compute_content_hash(new_fp)

        if old_fp is not None:
            old_status = existing_map[old_fp][2]
            conn.execute("DELETE FROM files WHERE filepath = ?", (old_fp,))
            conn.execute(
                "INSERT OR REPLACE INTO files (filepath, size, mtime_ns, status, content_hash) VALUES (?, ?, ?, ?, ?)",
                (new_fp, sz, mt, old_status, new_hash),
            )
            conn.execute("UPDATE faces SET filepath = ? WHERE filepath = ?", (new_fp, old_fp))
            consumed_missing.add(old_fp)
            if new_hash:
                existing_by_hash.setdefault((new_hash, ext), new_fp)
            relinked += 1
            continue

        # Tier C: clone face embeddings from an identical existing file (verified content_hash)
        if new_hash and (new_hash, ext) in existing_by_hash:
            src_fp = existing_by_hash[(new_hash, ext)]
            src_status = existing_map[src_fp][2]
            src_faces = conn.execute(
                "SELECT face_idx, det_score, bbox_w, bbox_h, embedding, person_id, similarity FROM faces WHERE filepath = ?",
                (src_fp,),
            ).fetchall()
            conn.execute("DELETE FROM faces WHERE filepath = ?", (new_fp,))
            if src_faces:
                conn.executemany(
                    "INSERT INTO faces (filepath, face_idx, det_score, bbox_w, bbox_h, embedding, person_id, similarity) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    [(new_fp, *row) for row in src_faces],
                )
            conn.execute(
                "INSERT OR REPLACE INTO files (filepath, size, mtime_ns, status, content_hash) VALUES (?, ?, ?, ?, ?)",
                (new_fp, sz, mt, src_status, new_hash),
            )
            cloned += 1
            continue

        still_pending.append((new_fp, sz, mt))

    pruned = 0
    if prune_unmatched_missing:
        truly_missing = [fp for fp, _, _, _, _ in missing_rows if fp not in consumed_missing]
        if truly_missing:
            conn.executemany("DELETE FROM faces WHERE filepath = ?", [(fp,) for fp in truly_missing])
            conn.executemany("DELETE FROM files WHERE filepath = ?", [(fp,) for fp in truly_missing])
            pruned = len(truly_missing)

    if excluded_fps or relinked or cloned or pruned:
        conn.commit()

    return {
        "excluded": len(excluded_fps),
        "relinked": relinked,
        "cloned": cloned,
        "pruned": pruned,
        "still_pending": len(still_pending),
    }, still_pending


def prune_missing(scan_dir: str = DEFAULT_SCAN_DIR) -> int:
    if not FACES_DB.is_file():
        return 0
    excludes = load_excluded_paths()
    disk_items = _walk_images(scan_dir, excludes) if os.path.isdir(scan_dir) else []
    conn = sqlite3.connect(str(FACES_DB))
    try:
        stats, _ = _relink_and_clean_db(conn, disk_items, excludes, prune_unmatched_missing=True)
    finally:
        conn.close()

    changed = stats["excluded"] + stats["relinked"] + stats["cloned"] + stats["pruned"]
    if changed:
        rebuild_face_index_npz()
        sync_people_stats()
    print(
        f"Prune/Relink complete: relinked={stats['relinked']:,}, cloned={stats['cloned']:,}, "
        f"excluded={stats['excluded']:,}, pruned={stats['pruned']:,}."
    )
    return stats["pruned"]


def backfill_content_hashes(batch_limit: Optional[int] = None) -> int:
    """Compute BLAKE3/SHA-256 content_hash for existing faces.sqlite rows missing one."""
    if not FACES_DB.is_file():
        return 0
    conn = sqlite3.connect(str(FACES_DB))
    ensure_faces_schema(conn)
    updated = 0
    try:
        rows = conn.execute(
            "SELECT filepath FROM files WHERE content_hash IS NULL OR content_hash = ''"
        ).fetchall()
        if batch_limit and batch_limit > 0:
            rows = rows[:batch_limit]
        updates = []
        for (fp,) in rows:
            if os.path.isfile(fp):
                ch = compute_content_hash(fp)
                if ch:
                    updates.append((ch, fp))
            if len(updates) >= 500:
                conn.executemany("UPDATE files SET content_hash = ? WHERE filepath = ?", updates)
                conn.commit()
                updated += len(updates)
                updates.clear()
        if updates:
            conn.executemany("UPDATE files SET content_hash = ? WHERE filepath = ?", updates)
            conn.commit()
            updated += len(updates)
    finally:
        conn.close()
    print(f"Backfilled content_hash for {updated:,} file(s).")
    return updated


def reassign_all_faces(threshold: float = DEFAULT_MATCH_THRESHOLD) -> int:
    if not FACES_DB.is_file():
        raise FileNotFoundError(f"Missing {FACES_DB}")
    _, person_ids, _, centroids = load_people_registry()
    conn = sqlite3.connect(str(FACES_DB))
    try:
        rows = conn.execute("SELECT id, embedding FROM faces ORDER BY id").fetchall()
        if not rows:
            return 0
        embs = np.vstack([np.frombuffer(r[1], dtype=np.float32) for r in rows]).astype(np.float32)
        norms = np.linalg.norm(embs, axis=1, keepdims=True)
        embs = np.divide(embs, np.maximum(norms, 1e-6))
        assigned, sims = match_embeddings_to_people(embs, person_ids, centroids, threshold=threshold)
        updates = [(pid, float(sim), int(rid)) for (rid, _), pid, sim in zip(rows, assigned, sims)]
        conn.executemany("UPDATE faces SET person_id = ?, similarity = ? WHERE id = ?", updates)
        conn.commit()
    finally:
        conn.close()

    rebuild_face_index_npz()
    sync_people_stats()
    matched = sum(1 for pid in assigned if pid is not None)
    print(f"Reassigned {len(rows):,} faces (threshold={threshold:.2f}): {matched:,} matched, {len(rows) - matched:,} unassigned.")
    return matched


def run_incremental_scan(
    scan_dir: str = DEFAULT_SCAN_DIR,
    threshold: float = DEFAULT_MATCH_THRESHOLD,
    batch_limit: Optional[int] = None,
) -> None:
    t0 = time.time()
    VISION_DIR.mkdir(parents=True, exist_ok=True)
    AVATARS_DIR.mkdir(parents=True, exist_ok=True)

    excludes = load_excluded_paths()
    raw_people, person_ids, _, centroids = load_people_registry()
    avatar_map = build_avatar_filename_map(raw_people.get("people", []))

    conn = sqlite3.connect(str(FACES_DB))
    ensure_faces_schema(conn)

    disk_items = _walk_images(scan_dir, excludes)
    relink_stats, pending = _relink_and_clean_db(conn, disk_items, excludes, prune_unmatched_missing=False)
    cache_mutated = (relink_stats["excluded"] + relink_stats["relinked"] + relink_stats["cloned"]) > 0
    if cache_mutated:
        print(
            f"Pre-scan relink/clean: relinked={relink_stats['relinked']:,}, cloned={relink_stats['cloned']:,}, "
            f"excluded={relink_stats['excluded']:,}.",
            flush=True,
        )

    if batch_limit is not None and batch_limit > 0 and len(pending) > batch_limit:
        print(f"Batch limit active: scanning {batch_limit:,} of {len(pending):,} pending image(s)...", flush=True)
        pending = pending[:batch_limit]
    else:
        print(f"Found {len(pending):,} new/modified image(s) ({len(disk_items) - len(pending):,} already cached).", flush=True)

    if not pending:
        conn.close()
        if cache_mutated:
            rebuild_face_index_npz()
            sync_people_stats()
        return

    face_app = _init_insightface()
    processed = 0
    faces_added = 0

    try:
        for fp, sz, mt in pending:
            content_hash = compute_content_hash(fp)
            bgr = _read_bgr_image(fp)
            if bgr is None:
                conn.execute(
                    "INSERT OR REPLACE INTO files (filepath, size, mtime_ns, status, content_hash) VALUES (?, ?, ?, ?, ?)",
                    (fp, sz, mt, "unreadable", content_hash),
                )
                processed += 1
                continue

            detected = face_app.get(bgr)
            conn.execute("DELETE FROM faces WHERE filepath = ?", (fp,))

            if detected:
                embs = np.vstack([f.normed_embedding.astype(np.float32) for f in detected])
                assigned, sims = match_embeddings_to_people(embs, person_ids, centroids, threshold=threshold)
                for idx, face in enumerate(detected):
                    x1, y1, x2, y2 = [int(v) for v in face.bbox]
                    bw, bh = max(0, x2 - x1), max(0, y2 - y1)
                    pid = assigned[idx]
                    sim = float(sims[idx])
                    emb_blob = embs[idx].astype(np.float32).tobytes()
                    conn.execute(
                        "INSERT INTO faces (filepath, face_idx, det_score, bbox_w, bbox_h, embedding, person_id, similarity) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (fp, idx, float(face.det_score), bw, bh, emb_blob, pid, sim),
                    )
                    faces_added += 1

                    # Generate avatar if matched person doesn't have one yet
                    avatar_file = AVATARS_DIR / avatar_map.get(pid, f"{pid}.jpg") if pid is not None else None
                    if avatar_file is not None and not avatar_file.is_file():
                        h_img, w_img = bgr.shape[:2]
                        cx1, cy1 = max(0, x1 - 10), max(0, y1 - 10)
                        cx2, cy2 = min(w_img, x2 + 10), min(h_img, y2 + 10)
                        crop = bgr[cy1:cy2, cx1:cx2]
                        if crop.size > 0:
                            cv2.imwrite(str(avatar_file), crop)

            conn.execute(
                "INSERT OR REPLACE INTO files (filepath, size, mtime_ns, status, content_hash) VALUES (?, ?, ?, ?, ?)",
                (fp, sz, mt, f"ok:{len(detected)}", content_hash),
            )
            processed += 1
            if processed % 100 == 0:
                conn.commit()
                print(f"  scanned {processed:,}/{len(pending):,} (+{faces_added:,} faces, {time.time() - t0:.1f}s)", flush=True)

        conn.commit()
    finally:
        conn.close()

    rebuild_face_index_npz()
    sync_people_stats()
    print(f"Scan complete: {processed:,} image(s), +{faces_added:,} face(s) in {time.time() - t0:.1f}s.", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Incremental InsightFace indexer for Project Pixels.")
    parser.add_argument("--scan-dir", default=DEFAULT_SCAN_DIR, help="Root library folder to scan")
    parser.add_argument("--threshold", type=float, default=DEFAULT_MATCH_THRESHOLD, help="Cosine similarity threshold for person matching")
    parser.add_argument("--batch-limit", type=int, default=None, help="Max new images to scan in this run")
    parser.add_argument("--stats", action="store_true", help="Print vision cache statistics")
    parser.add_argument("--prune", action="store_true", help="Relink moved files, remove excluded/missing paths from faces.sqlite")
    parser.add_argument("--backfill-hashes", action="store_true", help="Compute content_hash for already-indexed files missing a hash")
    parser.add_argument("--reassign", action="store_true", help="Re-match existing embeddings against people.json centroids")
    parser.add_argument("--sync-people", action="store_true", help="Refresh people.json counts, top_folders, and top_places from faces.sqlite")
    args = parser.parse_args()

    if args.prune:
        prune_missing(scan_dir=args.scan_dir)
    if args.backfill_hashes:
        backfill_content_hashes(batch_limit=args.batch_limit)
    if args.reassign:
        reassign_all_faces(threshold=args.threshold)
    elif args.sync_people:
        sync_people_stats()
    if args.stats:
        print_stats()
    if args.prune or args.backfill_hashes or args.reassign or args.sync_people or args.stats:
        return

    run_incremental_scan(scan_dir=args.scan_dir, threshold=args.threshold, batch_limit=args.batch_limit)


if __name__ == "__main__":
    main()
