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
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import imagehash
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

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

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".bmp", ".tif", ".tiff"}
CACHE_DIR = os.path.join(PROJECT_ROOT, "cache", "similarity")
ANOMALY_THUMB_DIR = os.path.join(PROJECT_ROOT, "cache", "anomaly")
INDEX_PATH = os.path.join(CACHE_DIR, "visual_index.npz")

_POPCOUNT_LUT = np.array([bin(i).count("1") for i in range(256)], dtype=np.uint8)


def _init_worker() -> None:
    try:
        cv2.setNumThreads(0)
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


def _compute_fingerprint(filepath: str, size: int = 0, mtime_ns: int = 0) -> Optional[Tuple[int, int, np.ndarray, float]]:
    """Return (phash_u64, dhash_u64, lab_48_vec, aspect_ratio) for an image path."""
    try:
        # Fast-path: reuse pre-decoded 300px thumbnail from cache/anomaly if available
        if size == 0 and mtime_ns == 0:
            st = os.stat(filepath)
            size, mtime_ns = st.st_size, st.st_mtime_ns
        path_str = str(Path(filepath).resolve()).lower()
        thumb_key = hashlib.sha256(f"img_{path_str}_{size}_{mtime_ns}".encode("utf-8")).hexdigest() + ".jpg"
        thumb_path = os.path.join(ANOMALY_THUMB_DIR, thumb_key)
        use_thumb = os.path.isfile(thumb_path) and os.path.getsize(thumb_path) > 0
        src_path = thumb_path if use_thumb else filepath

        with Image.open(src_path) as im:
            if not use_thumb:
                if os.path.splitext(filepath)[1].lower() in (".jpg", ".jpeg"):
                    try:
                        im.draft("RGB", (128, 128))
                    except Exception:
                        pass
                im = ImageOps.exif_transpose(im)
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
    except Exception:
        return None


def _worker_task(item: Tuple[str, int, int]) -> Tuple[str, int, int, Optional[Tuple[int, int, np.ndarray, float]]]:
    fp, sz, mt = item
    return fp, sz, mt, _compute_fingerprint(fp, sz, mt)


def _walk_images(root_dir: str, excludes: List[str]) -> List[Tuple[str, int, int]]:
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
                        if ext in IMAGE_EXTS:
                            st = entry.stat()
                            items.append((entry.path, st.st_size, st.st_mtime_ns))
        except OSError:
            continue
    items.sort(key=lambda x: x[0].lower())
    return items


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
) -> Dict[str, np.ndarray]:
    t0 = time.time()
    os.makedirs(CACHE_DIR, exist_ok=True)
    excludes = load_exclude_folders()

    cached_map: Dict[str, Tuple[int, int, int, int, np.ndarray, float]] = {}
    if not rebuild and os.path.isfile(INDEX_PATH):
        try:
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
        except Exception:
            cached_map = {}

    disk_items = _walk_images(root_dir, excludes)
    reused: List[Tuple[str, int, int, int, int, np.ndarray, float]] = []
    to_compute: List[Tuple[str, int, int]] = []

    for fp, sz, mt in disk_items:
        hit = cached_map.get(fp)
        if hit and hit[0] == sz and hit[1] == mt:
            reused.append((fp, sz, mt, hit[2], hit[3], hit[4], hit[5]))
        else:
            if skip_uncached_heic and os.path.splitext(fp)[1].lower() in (".heic", ".heif"):
                path_str = str(Path(fp).resolve()).lower()
                thumb_key = hashlib.sha256(f"img_{path_str}_{sz}_{mt}".encode("utf-8")).hexdigest() + ".jpg"
                if not os.path.isfile(os.path.join(ANOMALY_THUMB_DIR, thumb_key)):
                    continue
            to_compute.append((fp, sz, mt))

    computed: List[Tuple[str, int, int, int, int, np.ndarray, float]] = []
    if to_compute:
        n_workers = workers or min(8, max(2, os.cpu_count() or 4))
        print(f"Indexing {len(to_compute):,} new/changed image(s) using {n_workers} workers ({len(reused):,} cached)...", flush=True)
        with ProcessPoolExecutor(max_workers=n_workers, initializer=_init_worker) as pool:
            for idx, (fp, sz, mt, res) in enumerate(pool.map(_worker_task, to_compute, chunksize=16), 1):
                if res is not None:
                    ph, dh, vec, asp = res
                    computed.append((fp, sz, mt, ph, dh, vec, asp))
                if idx % 2000 == 0:
                    print(f"  processed {idx:,}/{len(to_compute):,} ({time.time() - t0:.1f}s) — saving checkpoint...", flush=True)
                    _save_index_npz(list(reused) + list(computed))
                elif idx == len(to_compute):
                    print(f"  processed {idx:,}/{len(to_compute):,} ({time.time() - t0:.1f}s)", flush=True)
    else:
        print(f"Visual index up to date ({len(reused):,} images cached).", flush=True)

    all_rows = reused + computed
    if not all_rows:
        raise RuntimeError(f"No readable images found under {root_dir}")

    if to_compute or rebuild or not os.path.isfile(INDEX_PATH) or len(all_rows) != len(cached_map):
        paths_arr, ph_arr, dh_arr, vec_arr, asp_arr = _save_index_npz(all_rows)
        print(f"Saved visual index ({len(all_rows):,} images) in {time.time() - t0:.1f}s -> {INDEX_PATH}", flush=True)
    else:
        all_rows.sort(key=lambda r: r[0].lower())
        paths_arr = np.array([r[0] for r in all_rows], dtype=str)
        ph_arr = np.array([r[3] for r in all_rows], dtype=np.uint64)
        dh_arr = np.array([r[4] for r in all_rows], dtype=np.uint64)
        vec_arr = np.vstack([r[5] for r in all_rows]).astype(np.float32)
        asp_arr = np.array([r[6] for r in all_rows], dtype=np.float32)

    return {
        "paths": paths_arr,
        "phashes": ph_arr,
        "dhashes": dh_arr,
        "color_vecs": vec_arr,
        "aspects": asp_arr,
    }


