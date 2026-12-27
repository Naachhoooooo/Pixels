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
    DATA_DIR,
    DEFAULT_MATCH_THRESHOLD,
    FACE_INDEX_NPZ,
    FACES_DB,
    PEOPLE_JSON,
    VISION_DIR,
    build_avatar_filename_map,
    ensure_faces_schema,
    load_people_registry,
    match_embeddings_to_people,
    rebuild_face_index_npz,
    sync_people_stats,
)

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".bmp"}
DEFAULT_SCAN_DIR = r"D:\RClone - Active"


def _load_excluded() -> List[str]:
    ex_path = DATA_DIR / "excluded.json"
    if not ex_path.is_file():
        return []
    data = json.loads(ex_path.read_text(encoding="utf-8"))
    return [os.path.normpath(p).lower() for p in data if isinstance(p, str)]


def _is_excluded(path_str: str, excludes: List[str]) -> bool:
    norm = os.path.normpath(path_str).lower()
    return any(norm == ex or norm.startswith(ex + os.sep) for ex in excludes)


def _walk_images(scan_dir: str, excludes: List[str]) -> List[Tuple[str, int, int]]:
    items: List[Tuple[str, int, int]] = []
    stack = [scan_dir]
    while stack:
        curr = stack.pop()
        if _is_excluded(curr, excludes):
            continue
        try:
            with os.scandir(curr) as it:
                for entry in it:
                    if entry.is_dir(follow_symlinks=False):
                        if not _is_excluded(entry.path, excludes):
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
    conn = sqlite3.connect(str(FACES_DB))
    try:
        n_files = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        n_faces = conn.execute("SELECT COUNT(*) FROM faces").fetchone()[0]
        n_matched = conn.execute("SELECT COUNT(*) FROM faces WHERE person_id IS NOT NULL AND person_id != ''").fetchone()[0]
        top_people = conn.execute(
            "SELECT person_id, COUNT(*) AS c FROM faces WHERE person_id IS NOT NULL AND person_id != '' "
            "GROUP BY person_id ORDER BY c DESC LIMIT 12"
        ).fetchall()
    finally:
        conn.close()

    _, ids, names, _ = load_people_registry()
    id_to_name = dict(zip(ids, names))
    db_mb = FACES_DB.stat().st_size / (1024 * 1024)
    npz_mb = FACE_INDEX_NPZ.stat().st_size / (1024 * 1024) if FACE_INDEX_NPZ.is_file() else 0.0
    avatars = len(list(AVATARS_DIR.glob("*.jpg"))) if AVATARS_DIR.is_dir() else 0

    print(f"Vision Cache Stats -> {VISION_DIR}")
    print(f"  faces.sqlite    : {db_mb:.2f} MB ({n_files:,} files, {n_faces:,} faces)")
    print(f"  face_index.npz  : {npz_mb:.2f} MB")
    print(f"  avatars/        : {avatars:,} JPEG(s)")
    print(f"  Assigned faces  : {n_matched:,} / {n_faces:,} ({(n_matched / n_faces * 100) if n_faces else 0:.1f}%)")
    print("  Top people      :", ", ".join(f"{id_to_name.get(pid, pid)}={cnt:,}" for pid, cnt in top_people))


def prune_missing() -> int:
    if not FACES_DB.is_file():
        return 0
    conn = sqlite3.connect(str(FACES_DB))
    removed = 0
    try:
        file_rows = conn.execute("SELECT filepath FROM files").fetchall()
        missing = [fp for (fp,) in file_rows if not os.path.isfile(fp)]
        if missing:
            conn.executemany("DELETE FROM faces WHERE filepath = ?", [(fp,) for fp in missing])
            conn.executemany("DELETE FROM files WHERE filepath = ?", [(fp,) for fp in missing])
            conn.commit()
            removed = len(missing)
    finally:
        conn.close()
    if removed:
        rebuild_face_index_npz()
    print(f"Pruned {removed:,} missing file(s) from faces.sqlite.")
    return removed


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

    excludes = _load_excluded()
    raw_people, person_ids, _, centroids = load_people_registry()
    avatar_map = build_avatar_filename_map(raw_people.get("people", []))

    conn = sqlite3.connect(str(FACES_DB))
    ensure_faces_schema(conn)
    existing: Dict[str, Tuple[int, int]] = {
        fp: (int(sz or 0), int(mt or 0))
        for fp, sz, mt in conn.execute("SELECT filepath, size, mtime_ns FROM files").fetchall()
    }

    disk_items = _walk_images(scan_dir, excludes)
    pending = [(fp, sz, mt) for fp, sz, mt in disk_items if existing.get(fp) != (sz, mt)]

    if batch_limit is not None and batch_limit > 0 and len(pending) > batch_limit:
        print(f"Batch limit active: scanning {batch_limit:,} of {len(pending):,} pending image(s)...", flush=True)
        pending = pending[:batch_limit]
    else:
        print(f"Found {len(pending):,} new/modified image(s) ({len(disk_items) - len(pending):,} already cached).", flush=True)

    if not pending:
        conn.close()
        return

    face_app = _init_insightface()
    processed = 0
    faces_added = 0

    try:
        for fp, sz, mt in pending:
            bgr = _read_bgr_image(fp)
            if bgr is None:
                conn.execute(
                    "INSERT OR REPLACE INTO files (filepath, size, mtime_ns, status) VALUES (?, ?, ?, ?)",
                    (fp, sz, mt, "unreadable"),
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
                "INSERT OR REPLACE INTO files (filepath, size, mtime_ns, status) VALUES (?, ?, ?, ?)",
                (fp, sz, mt, f"ok:{len(detected)}"),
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
    parser.add_argument("--prune", action="store_true", help="Remove missing/moved paths from faces.sqlite")
    parser.add_argument("--reassign", action="store_true", help="Re-match existing embeddings against people.json centroids")
    parser.add_argument("--sync-people", action="store_true", help="Refresh people.json counts & top_folders from faces.sqlite")
    args = parser.parse_args()

    if args.prune:
        prune_missing()
    if args.reassign:
        reassign_all_faces(threshold=args.threshold)
    elif args.sync_people:
        sync_people_stats()
    if args.stats:
        print_stats()
    if args.prune or args.reassign or args.sync_people or args.stats:
        return

    run_incremental_scan(scan_dir=args.scan_dir, threshold=args.threshold, batch_limit=args.batch_limit)


if __name__ == "__main__":
    main()
