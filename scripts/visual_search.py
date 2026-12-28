#!/usr/bin/env python3
"""
scripts/visual_search.py — Flexible Perceptual Visual Similarity Engine for Project Pixels.

Computes a compact hybrid fingerprint per image:
  - 64-bit pHash + 64-bit dHash (near-duplicates, re-saves, crops, WhatsApp compressions)
  - 48-D CIE Lab 4x4 spatial color-structure vector (sequential photos, same scene/lighting/outfit)
  - Aspect ratio metadata

Maintains an incremental fingerprint cache in cache/similarity/visual_index.npz keyed by
(filepath, size, mtime_ns) and respects engine/data/excluded.json.

Usage:
    python scripts/visual_search.py "<target_image>" --mode sequence --top 15 --sheet
    python scripts/visual_search.py "<target_image>" --mode dupe --scope "Personal\\VVIET 2022 - 2025"
    python scripts/visual_search.py --index-only
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import multiprocessing
import os
import signal
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

os.environ.setdefault("OPENCV_FFMPEG_LOGLEVEL", "-8")
os.environ.setdefault("OPENCV_LOG_LEVEL", "SILENT")
os.environ.setdefault("FFMPEG_LOGLEVEL", "quiet")

import cv2
import imagehash
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

try:
    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_SILENT)
except Exception:
    pass

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pixels_common import (  # noqa: E402
    EXPORTS_DIR,
    LIBRARY_ROOT,
    PROJECT_ROOT,
    get_latest_report,
    is_excluded_path,
    load_exclude_folders,
    resolve_library_path,
)

_ENGINE_DIR = os.path.join(PROJECT_ROOT, "engine")
if _ENGINE_DIR not in sys.path:
    sys.path.insert(0, _ENGINE_DIR)

try:
    from vision_store import (
        DEFAULT_MATCH_THRESHOLD,
        FACES_DB,
        load_face_index_npz,
        load_people_registry,
        match_embeddings_to_people,
    )
    _HAS_VISION = True
except ImportError:
    _HAS_VISION = False

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".bmp", ".tif", ".tiff"}
VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".3gp"}
CACHE_DIR = os.path.join(PROJECT_ROOT, "cache", "similarity")
THUMB_CACHE_DIR = os.path.join(PROJECT_ROOT, "cache", "thumbnails")
INDEX_PATH = os.path.join(CACHE_DIR, "visual_index.npz")

_POPCOUNT_LUT = np.array([bin(i).count("1") for i in range(256)], dtype=np.uint8)


def _init_worker() -> None:
    try:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
    except Exception:
        pass
    try:
        cv2.setNumThreads(0)
        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_SILENT)
    except Exception:
        pass
    try:
        import pillow_heif as _ph
        _ph.register_heif_opener()
    except ImportError:
        pass


def _hash_bits_to_uint64(ih: imagehash.ImageHash) -> int:
    bits = np.asarray(ih.hash, dtype=np.uint8).ravel()
    packed = np.packbits(bits)
    return int.from_bytes(packed.tobytes(), byteorder="big", signed=False)


def _fingerprint_from_pil(im: Image.Image) -> Optional[Tuple[int, int, np.ndarray, float]]:
    w, h = im.size
    if w <= 0 or h <= 0:
        return None
    aspect = float(w) / float(h)
    # Resize once to 64x64 before hashing + Lab grid for 10x faster processing
    thumb = im.convert("RGB").resize((64, 64), Image.Resampling.BILINEAR)

    ph = _hash_bits_to_uint64(imagehash.phash(thumb, hash_size=8))
    dh = _hash_bits_to_uint64(imagehash.dhash(thumb, hash_size=8))

    arr = np.asarray(thumb, dtype=np.uint8)
    grid = cv2.resize(arr, (4, 4), interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(grid, cv2.COLOR_RGB2LAB).astype(np.float32)
    # Center L/a/b around mid-range and weight luminance slightly less than chroma
    lab[:, :, 0] = (lab[:, :, 0] - 128.0) * 0.75
    lab[:, :, 1] = lab[:, :, 1] - 128.0
    lab[:, :, 2] = lab[:, :, 2] - 128.0
    vec = lab.reshape(-1)
    norm = float(np.linalg.norm(vec))
    if norm > 1e-6:
        vec /= norm
    return ph, dh, vec.astype(np.float32), aspect


def _anomaly_thumb_path(filepath: str, size: int, mtime_ns: int) -> str:
    ext = os.path.splitext(filepath)[1].lower()
    prefix = "frame" if ext in VIDEO_EXTS else "img"
    path_str = str(Path(filepath).resolve()).lower()
    thumb_key = hashlib.sha256(f"{prefix}_{path_str}_{size}_{mtime_ns}".encode("utf-8")).hexdigest() + ".jpg"
    return os.path.join(THUMB_CACHE_DIR, thumb_key)


def _extract_video_middle_frame(filepath: str) -> Optional[Image.Image]:
    cap = cv2.VideoCapture(filepath)
    if not cap.isOpened():
        cap.release()
        return None
    try:
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if total_frames > 2:
            cap.set(cv2.CAP_PROP_POS_FRAMES, total_frames // 2)
        ok, frame = cap.read()
        if not ok or frame is None:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = cap.read()
        if not ok or frame is None:
            return None
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        return Image.fromarray(rgb)
    finally:
        cap.release()


def _compute_fingerprint(filepath: str, size: int = 0, mtime_ns: int = 0) -> Optional[Tuple[int, int, np.ndarray, float]]:
    """Return (phash_u64, dhash_u64, lab_48_vec, aspect_ratio) for an image or video path."""
    try:
        if size == 0 and mtime_ns == 0:
            st = os.stat(filepath)
            size, mtime_ns = st.st_size, st.st_mtime_ns
        thumb_path = _anomaly_thumb_path(filepath, size, mtime_ns)
        use_thumb = os.path.isfile(thumb_path) and os.path.getsize(thumb_path) > 0
        ext = os.path.splitext(filepath)[1].lower()

        if use_thumb:
            with Image.open(thumb_path) as im:
                return _fingerprint_from_pil(im)

        if ext in VIDEO_EXTS:
            frame_im = _extract_video_middle_frame(filepath)
            if frame_im is None:
                return None
            return _fingerprint_from_pil(frame_im)

        with Image.open(filepath) as im:
            if ext in (".jpg", ".jpeg"):
                try:
                    im.draft("RGB", (128, 128))
                except Exception:
                    pass
            im = ImageOps.exif_transpose(im)
            return _fingerprint_from_pil(im)
    except Exception:
        return None


def _worker_task(item: Tuple[str, int, int]) -> Tuple[str, int, int, Optional[Tuple[int, int, np.ndarray, float]]]:
    fp, sz, mt = item
    return fp, sz, mt, _compute_fingerprint(fp, sz, mt)


def _walk_media(root_dir: str, excludes: List[str], include_videos: bool = False) -> List[Tuple[str, int, int]]:
    allowed = IMAGE_EXTS | VIDEO_EXTS if include_videos else IMAGE_EXTS
    items: List[Tuple[str, int, int]] = []
    stack = [root_dir]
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
                        ext = os.path.splitext(entry.name)[1].lower()
                        if ext in allowed:
                            st = entry.stat()
                            items.append((entry.path, st.st_size, st.st_mtime_ns))
        except OSError:
            continue
    items.sort(key=lambda x: x[0].lower())
    return items


def _is_under_root(filepath: str, root_dir: str) -> bool:
    fp_norm = os.path.normcase(os.path.abspath(filepath))
    rt_norm = os.path.normcase(os.path.abspath(root_dir)).rstrip("\\/")
    return fp_norm == rt_norm or fp_norm.startswith(rt_norm + os.sep)


def _load_cached_map() -> Dict[str, Tuple[int, int, int, int, np.ndarray, float]]:
    cached_map: Dict[str, Tuple[int, int, int, int, np.ndarray, float]] = {}
    if not os.path.isfile(INDEX_PATH):
        return cached_map
    with np.load(INDEX_PATH, allow_pickle=False) as data:
        c_paths = data["paths"]
        c_sizes = data["sizes"]
        c_mtimes = data["mtimes"]
        c_ph = data["phashes"]
        c_dh = data["dhashes"]
        c_vec = data["color_vecs"]
        c_asp = data["aspects"]
        for i in range(len(c_paths)):
            cached_map[str(c_paths[i])] = (
                int(c_sizes[i]),
                int(c_mtimes[i]),
                int(c_ph[i]),
                int(c_dh[i]),
                c_vec[i],
                float(c_asp[i]),
            )
    return cached_map


def _rows_to_index_dict(rows: List[Tuple[str, int, int, int, int, np.ndarray, float]]) -> Dict[str, np.ndarray]:
    rows.sort(key=lambda r: r[0].lower())
    return {
        "paths": np.array([r[0] for r in rows], dtype=str),
        "phashes": np.array([r[3] for r in rows], dtype=np.uint64),
        "dhashes": np.array([r[4] for r in rows], dtype=np.uint64),
        "color_vecs": np.vstack([r[5] for r in rows]).astype(np.float32),
        "aspects": np.array([r[6] for r in rows], dtype=np.float32),
    }


def load_cached_index() -> Dict[str, np.ndarray]:
    if not os.path.isfile(INDEX_PATH):
        raise FileNotFoundError(f"Visual index not found: {INDEX_PATH} (run without --cached-only first)")
    with np.load(INDEX_PATH, allow_pickle=False) as data:
        return {
            "paths": data["paths"],
            "phashes": data["phashes"],
            "dhashes": data["dhashes"],
            "color_vecs": data["color_vecs"],
            "aspects": data["aspects"],
        }


def prune_index() -> int:
    cached_map = _load_cached_map()
    if not cached_map:
        print("Visual index is empty or missing.")
        return 0
    kept = [
        (fp, v[0], v[1], v[2], v[3], v[4], v[5])
        for fp, v in cached_map.items()
        if os.path.isfile(fp)
    ]
    removed = len(cached_map) - len(kept)
    if removed > 0:
        _save_index_npz(kept)
    print(f"Pruned {removed:,} missing/moved entry(s); {len(kept):,} entry(s) remain.")
    return removed


def print_index_stats(root_dir: str) -> None:
    from collections import Counter

    if not os.path.isfile(INDEX_PATH):
        print(f"No visual index at {INDEX_PATH}")
        return
    cached_map = _load_cached_map()
    size_mb = os.path.getsize(INDEX_PATH) / (1024 * 1024)
    ext_counts: Counter[str] = Counter()
    bucket_counts: Counter[str] = Counter()
    missing = 0
    root_abs = os.path.abspath(root_dir).rstrip("\\/")
    for fp in cached_map:
        ext_counts[os.path.splitext(fp)[1].lower() or "(none)"] += 1
        if not os.path.isfile(fp):
            missing += 1
        rel = os.path.relpath(fp, root_abs) if _is_under_root(fp, root_abs) else fp
        top = rel.split(os.sep)[0] if os.sep in rel else "(root)"
        bucket_counts[top] += 1

    excludes = load_exclude_folders()
    disk_imgs = _walk_media(root_dir, excludes, include_videos=False)
    disk_vids = _walk_media(root_dir, excludes, include_videos=True)
    unindexed_imgs = sum(1 for fp, _, _ in disk_imgs if fp not in cached_map)
    unindexed_vids = sum(1 for fp, _, _ in disk_vids if fp not in cached_map and os.path.splitext(fp)[1].lower() in VIDEO_EXTS)

    print(f"Visual Index Stats -> {INDEX_PATH}")
    print(f"  File size       : {size_mb:.2f} MB")
    print(f"  Indexed entries : {len(cached_map):,} (stale/missing on disk: {missing:,})")
    print(f"  Unindexed disk  : {unindexed_imgs:,} image(s), {unindexed_vids:,} video(s) under {root_dir}")
    print("  By extension    :", ", ".join(f"{k}={v:,}" for k, v in ext_counts.most_common()))
    print("  Top buckets     :", ", ".join(f"{k}={v:,}" for k, v in bucket_counts.most_common(8)))


def _save_index_npz(rows: List[Tuple[str, int, int, int, int, np.ndarray, float]]) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    rows.sort(key=lambda r: r[0].lower())
    paths_arr = np.array([r[0] for r in rows], dtype=str)
    sizes_arr = np.array([r[1] for r in rows], dtype=np.int64)
    mtimes_arr = np.array([r[2] for r in rows], dtype=np.int64)
    ph_arr = np.array([r[3] for r in rows], dtype=np.uint64)
    dh_arr = np.array([r[4] for r in rows], dtype=np.uint64)
    vec_arr = np.vstack([r[5] for r in rows]).astype(np.float32)
    asp_arr = np.array([r[6] for r in rows], dtype=np.float32)
    tmp_path = INDEX_PATH + ".tmp.npz"
    np.savez_compressed(
        tmp_path,
        paths=paths_arr,
        sizes=sizes_arr,
        mtimes=mtimes_arr,
        phashes=ph_arr,
        dhashes=dh_arr,
        color_vecs=vec_arr,
        aspects=asp_arr,
    )
    os.replace(tmp_path, INDEX_PATH)
    return paths_arr, ph_arr, dh_arr, vec_arr, asp_arr


def build_or_update_index(
    root_dir: str,
    rebuild: bool = False,
    workers: Optional[int] = None,
    skip_uncached_heic: bool = False,
    include_videos: bool = False,
    batch_limit: Optional[int] = None,
) -> Dict[str, np.ndarray]:
    t0 = time.time()
    os.makedirs(CACHE_DIR, exist_ok=True)
    excludes = load_exclude_folders()

    cached_map: Dict[str, Tuple[int, int, int, int, np.ndarray, float]] = {}
    if not rebuild:
        try:
            cached_map = _load_cached_map()
        except Exception:
            cached_map = {}

    # Preserve entries outside root_dir so subfolder scans never wipe the full index
    preserved_outside: List[Tuple[str, int, int, int, int, np.ndarray, float]] = []
    for fp, v in cached_map.items():
        if not _is_under_root(fp, root_dir):
            preserved_outside.append((fp, v[0], v[1], v[2], v[3], v[4], v[5]))

    disk_items = _walk_media(root_dir, excludes, include_videos=include_videos)
    reused: List[Tuple[str, int, int, int, int, np.ndarray, float]] = []
    to_compute: List[Tuple[str, int, int]] = []

    for fp, sz, mt in disk_items:
        hit = cached_map.get(fp)
        if hit and hit[0] == sz and hit[1] == mt:
            reused.append((fp, sz, mt, hit[2], hit[3], hit[4], hit[5]))
        else:
            if skip_uncached_heic and os.path.splitext(fp)[1].lower() in (".heic", ".heif"):
                if not os.path.isfile(_anomaly_thumb_path(fp, sz, mt)):
                    continue
            to_compute.append((fp, sz, mt))

    if batch_limit is not None and batch_limit > 0 and len(to_compute) > batch_limit:
        print(f"Batch limit active: indexing {batch_limit:,} of {len(to_compute):,} pending file(s)...", flush=True)
        to_compute = to_compute[:batch_limit]

    computed: List[Tuple[str, int, int, int, int, np.ndarray, float]] = []
    base_rows = preserved_outside + reused
    if to_compute:
        n_workers = workers or min(8, max(2, os.cpu_count() or 4))
        total_to_compute = len(to_compute)
        print(f"Indexing {total_to_compute:,} new/changed media file(s) using {n_workers} workers ({len(base_rows):,} cached)...", flush=True)
        try:
            from rich.progress import (
                BarColumn,
                MofNCompleteColumn,
                Progress,
                SpinnerColumn,
                TaskProgressColumn,
                TextColumn,
                TimeElapsedColumn,
                TimeRemainingColumn,
            )
            use_rich = True
        except ImportError:
            use_rich = False

        chunksize = 1 if include_videos else 4
        checkpoint_every = 500
        t_compute0 = time.time()
        ctx = multiprocessing.get_context("spawn")
        pool = ctx.Pool(processes=n_workers, initializer=_init_worker)
        interrupted = False
        try:
            mapped = pool.imap_unordered(_worker_task, to_compute, chunksize=chunksize)
            if use_rich:
                with Progress(
                    SpinnerColumn(),
                    TextColumn("[bold cyan]{task.description}"),
                    BarColumn(bar_width=36),
                    TaskProgressColumn(),
                    MofNCompleteColumn(),
                    TextColumn("• [green]{task.fields[rate]}"),
                    TimeElapsedColumn(),
                    TextColumn("ETA"),
                    TimeRemainingColumn(),
                    transient=False,
                ) as progress:
                    task_id = progress.add_task("Indexing", total=total_to_compute, rate="0.0/s")
                    for idx, (fp, sz, mt, res) in enumerate(mapped, 1):
                        if res is not None:
                            ph, dh, vec, asp = res
                            computed.append((fp, sz, mt, ph, dh, vec, asp))
                        elapsed = max(0.001, time.time() - t_compute0)
                        progress.update(task_id, advance=1, rate=f"{idx / elapsed:.1f}/s")
                        if idx % checkpoint_every == 0 and idx < total_to_compute:
                            progress.console.print(f"  [dim]Checkpoint: {idx:,}/{total_to_compute:,} ({elapsed:.1f}s) — saving visual index...[/]")
                            _save_index_npz(list(base_rows) + list(computed))
            else:
                for idx, (fp, sz, mt, res) in enumerate(mapped, 1):
                    if res is not None:
                        ph, dh, vec, asp = res
                        computed.append((fp, sz, mt, ph, dh, vec, asp))
                    if idx % 50 == 0 or idx == total_to_compute:
                        elapsed = max(0.001, time.time() - t_compute0)
                        print(f"\r  Indexing {idx:,}/{total_to_compute:,} ({idx * 100 // total_to_compute}%, {idx / elapsed:.1f}/s)", end="", flush=True)
                    if idx % checkpoint_every == 0 and idx < total_to_compute:
                        print(f"\n  Saving checkpoint ({idx:,}/{total_to_compute:,})...", flush=True)
                        _save_index_npz(list(base_rows) + list(computed))
                print("", flush=True)
            pool.close()
            pool.join()
        except KeyboardInterrupt:
            interrupted = True
            pool.terminate()
            pool.join()
            print(f"\nInterrupted (Ctrl+C). Saving {len(computed):,} newly indexed entries...", flush=True)
            if computed:
                _save_index_npz(list(base_rows) + list(computed))
                print(f"Saved partial visual index ({len(base_rows) + len(computed):,} total entries) -> {INDEX_PATH}", flush=True)
            sys.exit(130)
        finally:
            if not interrupted:
                try:
                    pool.close()
                    pool.join()
                except Exception:
                    pass
    else:
        print(f"Visual index up to date ({len(base_rows):,} media file(s) cached).", flush=True)

    all_rows = base_rows + computed
    if not all_rows:
        raise RuntimeError(f"No readable media found under {root_dir}")

    if to_compute or rebuild or not os.path.isfile(INDEX_PATH) or len(all_rows) != len(cached_map):
        paths_arr, ph_arr, dh_arr, vec_arr, asp_arr = _save_index_npz(all_rows)
        print(f"Saved visual index ({len(all_rows):,} entries) in {time.time() - t0:.1f}s -> {INDEX_PATH}", flush=True)
        return {
            "paths": paths_arr,
            "phashes": ph_arr,
            "dhashes": dh_arr,
            "color_vecs": vec_arr,
            "aspects": asp_arr,
        }
    return _rows_to_index_dict(all_rows)


def _hamming_sim(hashes_u64: np.ndarray, query_u64: int) -> np.ndarray:
    q_bytes = np.frombuffer(int(query_u64).to_bytes(8, "big"), dtype=np.uint8)
    h_bytes = hashes_u64.view(">u8").view(np.uint8).reshape(-1, 8)
    dist = _POPCOUNT_LUT[np.bitwise_xor(h_bytes, q_bytes)].sum(axis=1)
    return 1.0 - (dist.astype(np.float32) / 64.0)


def _load_scan_metadata() -> Dict[str, Tuple[str, str]]:
    """Return {normcase(filepath): (date_str, status)} from latest Scan Report - Full Library.csv."""
    meta: Dict[str, Tuple[str, str]] = {}
    csv_path = get_latest_report("scan full")
    if not csv_path or not os.path.isfile(csv_path):
        return meta
    try:
        with open(csv_path, "r", encoding="utf-8", errors="replace") as f:
            for row in csv.DictReader(f):
                fp = row.get("filepath", "")
                if fp:
                    dt = (
                        row.get("DateTimeOriginal")
                        or row.get("CreateDate")
                        or row.get("MediaCreateDate")
                        or row.get("GPSDateStamp")
                        or ""
                    )
                    meta[os.path.normcase(fp)] = (dt, row.get("status", ""))
    except Exception:
        pass
    return meta


def _parse_weights(spec: Optional[str]) -> Optional[Tuple[float, float, float]]:
    if not spec:
        return None
    weights = {"scene": 0.0, "phash": 0.0, "dhash": 0.0}
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            raise ValueError(f"Invalid weight token '{part}'; expected key=val (scene, phash, dhash)")
        k, v = part.split("=", 1)
        k = k.strip().lower()
        if k not in weights:
            raise ValueError(f"Unknown weight key '{k}'; choose from scene, phash, dhash")
        val = float(v.strip())
        if val < 0:
            raise ValueError(f"Weight '{k}' must be >= 0")
        weights[k] = val
    total = weights["scene"] + weights["phash"] + weights["dhash"]
    if total <= 0:
        raise ValueError("At least one weight must be > 0")
    return weights["scene"] / total, weights["phash"] / total, weights["dhash"] / total


def _parse_date_range(spec: Optional[str]) -> Optional[Tuple[str, str]]:
    if not spec:
        return None
    if ":" not in spec:
        return spec.strip(), spec.strip()
    start, end = spec.split(":", 1)
    return (start.strip() or "0000-00-00"), (end.strip() or "9999-12-31")


def _build_candidate_mask(
    paths: np.ndarray,
    scan_meta: Dict[str, Tuple[str, str]],
    scope: Optional[str] = None,
    exclude_folders: Optional[List[str]] = None,
    exts: Optional[List[str]] = None,
    status_filter: Optional[str] = None,
    date_range: Optional[Tuple[str, str]] = None,
    exclude_path: Optional[str] = None,
) -> np.ndarray:
    mask = np.ones(len(paths), dtype=bool)

    if scope:
        scope_abs = os.path.normcase(resolve_library_path(scope)).rstrip("\\/")
        mask &= np.array(
            [os.path.normcase(str(p)).startswith(scope_abs + os.sep) or os.path.normcase(str(p)) == scope_abs for p in paths],
            dtype=bool,
        )

    if exclude_folders:
        ex_lowers = [e.strip().lower().replace("/", "\\") for e in exclude_folders if e.strip()]
        if ex_lowers:
            mask &= np.array(
                [not any(ex in str(p).lower() for ex in ex_lowers) for p in paths],
                dtype=bool,
            )

    if exts:
        ext_set = {("." + e.strip().lower().lstrip(".")) for e in exts if e.strip()}
        if ext_set:
            mask &= np.array([os.path.splitext(str(p))[1].lower() in ext_set for p in paths], dtype=bool)

    if status_filter or date_range:
        for i in np.nonzero(mask)[0]:
            dt, st = scan_meta.get(os.path.normcase(str(paths[i])), ("", ""))
            if status_filter and st != status_filter:
                mask[i] = False
                continue
            if date_range:
                d10 = dt[:10].replace(":", "-")
                if len(d10) != 10 or not (date_range[0] <= d10 <= date_range[1]):
                    mask[i] = False

    if exclude_path:
        target_norm = os.path.normcase(os.path.abspath(exclude_path))
        mask &= np.array([os.path.normcase(str(p)) != target_norm for p in paths], dtype=bool)

    return mask


def _luma_sim(color_vecs: np.ndarray, q_vec: np.ndarray) -> np.ndarray:
    """Cosine similarity on the 16 CIE Lab L* channels for grayscale/filter tolerance."""
    l_mat = color_vecs[:, 0::3].astype(np.float32)
    l_norms = np.linalg.norm(l_mat, axis=1, keepdims=True)
    l_mat = np.divide(l_mat, np.maximum(l_norms, 1e-6))
    q_l = q_vec[0::3].astype(np.float32)
    q_norm = float(np.linalg.norm(q_l))
    if q_norm > 1e-6:
        q_l = q_l / q_norm
    return np.clip(l_mat @ q_l, 0.0, 1.0)


def _load_gray_for_orb(filepath: str, max_side: int = 480) -> Optional[np.ndarray]:
    try:
        ext = os.path.splitext(filepath)[1].lower()
        st = os.stat(filepath)
        thumb_path = _anomaly_thumb_path(filepath, st.st_size, st.st_mtime_ns)
        if os.path.isfile(thumb_path) and os.path.getsize(thumb_path) > 0:
            img = cv2.imread(thumb_path, cv2.IMREAD_GRAYSCALE)
            if img is not None:
                return img
        if ext in VIDEO_EXTS:
            pil_im = _extract_video_middle_frame(filepath)
            if pil_im is None:
                return None
            pil_im.thumbnail((max_side, max_side), Image.Resampling.BILINEAR)
            return np.asarray(pil_im.convert("L"), dtype=np.uint8)
        with Image.open(filepath) as im:
            if ext in (".jpg", ".jpeg"):
                try:
                    im.draft("L", (max_side, max_side))
                except Exception:
                    pass
            im = ImageOps.exif_transpose(im).convert("L")
            im.thumbnail((max_side, max_side), Image.Resampling.BILINEAR)
            return np.asarray(im, dtype=np.uint8)
    except Exception:
        return None


def _orb_similarity(orb, bf, q_kp, q_des, cand_path: str) -> float:
    if q_des is None or len(q_kp) < 8:
        return 0.0
    c_gray = _load_gray_for_orb(cand_path)
    if c_gray is None:
        return 0.0
    c_kp, c_des = orb.detectAndCompute(c_gray, None)
    if c_des is None or len(c_kp) < 8:
        return 0.0
    raw_matches = bf.knnMatch(q_des, c_des, k=2)
    good = [pair[0] for pair in raw_matches if len(pair) == 2 and pair[0].distance < 0.75 * pair[1].distance]
    if len(good) < 4:
        return len(good) / 40.0
    inliers = len(good)
    if len(good) >= 8:
        src_pts = np.float32([q_kp[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
        dst_pts = np.float32([c_kp[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
        _, mask = cv2.findHomography(src_pts, dst_pts, cv2.RANSAC, 5.0)
        if mask is not None:
            inliers = int(mask.ravel().sum())
    denom = max(12.0, 0.22 * float(min(len(q_kp), len(c_kp))))
    return float(min(1.0, inliers / denom))


def _load_face_context(
    target_path: Optional[str] = None,
    allow_live_extract: bool = False,
) -> Optional[Dict[str, object]]:
    """
    Load cached face_index.npz + people.json for <5ms face-aware search & annotation.
    Returns None gracefully if vision cache is absent.
    """
    if not _HAS_VISION:
        return None
    try:
        idx = load_face_index_npz()
        _, ids, names, centroids = load_people_registry()
    except FileNotFoundError:
        return None

    id_to_name = dict(zip(ids, names))
    fps = idx["filepaths"]
    pids = idx["person_ids"]
    embs = idx["embeddings"]

    fp_to_pids: Dict[str, set[str]] = {}
    fp_to_embs: Dict[str, List[np.ndarray]] = {}
    for i in range(len(fps)):
        fp_norm = os.path.normcase(os.path.normpath(str(fps[i])))
        pid = str(pids[i])
        if pid:
            fp_to_pids.setdefault(fp_norm, set()).add(pid)
        fp_to_embs.setdefault(fp_norm, []).append(embs[i])

    fp_to_mat: Dict[str, np.ndarray] = {
        k: np.vstack(v).astype(np.float32) for k, v in fp_to_embs.items()
    }

    target_mat: Optional[np.ndarray] = None
    target_pids: set[str] = set()
    if target_path:
        t_norm = os.path.normcase(os.path.normpath(target_path))
        if t_norm in fp_to_mat:
            target_mat = fp_to_mat[t_norm]
            target_pids = fp_to_pids.get(t_norm, set())
        elif allow_live_extract and os.path.isfile(target_path):
            try:
                from face_indexer import _init_insightface, _read_bgr_image
                bgr = _read_bgr_image(target_path)
                if bgr is not None:
                    app = _init_insightface()
                    detected = app.get(bgr)
                    if detected:
                        t_embs = np.vstack([f.normed_embedding.astype(np.float32) for f in detected])
                        assigned, _ = match_embeddings_to_people(
                            t_embs, ids, centroids, threshold=DEFAULT_MATCH_THRESHOLD
                        )
                        target_mat = t_embs
                        target_pids = {p for p in assigned if p}
            except Exception:
                pass

    return {
        "ids": ids,
        "names": names,
        "id_to_name": id_to_name,
        "fp_to_pids": fp_to_pids,
        "fp_to_mat": fp_to_mat,
        "target_mat": target_mat,
        "target_pids": target_pids,
    }


def _resolve_filter_pids(people_arg: Optional[str], face_ctx: Optional[Dict[str, object]]) -> Optional[set[str]]:
    if not people_arg:
        return None
    if not face_ctx:
        raise RuntimeError("Face index (cache/vision/face_index.npz) is required for --people filtering.")
    ids: List[str] = face_ctx["ids"]  # type: ignore[assignment]
    names: List[str] = face_ctx["names"]  # type: ignore[assignment]
    id_set = set(ids)
    exact_map: Dict[str, List[str]] = {}
    for pid, n in zip(ids, names):
        exact_map.setdefault(n.strip().lower(), []).append(pid)

    resolved: set[str] = set()
    for raw_q in people_arg.split(","):
        qs = raw_q.strip()
        if not qs:
            continue
        ql = qs.lower()
        if qs in id_set:
            resolved.add(qs)
        elif ql in exact_map:
            resolved.update(exact_map[ql])
        else:
            partial = [pid for pid, n in zip(ids, names) if ql in n.lower()]
            if not partial:
                raise ValueError(f"Person not found in people.json: '{qs}'")
            resolved.update(partial)
    return resolved


def _pair_face_similarity(
    q_mat: Optional[np.ndarray],
    q_pids: set[str],
    c_mat: Optional[np.ndarray],
    c_pids: set[str],
) -> float:
    """Compute [0, 1] facial similarity between query and candidate photo faces."""
    if q_mat is None or c_mat is None or len(q_mat) == 0 or len(c_mat) == 0:
        return 0.0
    sims = np.clip(q_mat @ c_mat.T, 0.0, 1.0)
    # Average of each query face's best match in candidate (capped cleanly)
    best_per_q = sims.max(axis=1)
    emb_sim = float(best_per_q.mean())
    if q_pids and c_pids:
        shared = len(q_pids & c_pids)
        if shared > 0:
            cast_bonus = 0.15 * (shared / max(len(q_pids), len(c_pids)))
            return float(min(1.0, emb_sim + cast_bonus))
    return emb_sim


def _format_people_names(fp: str, face_ctx: Optional[Dict[str, object]]) -> str:
    if not face_ctx:
        return ""
    fp_norm = os.path.normcase(os.path.normpath(fp))
    pids = face_ctx["fp_to_pids"].get(fp_norm, set())  # type: ignore[union-attr]
    if not pids:
        return ""
    id_to_name: Dict[str, str] = face_ctx["id_to_name"]  # type: ignore[assignment]
    return ", ".join(sorted(id_to_name.get(p, p) for p in pids))


def _apply_people_mask(
    paths: np.ndarray,
    mask: np.ndarray,
    filter_pids: Optional[set[str]],
    require_all_people: bool,
    face_ctx: Optional[Dict[str, object]],
) -> np.ndarray:
    if not filter_pids or not face_ctx:
        return mask
    fp_to_pids: Dict[str, set[str]] = face_ctx["fp_to_pids"]  # type: ignore[assignment]
    for i in np.nonzero(mask)[0]:
        fp_norm = os.path.normcase(os.path.normpath(str(paths[i])))
        present = fp_to_pids.get(fp_norm, set())
        if require_all_people:
            if not filter_pids.issubset(present):
                mask[i] = False
        else:
            if not (present & filter_pids):
                mask[i] = False
    return mask


def search_similar(
    index: Dict[str, np.ndarray],
    target_path: str,
    mode: str = "hybrid",
    top_k: int = 15,
    scope: Optional[str] = None,
    ignore_color: bool = False,
    ignore_aspect: bool = False,
    rerank: bool = False,
    rerank_top: int = 50,
    custom_weights: Optional[Tuple[float, float, float]] = None,
    min_score: float = 0.0,
    exclude_folders: Optional[List[str]] = None,
    exts: Optional[List[str]] = None,
    status_filter: Optional[str] = None,
    date_range: Optional[Tuple[str, str]] = None,
    scan_meta: Optional[Dict[str, Tuple[str, str]]] = None,
    face_ctx: Optional[Dict[str, object]] = None,
    with_faces: bool = False,
    filter_pids: Optional[set[str]] = None,
    require_all_people: bool = False,
) -> List[Tuple[float, float, float, Optional[float], Optional[float], str]]:
    fp_res = _compute_fingerprint(target_path)
    if fp_res is None:
        raise RuntimeError(f"Could not decode target image: {target_path}")
    q_ph, q_dh, q_vec, q_asp = fp_res

    paths = index["paths"]
    meta = scan_meta if scan_meta is not None else _load_scan_metadata()
    mask = _build_candidate_mask(
        paths,
        meta,
        scope=scope,
        exclude_folders=exclude_folders,
        exts=exts,
        status_filter=status_filter,
        date_range=date_range,
        exclude_path=target_path,
    )
    mask = _apply_people_mask(paths, mask, filter_pids, require_all_people, face_ctx)
    idx_candidates = np.nonzero(mask)[0]
    if len(idx_candidates) == 0:
        return []

    ph_sim = _hamming_sim(index["phashes"][idx_candidates], q_ph)
    dh_sim = _hamming_sim(index["dhashes"][idx_candidates], q_dh)
    if ignore_color:
        scene_sim = _luma_sim(index["color_vecs"][idx_candidates], q_vec)
    else:
        scene_sim = np.clip(index["color_vecs"][idx_candidates] @ q_vec, 0.0, 1.0)
    struct_sim = 0.5 * ph_sim + 0.5 * dh_sim

    if ignore_aspect:
        asp_penalty = np.ones(len(idx_candidates), dtype=np.float32)
    else:
        asp_ratio = np.maximum(index["aspects"][idx_candidates], 1e-4) / max(q_asp, 1e-4)
        asp_penalty = np.where((asp_ratio < 0.72) | (asp_ratio > 1.38), 0.90, 1.0).astype(np.float32)

    if custom_weights is not None:
        w_scene, w_ph, w_dh = custom_weights
        scores = (w_scene * scene_sim + w_ph * ph_sim + w_dh * dh_sim) * asp_penalty
    elif mode == "dupe":
        scores = (0.55 * dh_sim + 0.35 * ph_sim + 0.10 * scene_sim) * (
            1.0 if ignore_aspect else np.where((asp_penalty < 1.0), 0.95, 1.0).astype(np.float32)
        )
    elif mode == "sequence":
        scores = (0.65 * scene_sim + 0.20 * ph_sim + 0.15 * dh_sim) * asp_penalty
    elif mode == "faces":
        if not face_ctx or face_ctx.get("target_mat") is None:
            raise RuntimeError("Target image has no detected/indexed faces for --mode faces.")
        q_mat = face_ctx["target_mat"]
        q_pids = face_ctx["target_pids"]
        fp_to_mat: Dict[str, np.ndarray] = face_ctx["fp_to_mat"]  # type: ignore[assignment]
        fp_to_pids: Dict[str, set[str]] = face_ctx["fp_to_pids"]  # type: ignore[assignment]
        min_ratio = max(0.0, min(1.0, min_score / 100.0))
        face_results: List[Tuple[float, float, float, Optional[float], Optional[float], str]] = []
        for loc, gi in enumerate(idx_candidates.tolist()):
            cand_path = str(paths[gi])
            c_norm = os.path.normcase(os.path.normpath(cand_path))
            c_mat = fp_to_mat.get(c_norm)
            if c_mat is None:
                continue
            f_sim = _pair_face_similarity(q_mat, q_pids, c_mat, fp_to_pids.get(c_norm, set()))  # type: ignore[arg-type]
            blended = 0.85 * f_sim + 0.15 * float(scene_sim[loc])
            if blended >= min_ratio:
                face_results.append((blended, float(scene_sim[loc]), float(struct_sim[loc]), None, f_sim, cand_path))
        face_results.sort(key=lambda x: -x[0])
        return face_results[:top_k]
    else:
        scores = (0.45 * scene_sim + 0.30 * ph_sim + 0.25 * dh_sim) * asp_penalty

    use_face_rerank = bool(with_faces and face_ctx and face_ctx.get("target_mat") is not None)
    pool_size = max(top_k, rerank_top, 120 if use_face_rerank else top_k)
    pool_k = min(pool_size if (rerank or use_face_rerank) else top_k, len(scores))
    top_local = np.argpartition(-scores, pool_k - 1)[:pool_k]
    top_local = top_local[np.argsort(-scores[top_local])]
    min_ratio = max(0.0, min(1.0, min_score / 100.0))

    if not rerank and not use_face_rerank:
        results: List[Tuple[float, float, float, Optional[float], Optional[float], str]] = []
        for loc in top_local[:top_k]:
            sc = float(scores[loc])
            if sc < min_ratio:
                continue
            gi = int(idx_candidates[loc])
            cand_path = str(paths[gi])
            f_sim = None
            if face_ctx and face_ctx.get("target_mat") is not None:
                c_norm = os.path.normcase(os.path.normpath(cand_path))
                c_mat = face_ctx["fp_to_mat"].get(c_norm)  # type: ignore[union-attr]
                if c_mat is not None:
                    f_sim = _pair_face_similarity(face_ctx["target_mat"], face_ctx["target_pids"], c_mat, face_ctx["fp_to_pids"].get(c_norm, set()))  # type: ignore[arg-type, union-attr]
            results.append((sc, float(scene_sim[loc]), float(struct_sim[loc]), None, f_sim, cand_path))
        return results

    q_kp, q_des, orb, bf = [], None, None, None
    if rerank:
        q_gray = _load_gray_for_orb(target_path)
        orb = cv2.ORB_create(nfeatures=400)
        bf = cv2.BFMatcher(cv2.NORM_HAMMING)
        q_kp, q_des = orb.detectAndCompute(q_gray, None) if q_gray is not None else ([], None)

    reranked: List[Tuple[float, float, float, Optional[float], Optional[float], str]] = []
    for loc in top_local:
        gi = int(idx_candidates[loc])
        cand_path = str(paths[gi])
        coarse_s = float(scores[loc])
        orb_s = _orb_similarity(orb, bf, q_kp, q_des, cand_path) if rerank else None
        blended = (0.55 * coarse_s + 0.45 * orb_s) if orb_s is not None else coarse_s

        f_sim = None
        if face_ctx and face_ctx.get("target_mat") is not None:
            c_norm = os.path.normcase(os.path.normpath(cand_path))
            c_mat = face_ctx["fp_to_mat"].get(c_norm)  # type: ignore[union-attr]
            if c_mat is not None:
                f_sim = _pair_face_similarity(
                    face_ctx["target_mat"],  # type: ignore[arg-type]
                    face_ctx["target_pids"],  # type: ignore[arg-type]
                    c_mat,
                    face_ctx["fp_to_pids"].get(c_norm, set()),  # type: ignore[union-attr]
                )
                if use_face_rerank:
                    blended = 0.65 * blended + 0.35 * f_sim

        if blended >= min_ratio:
            reranked.append((blended, float(scene_sim[loc]), float(struct_sim[loc]), orb_s, f_sim, cand_path))

    reranked.sort(key=lambda x: -x[0])
    return reranked[:top_k]


def find_duplicate_clusters(
    index: Dict[str, np.ndarray],
    scan_meta: Dict[str, Tuple[str, str]],
    threshold: float = 92.0,
    scope: Optional[str] = None,
    exclude_folders: Optional[List[str]] = None,
    exts: Optional[List[str]] = None,
    cross_folder_only: bool = False,
    custom_weights: Optional[Tuple[float, float, float]] = None,
    max_clusters: int = 50,
) -> List[List[Tuple[str, str, float]]]:
    """Vectorized all-pairs near-duplicate clustering across the cached index."""
    paths = index["paths"]
    mask = _build_candidate_mask(
        paths, scan_meta, scope=scope, exclude_folders=exclude_folders, exts=exts
    )
    cand_idx = np.nonzero(mask)[0]
    n = len(cand_idx)
    if n < 2:
        return []

    sub_paths = [str(paths[i]) for i in cand_idx]
    sub_folders = [os.path.normcase(os.path.dirname(p)) for p in sub_paths]
    ph_bytes = index["phashes"][cand_idx].view(">u8").view(np.uint8).reshape(n, 8)
    dh_bytes = index["dhashes"][cand_idx].view(">u8").view(np.uint8).reshape(n, 8)
    vecs = index["color_vecs"][cand_idx]
    w_scene, w_ph, w_dh = custom_weights if custom_weights else (0.15, 0.35, 0.50)
    thresh = max(0.0, min(1.0, threshold / 100.0))

    parent = list(range(n))
    best_pair_score: Dict[Tuple[int, int], float] = {}

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _union(a: int, b: int) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            parent[rb] = ra

    batch = 256
    for i0 in range(0, n, batch):
        i1 = min(n, i0 + batch)
        b_len = i1 - i0
        # Compare rows [i0:i1] against [i0:n] (upper triangle)
        ph_dist = _POPCOUNT_LUT[np.bitwise_xor(ph_bytes[i0:i1, None, :], ph_bytes[None, i0:n, :])].sum(axis=2)
        dh_dist = _POPCOUNT_LUT[np.bitwise_xor(dh_bytes[i0:i1, None, :], dh_bytes[None, i0:n, :])].sum(axis=2)
        ph_sim = 1.0 - ph_dist.astype(np.float32) / 64.0
        dh_sim = 1.0 - dh_dist.astype(np.float32) / 64.0
        sc_sim = np.clip(vecs[i0:i1] @ vecs[i0:n].T, 0.0, 1.0)
        total = w_scene * sc_sim + w_ph * ph_sim + w_dh * dh_sim

        # Mask lower triangle + self
        for r in range(b_len):
            total[r, : r + 1] = 0.0

        hits_r, hits_c = np.nonzero(total >= thresh)
        for r, c in zip(hits_r.tolist(), hits_c.tolist()):
            gi = i0 + r
            gj = i0 + c
            if cross_folder_only and sub_folders[gi] == sub_folders[gj]:
                continue
            _union(gi, gj)
            best_pair_score[(gi, gj)] = float(total[r, c])

    groups: Dict[int, List[int]] = {}
    for idx_i in range(n):
        root_i = _find(idx_i)
        groups.setdefault(root_i, []).append(idx_i)

    clusters: List[List[Tuple[str, str, float]]] = []
    for members in groups.values():
        if len(members) < 2:
            continue
        cluster_rows: List[Tuple[str, str, float]] = []
        for m in members:
            fp = sub_paths[m]
            dt = scan_meta.get(os.path.normcase(fp), ("", ""))[0]
            max_s = max(
                [best_pair_score.get((min(m, o), max(m, o)), thresh) for o in members if o != m],
                default=thresh,
            )
            cluster_rows.append((fp, dt, max_s))
        cluster_rows.sort(key=lambda x: (-x[2], x[0]))
        clusters.append(cluster_rows)

    clusters.sort(key=lambda cl: (-max(x[2] for x in cl), -len(cl)))
    return clusters[:max_clusters]


def match_folder_to_library(
    index: Dict[str, np.ndarray],
    folder: str,
    scan_meta: Dict[str, Tuple[str, str]],
    mode: str = "sequence",
    min_score: float = 70.0,
    status_only: Optional[str] = None,
    rerank: bool = False,
    ignore_color: bool = False,
    ignore_aspect: bool = False,
    custom_weights: Optional[Tuple[float, float, float]] = None,
    face_ctx: Optional[Dict[str, object]] = None,
    with_faces: bool = False,
    filter_pids: Optional[set[str]] = None,
    require_all_people: bool = False,
) -> List[Dict[str, object]]:
    """Query every image in `folder` against the rest of the indexed library."""
    folder_abs = resolve_library_path(folder)
    if not os.path.isdir(folder_abs):
        raise FileNotFoundError(f"Folder not found: {folder_abs}")

    folder_norm = os.path.normcase(folder_abs).rstrip("\\/")
    targets: List[str] = []
    for p in index["paths"]:
        ps = str(p)
        pn = os.path.normcase(ps)
        if pn.startswith(folder_norm + os.sep):
            if status_only:
                _, st = scan_meta.get(pn, ("", ""))
                if st != status_only:
                    continue
            targets.append(ps)

    results: List[Dict[str, object]] = []
    for idx_t, t_path in enumerate(targets, 1):
        t_ctx = face_ctx
        if with_faces and face_ctx is not None:
            t_norm = os.path.normcase(os.path.normpath(t_path))
            t_mat = face_ctx["fp_to_mat"].get(t_norm)  # type: ignore[union-attr]
            t_pids = face_ctx["fp_to_pids"].get(t_norm, set())  # type: ignore[union-attr]
            t_ctx = dict(face_ctx, target_mat=t_mat, target_pids=t_pids)
        matches = search_similar(
            index,
            t_path,
            mode=mode,
            top_k=3,
            exclude_folders=[folder_abs],
            ignore_color=ignore_color,
            ignore_aspect=ignore_aspect,
            rerank=rerank,
            rerank_top=25,
            custom_weights=custom_weights,
            min_score=min_score,
            status_filter="has_date",
            scan_meta=scan_meta,
            face_ctx=t_ctx,
            with_faces=with_faces,
            filter_pids=filter_pids,
            require_all_people=require_all_people,
        )
        top_score, _, _, orb_s, face_s, best_fp = matches[0] if matches else (0.0, 0.0, 0.0, None, None, "")
        best_dt = scan_meta.get(os.path.normcase(best_fp), ("", ""))[0] if best_fp else ""
        results.append({
            "source": t_path,
            "best_score_pct": round(top_score * 100, 1),
            "orb_pct": round(orb_s * 100, 1) if orb_s is not None else None,
            "face_pct": round(face_s * 100, 1) if face_s is not None else None,
            "people": _format_people_names(t_path, face_ctx),
            "suggested_folder": os.path.dirname(best_fp) if best_fp else "",
            "anchor_file": best_fp,
            "anchor_date": best_dt,
        })
        if idx_t % 25 == 0:
            print(f"  matched {idx_t}/{len(targets)} items...", flush=True)
    results.sort(key=lambda r: -float(r["best_score_pct"]))
    return results


def _export_structured(json_path: Optional[str], csv_path: Optional[str], rows: List[Dict[str, object]]) -> None:
    if json_path:
        os.makedirs(os.path.dirname(os.path.abspath(json_path)), exist_ok=True)
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(rows, f, indent=2, ensure_ascii=False)
        print(f"JSON exported -> {json_path}")
    if csv_path:
        os.makedirs(os.path.dirname(os.path.abspath(csv_path)), exist_ok=True)
        fieldnames = list(rows[0].keys()) if rows else []
        with open(csv_path, "w", encoding="utf-8", newline="") as f:
            if fieldnames:
                w = csv.DictWriter(f, fieldnames=fieldnames)
                w.writeheader()
                w.writerows(rows)
        print(f"CSV exported  -> {csv_path}")


def export_contact_sheet(
    target_path: str,
    matches: List[Tuple[float, float, float, Optional[float], Optional[float], str]],
    scan_meta: Dict[str, Tuple[str, str]],
    out_path: str,
    face_ctx: Optional[Dict[str, object]] = None,
) -> str:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    items = [("QUERY", 1.0, target_path)] + [
        (f"#{i}", score, fp) for i, (score, _, _, _, _, fp) in enumerate(matches, 1)
    ]

    cols = 4
    rows_n = math.ceil(len(items) / cols)
    cell_w, cell_h, label_h, pad = 340, 340, 62, 12
    canvas = Image.new("RGB", (cols * cell_w + (cols + 1) * pad, rows_n * (cell_h + label_h) + (rows_n + 1) * pad), (18, 18, 22))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()

    for idx, (tag, score, fp) in enumerate(items):
        r, c = divmod(idx, cols)
        x0 = pad + c * (cell_w + pad)
        y0 = pad + r * (cell_h + label_h + pad)
        try:
            ext = os.path.splitext(fp)[1].lower()
            if ext in VIDEO_EXTS:
                st = os.stat(fp)
                t_path = _anomaly_thumb_path(fp, st.st_size, st.st_mtime_ns)
                im = Image.open(t_path) if os.path.isfile(t_path) else _extract_video_middle_frame(fp)
                if im is None:
                    raise RuntimeError("No video frame")
            else:
                im = Image.open(fp)
            with im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((cell_w, cell_h), Image.Resampling.LANCZOS)
                ox = x0 + (cell_w - im.width) // 2
                oy = y0 + (cell_h - im.height) // 2
                canvas.paste(im, (ox, oy))
        except Exception:
            draw.rectangle([x0, y0, x0 + cell_w, y0 + cell_h], outline=(180, 60, 60), width=2)

        if tag == "QUERY":
            draw.rectangle([x0, y0, x0 + cell_w, y0 + cell_h], outline=(56, 189, 248), width=3)

        p = Path(fp)
        dt_val, st_val = scan_meta.get(os.path.normcase(fp), ("", ""))
        dt = dt_val or st_val
        p_names = _format_people_names(fp, face_ctx)
        line1 = f"{tag} ({score*100:.1f}%): {p.name[:34]}"
        line2 = f"{p.parent.name[:24]} | {dt[:19]}"
        draw.text((x0 + 4, y0 + cell_h + 4), line1, fill=(244, 244, 245), font=font)
        draw.text((x0 + 4, y0 + cell_h + 20), line2, fill=(161, 161, 170), font=font)
        if p_names:
            draw.text((x0 + 4, y0 + cell_h + 36), f"[{p_names[:38]}]", fill=(56, 189, 248), font=font)

    canvas.save(out_path, "JPEG", quality=88)
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Blind perceptual visual similarity search engine.")
    parser.add_argument("target", nargs="?", default=None, help="Target image path to query")
    parser.add_argument("--root", default=os.path.join(LIBRARY_ROOT, "Personal"), help="Root directory to index")
    parser.add_argument("--scope", default=None, help="Optional subfolder scope to restrict search results")
    parser.add_argument("--mode", choices=("hybrid", "sequence", "dupe", "faces"), default="hybrid", help="Similarity weighting mode")
    parser.add_argument("--top", type=int, default=15, help="Number of top matches to return")
    parser.add_argument("--sheet", action="store_true", help="Export labeled contact sheet to exports/")
    parser.add_argument("--rebuild", action="store_true", help="Force full index rebuild")
    parser.add_argument("--index-only", action="store_true", help="Only build/update the visual index cache")
    parser.add_argument("--workers", type=int, default=None, help="Worker processes for indexing")
    parser.add_argument("--no-heic", action="store_true", help="Skip uncached HEIC/HEIF files for fast sweep")
    parser.add_argument("--include-videos", action="store_true", help="Also index video keyframes (.mp4/.mov/.m4v/.3gp)")
    parser.add_argument("--batch-limit", type=int, default=None, help="Cap new files hashed per run (for gradual HEIC/video fill)")
    parser.add_argument("--cached-only", action="store_true", help="Search existing visual_index.npz immediately without disk walk")
    parser.add_argument("--prune", action="store_true", help="Remove missing/moved paths from visual_index.npz without re-hashing")
    parser.add_argument("--stats", action="store_true", help="Print visual_index.npz coverage and breakdown")
    parser.add_argument("--rerank", action="store_true", help="Rerank top coarse matches with OpenCV ORB geometric keypoint matching")
    parser.add_argument("--rerank-top", type=int, default=50, help="Candidate pool size for ORB reranking (default: 50)")
    parser.add_argument("--ignore-color", "--grayscale", dest="ignore_color", action="store_true", help="Match by luminance structure only (B&W / color-filter tolerant)")
    parser.add_argument("--ignore-aspect", action="store_true", help="Disable aspect-ratio penalty (helps catch heavy crops/rotations)")
    parser.add_argument("--weights", default=None, help="Custom weights e.g. scene=0.6,phash=0.25,dhash=0.15")
    parser.add_argument("--min-score", type=float, default=0.0, help="Minimum similarity percentage (0-100)")
    parser.add_argument("--exclude-folder", action="append", default=None, help="Exclude paths containing folder/substring (repeatable)")
    parser.add_argument("--ext", default=None, help="Comma-separated extensions filter (e.g. .jpg,.heic)")
    parser.add_argument("--status", choices=("has_date", "no_date"), default=None, help="Filter candidates by scan CSV date status")
    parser.add_argument("--date-range", default=None, help="Filter candidates by EXIF date range YYYY-MM-DD:YYYY-MM-DD")
    parser.add_argument("--find-dupes", action="store_true", help="Find near-duplicate visual clusters across index")
    parser.add_argument("--threshold", type=float, default=92.0, help="Similarity %% threshold for --find-dupes (default: 92)")
    parser.add_argument("--cross-folder", action="store_true", help="Only report --find-dupes pairs across different folders")
    parser.add_argument("--match-folder", default=None, help="Batch-match images in folder against dated albums")
    parser.add_argument("--with-faces", action="store_true", help="Blend InsightFace facial similarity & cast overlap into scoring")
    parser.add_argument("--people", default=None, help="Filter search results to photos containing comma-separated people (e.g. 'Ajmal,Hashir')")
    parser.add_argument("--all-people", action="store_true", help="Require ALL --people to appear in the same photo")
    parser.add_argument("--json", dest="json_out", default=None, help="Export results to JSON file")
    parser.add_argument("--csv", dest="csv_out", default=None, help="Export results to CSV file")
    args = parser.parse_args()

    custom_weights = _parse_weights(args.weights)
    date_range = _parse_date_range(args.date_range)
    exts = [e.strip() for e in args.ext.split(",")] if args.ext else None

    root_abs = resolve_library_path(args.root)
    if args.prune:
        prune_index()
        if not args.target and not args.stats and not args.find_dupes and not args.match_folder:
            return
    if args.stats:
        print_index_stats(root_abs)
        if not args.target and not args.find_dupes and not args.match_folder:
            return

    if not args.index_only and not args.target and not args.find_dupes and not args.match_folder:
        parser.error("Provide a target path, --find-dupes, --match-folder, --index-only, --stats, or --prune")

    if args.cached_only:
        index = load_cached_index()
    else:
        index = build_or_update_index(
            root_abs,
            rebuild=args.rebuild,
            workers=args.workers,
            skip_uncached_heic=args.no_heic,
            include_videos=args.include_videos,
            batch_limit=args.batch_limit,
        )
    if args.index_only:
        return

    scan_meta = _load_scan_metadata()
    target_abs = resolve_library_path(args.target) if args.target else None
    face_ctx = _load_face_context(
        target_path=target_abs,
        allow_live_extract=bool(args.with_faces or args.mode == "faces"),
    )
    filter_pids = _resolve_filter_pids(args.people, face_ctx)

    if args.find_dupes:
        clusters = find_duplicate_clusters(
            index,
            scan_meta,
            threshold=args.threshold,
            scope=args.scope,
            exclude_folders=args.exclude_folder,
            exts=exts,
            cross_folder_only=args.cross_folder,
            custom_weights=custom_weights,
            max_clusters=args.top,
        )
        print(f"\nFound {len(clusters)} near-duplicate cluster(s) (threshold={args.threshold:.1f}%, cross_folder={args.cross_folder}):")
        export_rows: List[Dict[str, object]] = []
        for cid, cl in enumerate(clusters, 1):
            print(f"\n  Cluster #{cid} ({len(cl)} files):")
            for fp, dt, sc in cl:
                print(f"    {sc*100:5.1f}% | {dt or 'no_date':<19} | {fp}")
                export_rows.append({"cluster_id": cid, "score_pct": round(sc * 100, 1), "exif_date": dt or "no_date", "filepath": fp})
        _export_structured(args.json_out, args.csv_out, export_rows)
        return

    if args.match_folder:
        matched = match_folder_to_library(
            index,
            args.match_folder,
            scan_meta,
            mode=args.mode,
            min_score=args.min_score or 70.0,
            status_only=args.status,
            rerank=args.rerank,
            ignore_color=args.ignore_color,
            ignore_aspect=args.ignore_aspect,
            custom_weights=custom_weights,
            face_ctx=face_ctx,
            with_faces=args.with_faces,
            filter_pids=filter_pids,
            require_all_people=args.all_people,
        )
        print(f"\nFolder batch match for {args.match_folder} ({len(matched)} file(s)):")
        for r in matched:
            src_name = Path(str(r["source"])).name
            dest_name = Path(str(r["suggested_folder"])).name if r["suggested_folder"] else "NO_MATCH"
            ppl = f" [{r['people']}]" if r.get("people") else ""
            print(f"  {r['best_score_pct']:5.1f}% | {src_name:<30}{ppl} -> {dest_name} ({r['anchor_date']})")
        _export_structured(args.json_out, args.csv_out, matched)
        return

    if not target_abs or not os.path.isfile(target_abs):
        raise FileNotFoundError(f"Target image not found: {target_abs}")

    matches = search_similar(
        index,
        target_abs,
        mode=args.mode,
        top_k=args.top,
        scope=args.scope,
        ignore_color=args.ignore_color,
        ignore_aspect=args.ignore_aspect,
        rerank=args.rerank,
        rerank_top=args.rerank_top,
        custom_weights=custom_weights,
        min_score=args.min_score,
        exclude_folders=args.exclude_folder,
        exts=exts,
        status_filter=args.status,
        date_range=date_range,
        scan_meta=scan_meta,
        face_ctx=face_ctx,
        with_faces=args.with_faces,
        filter_pids=filter_pids,
        require_all_people=args.all_people,
    )

    print(f"\nTop {len(matches)} matches for {Path(target_abs).name} (mode={args.mode}, rerank={args.rerank}, with_faces={args.with_faces}, ignore_color={args.ignore_color}):")
    export_rows = []
    for i, (score, scene_s, struct_s, orb_s, face_s, fp) in enumerate(matches, 1):
        dt_val, st_val = scan_meta.get(os.path.normcase(fp), ("", ""))
        dt = dt_val or st_val
        orb_part = f" orb={orb_s*100:4.1f}%" if orb_s is not None else ""
        face_part = f" face={face_s*100:4.1f}%" if face_s is not None else ""
        ppl_str = _format_people_names(fp, face_ctx)
        ppl_part = f" [{ppl_str}]" if ppl_str else ""
        print(f"  {i:>2}. {score*100:5.1f}% (scene={scene_s*100:4.1f}% struct={struct_s*100:4.1f}%{orb_part}{face_part}) | {dt:<19}{ppl_part} | {fp}")
        export_rows.append({
            "rank": i,
            "score_pct": round(score * 100, 1),
            "scene_pct": round(scene_s * 100, 1),
            "struct_pct": round(struct_s * 100, 1),
            "orb_pct": round(orb_s * 100, 1) if orb_s is not None else None,
            "face_pct": round(face_s * 100, 1) if face_s is not None else None,
            "people": ppl_str,
            "exif_date": dt,
            "filepath": fp,
        })

    _export_structured(args.json_out, args.csv_out, export_rows)

    if args.sheet:
        stem = Path(target_abs).stem
        out_sheet = os.path.join(EXPORTS_DIR, f"visual_search_{stem}.jpg")
        saved = export_contact_sheet(target_abs, matches, scan_meta, out_sheet, face_ctx=face_ctx)
        print(f"\nContact sheet saved -> {saved}")


if __name__ == "__main__":
    main()