def _hamming_sim(hashes_u64: np.ndarray, query_u64: int) -> np.ndarray:
    q_bytes = np.frombuffer(int(query_u64).to_bytes(8, "big"), dtype=np.uint8)
    h_bytes = hashes_u64.view(">u8").view(np.uint8).reshape(-1, 8)
    dist = _POPCOUNT_LUT[np.bitwise_xor(h_bytes, q_bytes)].sum(axis=1)
    return 1.0 - (dist.astype(np.float32) / 64.0)


def _load_scan_dates() -> Dict[str, str]:
    date_map: Dict[str, str] = {}
    csv_path = get_latest_report("scan full")
    if not csv_path or not os.path.isfile(csv_path):
        return date_map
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
                    date_map[os.path.normcase(fp)] = dt or row.get("status", "")
    except Exception:
        pass
    return date_map


def search_similar(
    index: Dict[str, np.ndarray],
    target_path: str,
    mode: str = "hybrid",
    top_k: int = 15,
    scope: Optional[str] = None,
) -> List[Tuple[float, float, float, str]]:
    fp_res = _compute_fingerprint(target_path)
    if fp_res is None:
        raise RuntimeError(f"Could not decode target image: {target_path}")
    q_ph, q_dh, q_vec, q_asp = fp_res

    paths = index["paths"]
    target_norm = os.path.normcase(os.path.abspath(target_path))

    mask = np.ones(len(paths), dtype=bool)
    if scope:
        scope_abs = os.path.normcase(resolve_library_path(scope)).rstrip("\\/")
        mask &= np.array(
            [os.path.normcase(str(p)).startswith(scope_abs + os.sep) or os.path.normcase(str(p)) == scope_abs for p in paths],
            dtype=bool,
        )

    # Exclude exact target file from results
    mask &= np.array([os.path.normcase(str(p)) != target_norm for p in paths], dtype=bool)
    idx_candidates = np.nonzero(mask)[0]
    if len(idx_candidates) == 0:
        return []

    ph_sim = _hamming_sim(index["phashes"][idx_candidates], q_ph)
    dh_sim = _hamming_sim(index["dhashes"][idx_candidates], q_dh)
    scene_sim = np.clip(index["color_vecs"][idx_candidates] @ q_vec, 0.0, 1.0)
    struct_sim = 0.5 * ph_sim + 0.5 * dh_sim

    # Gentle orientation consistency factor for sequence/hybrid matching
    asp_ratio = np.maximum(index["aspects"][idx_candidates], 1e-4) / max(q_asp, 1e-4)
    asp_penalty = np.where((asp_ratio < 0.72) | (asp_ratio > 1.38), 0.90, 1.0).astype(np.float32)

    if mode == "dupe":
        scores = 0.55 * dh_sim + 0.35 * ph_sim + 0.10 * scene_sim
    elif mode == "sequence":
        scores = (0.65 * scene_sim + 0.20 * ph_sim + 0.15 * dh_sim) * asp_penalty
    else:
        scores = (0.45 * scene_sim + 0.30 * ph_sim + 0.25 * dh_sim) * asp_penalty

    k = min(top_k, len(scores))
    top_local = np.argpartition(-scores, k - 1)[:k]
    top_local = top_local[np.argsort(-scores[top_local])]

    results: List[Tuple[float, float, float, str]] = []
    for loc in top_local:
        gi = int(idx_candidates[loc])
        results.append((float(scores[loc]), float(scene_sim[loc]), float(struct_sim[loc]), str(paths[gi])))
    return results


