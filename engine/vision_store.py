#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project Pixels — Vision Store & Cache Manager (engine/vision_store.py)

Manages clean structured face-recognition storage under cache/vision/:
  - cache/vision/faces.sqlite       (slim SQLite DB: files + faces + person_id, no base64 bloat)
  - cache/vision/avatars/<id>.jpg   (one cropped avatar JPEG per person in people.json)
  - cache/vision/face_index.npz     (packed float32 embeddings + person_ids for <5 ms cosine queries)
  - engine/data/people.json         (canonical identity registry & centroids)
"""

from __future__ import annotations

import base64
import json
import os
import re
import sqlite3
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

ENGINE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = ENGINE_DIR.parent
DATA_DIR = ENGINE_DIR / "data"
PEOPLE_JSON = DATA_DIR / "people.json"

VISION_DIR = PROJECT_ROOT / "cache" / "vision"
MODELS_DIR = VISION_DIR / "models"
AVATARS_DIR = VISION_DIR / "avatars"
FACES_DB = VISION_DIR / "faces.sqlite"
FACE_INDEX_NPZ = VISION_DIR / "face_index.npz"

LEGACY_FACES_DB = VISION_DIR / "test_faces.sqlite"
LEGACY_PEOPLE_JSON = VISION_DIR / "test_people.json"
LEGACY_PREVIEW_HTML = VISION_DIR / "test_people_preview.html"

DEFAULT_MATCH_THRESHOLD = 0.48


def _sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*]', "_", name).strip(" .")
    return cleaned or "unknown"


def build_avatar_filename_map(people_list: List[dict]) -> Dict[str, str]:
    """Return deterministic {person_id: '<Name>.jpg'} (disambiguating duplicate names with (<id>))."""
    used_lower: set[str] = set()
    mapping: Dict[str, str] = {}
    for p in people_list:
        pid = str(p["id"])
        base = _sanitize_filename(str(p.get("name") or pid))
        candidate = f"{base}.jpg"
        if candidate.lower() in used_lower:
            candidate = f"{base} ({pid}).jpg"
        used_lower.add(candidate.lower())
        mapping[pid] = candidate
    return mapping


def rename_avatars_to_names(
    avatars_dir: Path = AVATARS_DIR,
    people_path: Path = PEOPLE_JSON,
) -> int:
    """Rename existing <person_id>.jpg avatars to <Name>.jpg."""
    raw, _, _, _ = load_people_registry(people_path)
    mapping = build_avatar_filename_map(raw.get("people", []))
    renamed = 0
    for pid, target_name in mapping.items():
        old_p = avatars_dir / f"{pid}.jpg"
        new_p = avatars_dir / target_name
        if old_p.is_file() and old_p != new_p:
            if new_p.exists():
                new_p.unlink()
            old_p.rename(new_p)
            renamed += 1
    return renamed


def ensure_faces_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS files (
            filepath TEXT PRIMARY KEY,
            size INTEGER,
            mtime_ns INTEGER,
            status TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS faces (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filepath TEXT NOT NULL,
            face_idx INTEGER NOT NULL,
            det_score REAL,
            bbox_w INTEGER,
            bbox_h INTEGER,
            embedding BLOB NOT NULL,
            person_id TEXT,
            similarity REAL
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_faces_fp ON faces(filepath)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_faces_person ON faces(person_id)")
    conn.commit()


def load_people_registry(people_path: Path = PEOPLE_JSON) -> Tuple[dict, List[str], List[str], np.ndarray]:
    """Load engine/data/people.json and return (raw_dict, ids, names, centroids_Nx512)."""
    if not people_path.is_file():
        raise FileNotFoundError(f"Missing people registry: {people_path}")
    raw = json.loads(people_path.read_text(encoding="utf-8"))
    people = raw.get("people", [])
    ids: List[str] = []
    names: List[str] = []
    centroids: List[np.ndarray] = []

    for person in people:
        b64 = person.get("centroid_b64")
        if not b64:
            continue
        vec = np.frombuffer(base64.b64decode(b64), dtype=np.float32).copy()
        if vec.shape != (512,):
            continue
        norm = float(np.linalg.norm(vec))
        if norm > 1e-6:
            vec /= norm
        ids.append(str(person["id"]))
        names.append(str(person.get("name") or person["id"]))
        centroids.append(vec)

    mat = np.vstack(centroids).astype(np.float32) if centroids else np.zeros((0, 512), dtype=np.float32)
    return raw, ids, names, mat


def atomic_write_json(target_path: Path, data: dict) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(target_path.parent),
            prefix=f".{target_path.stem}_",
            suffix=".tmp",
            delete=False,
        ) as tf:
            tmp_path = Path(tf.name)
            json.dump(data, tf, indent=2, ensure_ascii=False)
            tf.flush()
            os.fsync(tf.fileno())
        os.replace(tmp_path, target_path)
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def match_embeddings_to_people(
    embeddings: np.ndarray,
    person_ids: List[str],
    centroids: np.ndarray,
    threshold: float = DEFAULT_MATCH_THRESHOLD,
) -> Tuple[List[Optional[str]], np.ndarray]:
    """Match (N, 512) normalized face embeddings to people centroids via cosine similarity."""
    n = len(embeddings)
    if n == 0 or len(centroids) == 0:
        return [None] * n, np.zeros(n, dtype=np.float32)

    sims = embeddings @ centroids.T  # (N, P)
    best_idx = np.argmax(sims, axis=1)
    best_sim = sims[np.arange(n), best_idx]
    assigned: List[Optional[str]] = [
        person_ids[int(idx)] if float(sc) >= threshold else None
        for idx, sc in zip(best_idx.tolist(), best_sim.tolist())
    ]
    return assigned, best_sim.astype(np.float32)


def rebuild_face_index_npz(db_path: Path = FACES_DB, out_path: Path = FACE_INDEX_NPZ) -> int:
    """Pack all faces from faces.sqlite into face_index.npz for instant vector queries."""
    if not db_path.is_file():
        raise FileNotFoundError(f"Missing faces database: {db_path}")

    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute(
            "SELECT id, filepath, face_idx, person_id, similarity, embedding FROM faces ORDER BY id"
        ).fetchall()
    finally:
        conn.close()

    if not rows:
        np.savez_compressed(
            str(out_path),
            face_ids=np.zeros(0, dtype=np.int64),
            filepaths=np.zeros(0, dtype=str),
            face_idxs=np.zeros(0, dtype=np.int32),
            person_ids=np.zeros(0, dtype=str),
            similarities=np.zeros(0, dtype=np.float32),
            embeddings=np.zeros((0, 512), dtype=np.float32),
        )
        return 0

    face_ids = np.array([r[0] for r in rows], dtype=np.int64)
    filepaths = np.array([r[1] for r in rows], dtype=str)
    face_idxs = np.array([r[2] for r in rows], dtype=np.int32)
    person_ids = np.array([r[3] or "" for r in rows], dtype=str)
    similarities = np.array([float(r[4] or 0.0) for r in rows], dtype=np.float32)
    embeddings = np.vstack([np.frombuffer(r[5], dtype=np.float32) for r in rows]).astype(np.float32)

    norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
    embeddings = np.divide(embeddings, np.maximum(norms, 1e-6))

    tmp = out_path.with_suffix(".tmp.npz")
    np.savez_compressed(
        str(tmp),
        face_ids=face_ids,
        filepaths=filepaths,
        face_idxs=face_idxs,
        person_ids=person_ids,
        similarities=similarities,
        embeddings=embeddings,
    )
    os.replace(tmp, out_path)
    return len(rows)


def load_face_index_npz(index_path: Path = FACE_INDEX_NPZ) -> Dict[str, np.ndarray]:
    if not index_path.is_file():
        raise FileNotFoundError(f"Missing face index: {index_path}")
    with np.load(str(index_path), allow_pickle=False) as d:
        return {k: d[k] for k in d.files}


def migrate_legacy_vision_cache(
    threshold: float = DEFAULT_MATCH_THRESHOLD,
    cleanup_legacy: bool = True,
) -> Dict[str, int]:
    """
    Migrate test_faces.sqlite -> slim faces.sqlite + avatars/<person_id>.jpg + face_index.npz.
    Preserves all existing files & 512-D embeddings while removing base64 thumbnail bloat.
    """
    t0 = time.time()
    if not LEGACY_FACES_DB.is_file():
        raise FileNotFoundError(f"Legacy DB not found: {LEGACY_FACES_DB}")

    VISION_DIR.mkdir(parents=True, exist_ok=True)
    AVATARS_DIR.mkdir(parents=True, exist_ok=True)

    raw, person_ids, _, centroids = load_people_registry()
    avatar_map = build_avatar_filename_map(raw.get("people", []))

    src_conn = sqlite3.connect(str(LEGACY_FACES_DB))
    file_rows = src_conn.execute("SELECT filepath, size, mtime_ns, status FROM files").fetchall()
    face_rows = src_conn.execute(
        "SELECT filepath, face_idx, det_score, bbox_w, bbox_h, embedding, thumb_b64 FROM faces ORDER BY id"
    ).fetchall()
    src_conn.close()

    embs = np.vstack([np.frombuffer(r[5], dtype=np.float32) for r in face_rows]).astype(np.float32)
    norms = np.linalg.norm(embs, axis=1, keepdims=True)
    embs = np.divide(embs, np.maximum(norms, 1e-6))

    assigned_pids, best_sims = match_embeddings_to_people(embs, person_ids, centroids, threshold=threshold)

    # Pick highest-quality face thumbnail per person_id for avatars/<person_id>.jpg
    best_avatar: Dict[str, Tuple[float, str]] = {}
    insert_faces = []
    matched_count = 0

    for idx, (fp, fidx, det_s, bw, bh, emb_blob, thumb_b64) in enumerate(face_rows):
        pid = assigned_pids[idx]
        sim = float(best_sims[idx])
        if pid is not None:
            matched_count += 1
            if thumb_b64:
                quality = float(sim) * 2.0 + min(1.0, float(bw or 0) * float(bh or 0) / 40000.0)
                prev = best_avatar.get(pid)
                if prev is None or quality > prev[0]:
                    best_avatar[pid] = (quality, thumb_b64)
        insert_faces.append((fp, fidx, det_s, bw, bh, emb_blob, pid, sim))

    avatars_written = 0
    for pid, (_, b64_str) in best_avatar.items():
        try:
            raw_img = base64.b64decode(b64_str)
            (AVATARS_DIR / avatar_map.get(pid, f"{pid}.jpg")).write_bytes(raw_img)
            avatars_written += 1
        except Exception:
            pass

    tmp_db = FACES_DB.with_suffix(".tmp.sqlite")
    if tmp_db.exists():
        tmp_db.unlink()
    dst_conn = sqlite3.connect(str(tmp_db))
    try:
        ensure_faces_schema(dst_conn)
        dst_conn.executemany(
            "INSERT OR REPLACE INTO files (filepath, size, mtime_ns, status) VALUES (?, ?, ?, ?)",
            file_rows,
        )
        dst_conn.executemany(
            "INSERT INTO faces (filepath, face_idx, det_score, bbox_w, bbox_h, embedding, person_id, similarity) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            insert_faces,
        )
        dst_conn.commit()
    finally:
        dst_conn.close()

    os.replace(tmp_db, FACES_DB)
    indexed_faces = rebuild_face_index_npz(FACES_DB, FACE_INDEX_NPZ)

    if cleanup_legacy:
        for old_file in (LEGACY_FACES_DB, LEGACY_PEOPLE_JSON, LEGACY_PREVIEW_HTML):
            if old_file.is_file():
                old_file.unlink()

    elapsed = round(time.time() - t0, 2)
    return {
        "files": len(file_rows),
        "faces": indexed_faces,
        "matched_faces": matched_count,
        "unassigned_faces": indexed_faces - matched_count,
        "avatars_written": avatars_written,
        "elapsed_s": elapsed,
    }


def sync_people_stats(
    db_path: Path = FACES_DB,
    people_path: Path = PEOPLE_JSON,
    places_path: Path = DATA_DIR / "places.json",
    scan_csv: Optional[Path] = None,
) -> int:
    """Refresh face_count, photo_count, and top_folders in engine/data/people.json from faces.sqlite."""
    raw, _, _, _ = load_people_registry(people_path)
    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute(
            "SELECT person_id, filepath FROM faces WHERE person_id IS NOT NULL AND person_id != ''"
        ).fetchall()
    finally:
        conn.close()

    face_counts: Counter[str] = Counter()
    photos_by_person: Dict[str, set[str]] = {}
    folder_counts: Dict[str, Counter[str]] = {}

    for pid, fp in rows:
        face_counts[pid] += 1
        photos_by_person.setdefault(pid, set()).add(fp)
        # Convert D:\RClone - Active\Personal\... -> Personal\...
        rel = fp
        if ":\\" in fp:
            parts = Path(fp).parts
            if len(parts) > 2 and parts[1].lower().startswith("rclone"):
                rel = str(Path(*parts[2:-1]))
            else:
                rel = str(Path(fp).parent)
        folder_counts.setdefault(pid, Counter())[rel] += 1

    total_faces = 0
    clustered_faces = 0
    conn = sqlite3.connect(str(db_path))
    try:
        total_faces = conn.execute("SELECT COUNT(*) FROM faces").fetchone()[0]
        clustered_faces = conn.execute(
            "SELECT COUNT(*) FROM faces WHERE person_id IS NOT NULL AND person_id != ''"
        ).fetchone()[0]
    finally:
        conn.close()

    for p in raw.get("people", []):
        pid = p["id"]
        if pid in face_counts:
            p["face_count"] = face_counts[pid]
            p["photo_count"] = len(photos_by_person.get(pid, ()))
            p["top_folders"] = [
                {"folder": fld, "count": cnt}
                for fld, cnt in folder_counts.get(pid, Counter()).most_common(5)
            ]

    raw["total_faces"] = total_faces
    raw["clustered_faces"] = clustered_faces
    raw["noise_faces"] = max(0, total_faces - clustered_faces)
    atomic_write_json(people_path, raw)
    return len(raw.get("people", []))


if __name__ == "__main__":
    if LEGACY_FACES_DB.is_file():
        res = migrate_legacy_vision_cache(cleanup_legacy=True)
        print("Migration complete:", res)
    else:
        print("Legacy test_faces.sqlite not present; rebuilding face_index.npz from faces.sqlite...")
        cnt = rebuild_face_index_npz()
        print("Rebuilt face_index.npz:", cnt, "faces")