def export_contact_sheet(
    target_path: str,
    matches: List[Tuple[float, float, float, str]],
    date_map: Dict[str, str],
    out_path: str,
) -> str:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    items = [("QUERY", 1.0, target_path)] + [
        (f"#{i}", score, fp) for i, (score, _, _, fp) in enumerate(matches, 1)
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
            with Image.open(fp) as im:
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
        dt = date_map.get(os.path.normcase(fp), "")
        line1 = f"{tag} ({score*100:.1f}%): {p.name[:34]}"
        line2 = f"{p.parent.name[:24]} | {dt[:19]}"
        draw.text((x0 + 4, y0 + cell_h + 6), line1, fill=(244, 244, 245), font=font)
        draw.text((x0 + 4, y0 + cell_h + 24), line2, fill=(161, 161, 170), font=font)

    canvas.save(out_path, "JPEG", quality=88)
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Blind perceptual visual similarity search engine.")
    parser.add_argument("target", nargs="?", default=None, help="Target image path to query")
    parser.add_argument("--root", default=os.path.join(LIBRARY_ROOT, "Personal"), help="Root directory to index")
    parser.add_argument("--scope", default=None, help="Optional subfolder scope to restrict search results")
    parser.add_argument("--mode", choices=("hybrid", "sequence", "dupe"), default="hybrid", help="Similarity weighting mode")
    parser.add_argument("--top", type=int, default=15, help="Number of top matches to return")
    parser.add_argument("--sheet", action="store_true", help="Export labeled contact sheet to exports/")
    parser.add_argument("--rebuild", action="store_true", help="Force full index rebuild")
    parser.add_argument("--index-only", action="store_true", help="Only build/update the visual index cache")
    parser.add_argument("--workers", type=int, default=None, help="Worker processes for indexing")
    parser.add_argument("--no-heic", action="store_true", help="Skip uncached HEIC/HEIF files for fast sweep")
    args = parser.parse_args()

    if not args.index_only and not args.target:
        parser.error("Provide a target image path or --index-only")

    index = build_or_update_index(args.root, rebuild=args.rebuild, workers=args.workers, skip_uncached_heic=args.no_heic)
    if args.index_only:
        return

    target_abs = resolve_library_path(args.target)
    if not os.path.isfile(target_abs):
        raise FileNotFoundError(f"Target image not found: {target_abs}")

    matches = search_similar(index, target_abs, mode=args.mode, top_k=args.top, scope=args.scope)
    date_map = _load_scan_dates()

    print(f"\nTop {len(matches)} matches for {Path(target_abs).name} (mode={args.mode}):")
    for i, (score, scene_s, struct_s, fp) in enumerate(matches, 1):
        dt = date_map.get(os.path.normcase(fp), "")
        print(f"  {i:>2}. {score*100:5.1f}% (scene={scene_s*100:4.1f}% struct={struct_s*100:4.1f}%) | {dt:<19} | {fp}")

    if args.sheet:
        stem = Path(target_abs).stem
        out_sheet = os.path.join(EXPORTS_DIR, f"visual_search_{stem}.jpg")
        saved = export_contact_sheet(target_abs, matches, date_map, out_sheet)
        print(f"\nContact sheet saved -> {saved}")


if __name__ == "__main__":
    main()
