#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
scripts/people_query.py — Query & Routing Tool for Project Pixels Vision & People.

Built on cache/vision/faces.sqlite, cache/vision/face_index.npz, cache/vision/avatars/,
and engine/data/people.json.

Usage:
    python scripts/people_query.py --person "Ajmal"
    python scripts/people_query.py --people "Ajmal,Hashir" --all
    python scripts/people_query.py --who "D:\\RClone - Active\\Personal\\..."
    python scripts/people_query.py --route-folder "Personal\\Organize\\Hangouts"
    python scripts/people_query.py --unknowns --top 25
    python scripts/people_query.py --report
"""

from __future__ import annotations

import argparse
import base64
import csv
from datetime import date, datetime
import html
import json
import math
import os
import sqlite3
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "engine"))

from pixels_common import (  # noqa: E402
    PROJECT_ROOT,
    REPORTS_DIR,
    get_latest_report,
    load_places,
    match_place,
    resolve_library_path,
)
from vision_store import (  # noqa: E402
    AVATARS_DIR,
    DEFAULT_MATCH_THRESHOLD,
    FACES_DB,
    build_avatar_filename_map,
    load_face_index_npz,
    load_people_registry,
    match_embeddings_to_people,
)


def _parse_exif_date(raw_str: str) -> Optional[date]:
    s = (raw_str or "").strip()
    if len(s) < 10:
        return None
    norm = s[:10].replace(":", "-")
    try:
        d = datetime.strptime(norm, "%Y-%m-%d").date()
        return d if d.year >= 1980 else None
    except ValueError:
        return None


def _load_scan_meta() -> Dict[str, Dict[str, object]]:
    """Load {normcase(filepath): {'date_str', 'date', 'lat', 'lon'}} from latest scan full CSV."""
    meta: Dict[str, Dict[str, object]] = {}
    csv_path = get_latest_report("scan full")
    if not csv_path or not os.path.isfile(csv_path):
        return meta
    with open(csv_path, "r", encoding="utf-8", errors="replace") as f:
        for r in csv.DictReader(f):
            fp = r.get("filepath", "")
            if not fp:
                continue
            dt_raw = (
                r.get("DateTimeOriginal") or r.get("CreateDate") or r.get("MediaCreateDate") or ""
            ).strip()
            dt_obj = _parse_exif_date(dt_raw)
            lat, lon = None, None
            gps = (r.get("GPSPosition") or "").strip()
            if gps and "," in gps:
                try:
                    lat_s, lon_s = gps.split(",", 1)
                    lat_v, lon_v = float(lat_s.strip()), float(lon_s.strip())
                    if lat_v != 0.0 or lon_v != 0.0:
                        lat, lon = lat_v, lon_v
                except ValueError:
                    pass
            meta[os.path.normcase(os.path.normpath(fp))] = {
                "date_str": dt_raw or r.get("status") or "",
                "date": dt_obj,
                "lat": lat,
                "lon": lon,
            }
    return meta


def _load_scan_dates() -> Dict[str, str]:
    return {fp: str(m.get("date_str") or "") for fp, m in _load_scan_meta().items()}


def _load_folder_date_windows() -> Dict[str, Tuple[Optional[date], Optional[date], int, bool]]:
    """Load {rel_folder_lower: (start_date, end_date, span_days, inferred)} from Folder Report - Index.json."""
    idx_path = get_latest_report("folders index", ext=".json")
    if not idx_path or not os.path.isfile(idx_path):
        return {}
    try:
        data = json.loads(Path(idx_path).read_text(encoding="utf-8"))
    except Exception:
        return {}

    windows: Dict[str, Tuple[Optional[date], Optional[date], int, bool]] = {}
    for full_path, info in data.get("folders", {}).items():
        rel = _to_rel_folder_from_dir(full_path)
        if not rel:
            continue
        ew = info.get("event_window") or {}
        span = info.get("actual_exif_span") or {}
        s_dt = _parse_exif_date(str(ew.get("start") or ""))
        e_dt = _parse_exif_date(str(ew.get("end") or ""))
        inferred = bool(ew.get("inferred_from_name"))
        if s_dt is None and e_dt is None:
            s_dt = _parse_exif_date(str(span.get("earliest") or ""))
            e_dt = _parse_exif_date(str(span.get("latest") or ""))
            inferred = False
        if s_dt is not None and e_dt is not None and s_dt > e_dt:
            s_dt, e_dt = e_dt, s_dt
        span_days = (e_dt - s_dt).days if (s_dt is not None and e_dt is not None) else 9999
        windows[os.path.normcase(rel)] = (s_dt, e_dt, span_days, inferred)
    return windows


def _to_rel_folder_from_file(fp: str) -> str:
    parts = Path(fp).parts
    if len(parts) > 3 and parts[1].lower().startswith("rclone"):
        return str(Path(*parts[2:-1]))
    return str(Path(fp).parent)


def _to_rel_folder_from_dir(dir_path: str) -> str:
    parts = Path(dir_path).parts
    if len(parts) > 2 and parts[1].lower().startswith("rclone"):
        return str(Path(*parts[2:]))
    return str(Path(dir_path))


def _resolve_person_ids(query_names: List[str], ids: List[str], names: List[str]) -> List[str]:
    resolved: List[str] = []
    seen: set[str] = set()
    id_set = set(ids)
    exact_name_map: Dict[str, List[str]] = {}
    for pid, n in zip(ids, names):
        exact_name_map.setdefault(n.strip().lower(), []).append(pid)

    for q in query_names:
        qs = q.strip()
        ql = qs.lower()
        if qs in id_set:
            matches = [qs]
        elif ql in exact_name_map:
            matches = exact_name_map[ql]
            if len(matches) > 1:
                print(
                    f"Note: '{qs}' matches {len(matches)} clusters ({', '.join(matches)}); including all. "
                    f"Pass a specific ID to disambiguate.",
                    file=sys.stderr,
                )
        else:
            matches = [pid for pid, n in zip(ids, names) if ql in n.lower()]
            if not matches:
                raise ValueError(f"Person not found in people.json: '{q}'")
            if len(matches) > 1:
                print(
                    f"Note: partial match '{qs}' -> {', '.join(matches)}",
                    file=sys.stderr,
                )
        for pid in matches:
            if pid not in seen:
                seen.add(pid)
                resolved.append(pid)
    return resolved


def query_by_people(
    target_pids: List[str],
    require_all: bool = False,
    top_k: int = 50,
) -> List[Tuple[str, float, List[str]]]:
    idx = load_face_index_npz()
    fps = idx["filepaths"]
    pids = idx["person_ids"]
    sims = idx["similarities"]

    target_set = set(target_pids)
    by_photo: Dict[str, Dict[str, float]] = {}

    for i in range(len(fps)):
        pid = str(pids[i])
        if pid in target_set:
            fp = str(fps[i])
            sc = float(sims[i])
            prev = by_photo.setdefault(fp, {}).get(pid, 0.0)
            if sc > prev:
                by_photo[fp][pid] = sc

    results: List[Tuple[str, float, List[str]]] = []
    for fp, matched_map in by_photo.items():
        if require_all and len(matched_map) < len(target_set):
            continue
        avg_sim = sum(matched_map.values()) / len(matched_map)
        results.append((fp, avg_sim, sorted(matched_map.keys())))

    results.sort(key=lambda x: (-len(x[2]), -x[1], x[0]))
    return results[:top_k]


def identify_photo(image_path: str, threshold: float = DEFAULT_MATCH_THRESHOLD) -> List[Dict[str, object]]:
    img_abs = resolve_library_path(image_path)
    if not os.path.isfile(img_abs):
        raise FileNotFoundError(f"Image not found: {img_abs}")

    _, ids, names, centroids = load_people_registry()
    id_to_name = dict(zip(ids, names))

    if FACES_DB.is_file():
        conn = sqlite3.connect(str(FACES_DB))
        try:
            rows = conn.execute(
                "SELECT face_idx, det_score, bbox_w, bbox_h, embedding FROM faces WHERE LOWER(filepath) = LOWER(?) ORDER BY face_idx",
                (img_abs,),
            ).fetchall()
        finally:
            conn.close()
        if rows:
            embs = np.vstack([np.frombuffer(r[4], dtype=np.float32) for r in rows]).astype(np.float32)
            norms = np.linalg.norm(embs, axis=1, keepdims=True)
            embs = np.divide(embs, np.maximum(norms, 1e-6))
            assigned, sims = match_embeddings_to_people(embs, ids, centroids, threshold=threshold)
            return [
                {
                    "face_idx": int(r[0]),
                    "det_score": round(float(r[1]), 3),
                    "bbox": f"{r[2]}x{r[3]}",
                    "person_id": assigned[i],
                    "name": id_to_name.get(assigned[i], "Unknown") if assigned[i] else "Unknown",
                    "similarity_pct": round(float(sims[i]) * 100, 1),
                }
                for i, r in enumerate(rows)
            ]

    # Fallback: run buffalo_l on-the-fly for unindexed file
    from face_indexer import _init_insightface, _read_bgr_image

    bgr = _read_bgr_image(img_abs)
    if bgr is None:
        raise RuntimeError(f"Could not decode image: {img_abs}")
    app = _init_insightface()
    detected = app.get(bgr)
    if not detected:
        return []
    embs = np.vstack([f.normed_embedding.astype(np.float32) for f in detected])
    assigned, sims = match_embeddings_to_people(embs, ids, centroids, threshold=threshold)
    out = []
    for i, f in enumerate(detected):
        x1, y1, x2, y2 = [int(v) for v in f.bbox]
        out.append({
            "face_idx": i,
            "det_score": round(float(f.det_score), 3),
            "bbox": f"{max(0, x2 - x1)}x{max(0, y2 - y1)}",
            "person_id": assigned[i],
            "name": id_to_name.get(assigned[i], "Unknown") if assigned[i] else "Unknown",
            "similarity_pct": round(float(sims[i]) * 100, 1),
        })
    return out


def route_folder_by_people(folder: str) -> List[Dict[str, object]]:
    """Suggest destination folders combining EXIF date windows, GPS places, and IDF-weighted people overlap."""
    folder_abs = resolve_library_path(folder)
    if not os.path.isdir(folder_abs):
        raise FileNotFoundError(f"Folder not found: {folder_abs}")
    folder_norm = os.path.normcase(folder_abs).rstrip("\\/")

    raw, _, _, _ = load_people_registry()
    id_to_person = {p["id"]: p for p in raw.get("people", [])}
    idx = load_face_index_npz()
    fps = idx["filepaths"]
    pids = idx["person_ids"]

    scan_meta = _load_scan_meta()
    folder_windows = _load_folder_date_windows()
    places = load_places()

    # Build per-folder people photo sets + places from entire indexed library (excluding Organize)
    by_photo: Dict[str, List[str]] = {}
    folder_people: Dict[str, Counter[str]] = {}
    folder_display: Dict[str, str] = {}
    folder_places: Dict[str, Counter[str]] = {}
    person_folder_df: Counter[str] = Counter()
    seen_photo_person_folder: set[Tuple[str, str, str]] = set()

    for i in range(len(fps)):
        fp = str(fps[i])
        pid = str(pids[i])
        if not pid:
            continue
        fp_norm = os.path.normcase(os.path.normpath(fp))
        if fp_norm.startswith(folder_norm + os.sep):
            by_photo.setdefault(fp, []).append(pid)

        rel_fld = _to_rel_folder_from_file(fp)
        if not rel_fld or any(part.lower() == "organize" for part in Path(rel_fld).parts):
            continue
        rel_key = os.path.normcase(rel_fld)
        folder_display.setdefault(rel_key, rel_fld)

        dedup_key = (fp_norm, pid, rel_key)
        if dedup_key not in seen_photo_person_folder:
            seen_photo_person_folder.add(dedup_key)
            if rel_key not in folder_people or pid not in folder_people[rel_key]:
                person_folder_df[pid] += 1
            folder_people.setdefault(rel_key, Counter())[pid] += 1

        meta = scan_meta.get(fp_norm)
        if meta and meta.get("lat") is not None and meta.get("lon") is not None:
            pname = match_place(float(meta["lat"]), float(meta["lon"]), places)
            if pname:
                folder_places.setdefault(rel_key, Counter())[pname] += 1

    total_folders = max(1, len(folder_people))
    idf = {pid: math.log((1.0 + total_folders) / (1.0 + df)) + 1.0 for pid, df in person_folder_df.items()}

    rows: List[Dict[str, object]] = []
    for fp in sorted(by_photo):
        found_pids = sorted(set(by_photo[fp]))
        people_names = [str(id_to_person[p].get("name") or p) if p in id_to_person else p for p in found_pids]

        fp_norm = os.path.normcase(os.path.normpath(fp))
        meta = scan_meta.get(fp_norm, {})
        photo_dt: Optional[date] = meta.get("date")  # type: ignore[assignment]
        photo_date_str = str(meta.get("date_str") or "")
        photo_place = ""
        if meta.get("lat") is not None and meta.get("lon") is not None:
            photo_place = match_place(float(meta["lat"]), float(meta["lon"]), places) or ""

        # Candidate folders: all non-Organize folders sharing >=1 person (or in top_folders)
        candidates: set[str] = set()
        for rel_key, pcounts in folder_people.items():
            if any(pid in pcounts for pid in found_pids):
                candidates.add(rel_key)
        for pid in found_pids:
            for tf in id_to_person.get(pid, {}).get("top_folders", []):
                fld = str(tf.get("folder") or "")
                if fld and not any(part.lower() == "organize" for part in Path(fld).parts):
                    fk = os.path.normcase(fld)
                    folder_display.setdefault(fk, fld)
                    candidates.add(fk)

        is_screenshot = Path(fp).name.lower().startswith("screenshot")
        query_idf_sum = sum(idf.get(pid, 1.0) for pid in found_pids) or 1.0
        best_folder = ""
        best_score = -999.0
        best_reason = "no match"

        for cand_key in candidates:
            cand_disp = folder_display.get(cand_key, cand_key)
            if not is_screenshot and any(part.lower() in ("screenshots", "screen recordings") for part in Path(cand_disp).parts):
                continue

            pcounts = folder_people.get(cand_key, Counter())
            overlap_pids = [pid for pid in found_pids if pcounts.get(pid, 0) > 0]
            people_score = sum(idf.get(pid, 1.0) for pid in overlap_pids) / query_idf_sum

            # Date alignment against Folder Report - Index.json
            date_bonus = 0.0
            date_tag = "undated"
            c_start, c_end, span_days, inferred = folder_windows.get(cand_key, (None, None, 9999, False))
            if photo_dt is not None and (c_start is not None or c_end is not None):
                s_d = c_start or c_end
                e_d = c_end or c_start
                if s_d <= photo_dt <= e_d:
                    dist_days = 0
                elif photo_dt < s_d:
                    dist_days = (s_d - photo_dt).days
                else:
                    dist_days = (photo_dt - e_d).days

                if dist_days <= 1:
                    if span_days <= 14:
                        date_bonus = 1.6 if inferred else 1.2
                        date_tag = "exact-date"
                    elif span_days <= 60:
                        date_bonus = 0.6
                        date_tag = "month-span"
                    else:
                        date_bonus = 0.25
                        date_tag = "wide-span"
                elif dist_days <= 3:
                    date_bonus = 0.9 if span_days <= 14 else 0.4
                    date_tag = f"±{dist_days}d"
                elif dist_days <= 14:
                    date_bonus = 0.1
                    date_tag = f"±{dist_days}d"
                else:
                    date_bonus = -2.0
                    date_tag = f"date-mismatch({dist_days}d)"

            # Place alignment
            place_bonus = 0.0
            place_tag = ""
            if photo_place:
                cand_name = cand_disp.lower()
                if photo_place.lower() in cand_name or folder_places.get(cand_key, Counter()).get(photo_place, 0) > 0:
                    place_bonus = 0.6
                    place_tag = f"+place({photo_place})"

            total_score = people_score + date_bonus + place_bonus
            if total_score > best_score:
                best_score = total_score
                best_folder = cand_disp
                best_reason = f"{date_tag} | cast {len(overlap_pids)}/{len(found_pids)}{place_tag}"

        if best_score <= 0.0:
            best_folder = ""
            best_reason = "no confident date/people match"

        rows.append({
            "filepath": fp,
            "exif_date": photo_date_str,
            "place": photo_place,
            "people": ", ".join(people_names),
            "suggested_folder": best_folder,
            "score": round(max(0.0, best_score), 3),
            "reason": best_reason,
        })
    return rows


def list_unknown_faces(top_k: int = 25) -> List[Tuple[str, int, float, str]]:
    if not FACES_DB.is_file():
        raise FileNotFoundError(f"Missing {FACES_DB}")
    conn = sqlite3.connect(str(FACES_DB))
    try:
        rows = conn.execute(
            "SELECT filepath, face_idx, det_score, bbox_w, bbox_h FROM faces "
            "WHERE (person_id IS NULL OR person_id = '') AND det_score >= 0.70 AND bbox_w >= 60 AND bbox_h >= 60 "
            "ORDER BY det_score DESC, (bbox_w * bbox_h) DESC LIMIT ?",
            (top_k,),
        ).fetchall()
    finally:
        conn.close()
    return [(fp, int(fidx), float(sc), f"{bw}x{bh}") for fp, fidx, sc, bw, bh in rows]


def generate_people_report(out_html: Optional[str] = None) -> str:
    raw, _, _, _ = load_people_registry()
    people_list = raw.get("people", [])
    avatar_map = build_avatar_filename_map(people_list)
    people = sorted(people_list, key=lambda p: -int(p.get("photo_count", 0)))
    target = Path(out_html) if out_html else Path(REPORTS_DIR) / "People Report - Directory.html"
    target.parent.mkdir(parents=True, exist_ok=True)

    cards = []
    for p in people:
        pid = p["id"]
        display_name = str(p.get("name") or pid)
        name = html.escape(display_name)
        grp = html.escape(str(p.get("group") or "Ungrouped"))
        photos = int(p.get("photo_count", 0))
        faces = int(p.get("face_count", 0))
        top_f = p.get("top_folders", [])
        top_folder = html.escape(top_f[0]["folder"]) if top_f else "—"
        top_pl = p.get("top_places", [])
        top_place = html.escape(top_pl[0]["place"]) if top_pl else ""
        loc_line = f"{top_folder} • {top_place}" if top_place else top_folder
        avatar_path = AVATARS_DIR / avatar_map.get(pid, f"{pid}.jpg")
        if avatar_path.is_file():
            b64 = base64.b64encode(avatar_path.read_bytes()).decode("ascii")
            img_tag = f'<img src="data:image/jpeg;base64,{b64}" alt="{name}" />'
        else:
            img_tag = f'<div class="placeholder">{html.escape(display_name[:1])}</div>'

        cards.append(
            f'<div class="card" data-name="{name.lower()}" data-group="{grp.lower()}">'
            f'<div class="avatar">{img_tag}</div>'
            f'<div class="meta"><div class="name">{name}</div>'
            f'<div class="sub">{photos:,} photos • {faces:,} faces • {grp}</div>'
            f'<div class="fld" title="{loc_line}">{loc_line}</div></div></div>'
        )

    doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Project Pixels — People Directory</title>
<style>
  body {{ margin:0; font-family:"Segoe UI",system-ui,sans-serif; background:#141416; color:#f4f4f5; padding:24px; }}
  header {{ display:flex; gap:16px; align-items:center; justify-content:space-between; margin-bottom:20px; flex-wrap:wrap; }}
  h1 {{ margin:0; font-size:20px; font-weight:600; }}
  .stats {{ color:#a1a1aa; font-size:13px; }}
  input {{ background:#1c1c1f; color:#f4f4f5; border:1px solid #2a2a2e; border-radius:8px; padding:8px 12px; width:280px; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(270px,1fr)); gap:12px; }}
  .card {{ display:flex; gap:12px; align-items:center; background:#1c1c1f; border:1px solid #27272b; border-radius:10px; padding:10px; }}
  .avatar img,.placeholder {{ width:54px; height:54px; border-radius:50%; object-fit:cover; background:#27272a; display:flex; align-items:center; justify-content:center; font-weight:700; font-size:20px; }}
  .meta {{ min-width:0; flex:1; }}
  .name {{ font-weight:600; font-size:14px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
  .sub {{ color:#a1a1aa; font-size:11px; margin-top:2px; }}
  .fld {{ color:#71717a; font-size:11px; margin-top:3px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
</style>
</head>
<body>
<header>
  <div><h1>People Directory</h1><div class="stats">{len(people):,} people • {raw.get('clustered_faces',0):,} matched faces • {raw.get('noise_faces',0):,} unassigned</div></div>
  <input id="q" placeholder="Filter by name or group..." oninput="filterCards()" />
</header>
<div class="grid">{''.join(cards)}</div>
<script>
function filterCards() {{
  const q = document.getElementById('q').value.toLowerCase();
  document.querySelectorAll('.card').forEach(c => {{
    c.style.display = (c.dataset.name.includes(q) || c.dataset.group.includes(q)) ? 'flex' : 'none';
  }});
}}
</script>
</body>
</html>"""
    target.write_text(doc, encoding="utf-8")
    return str(target)


def _export_rows(json_out: Optional[str], csv_out: Optional[str], rows: List[Dict[str, object]]) -> None:
    if json_out:
        with open(json_out, "w", encoding="utf-8") as f:
            json.dump(rows, f, indent=2, ensure_ascii=False)
        print(f"JSON exported -> {json_out}")
    if csv_out and rows:
        with open(csv_out, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        print(f"CSV exported  -> {csv_out}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Query & route media using Project Pixels face index.")
    parser.add_argument("--person", default=None, help="Single person name or ID (e.g. Ajmal or person_001)")
    parser.add_argument("--people", default=None, help="Comma-separated person names/IDs")
    parser.add_argument("--all", action="store_true", help="Require all --people to appear in the same photo")
    parser.add_argument("--who", default=None, help="Identify faces inside a specific image")
    parser.add_argument("--route-folder", default=None, help="Suggest destination folders for photos in a folder based on people")
    parser.add_argument("--unknowns", action="store_true", help="List top unassigned high-confidence faces")
    parser.add_argument("--report", action="store_true", help="Generate reports/People Report - Directory.html")
    parser.add_argument("--top", type=int, default=30, help="Max results to display")
    parser.add_argument("--threshold", type=float, default=DEFAULT_MATCH_THRESHOLD, help="Match threshold for --who")
    parser.add_argument("--json", dest="json_out", default=None, help="Export results to JSON")
    parser.add_argument("--csv", dest="csv_out", default=None, help="Export results to CSV")
    args = parser.parse_args()

    if args.report:
        out = generate_people_report()
        print(f"Generated -> {out}")
        return

    if args.who:
        faces = identify_photo(args.who, threshold=args.threshold)
        print(f"\nFaces in {Path(args.who).name} ({len(faces)}):")
        for f in faces:
            print(f"  #{f['face_idx']} | {f['name']:<18} ({f['similarity_pct']:5.1f}%) | det={f['det_score']} | {f['bbox']}")
        _export_rows(args.json_out, args.csv_out, faces)
        return

    if args.route_folder:
        rows = route_folder_by_people(args.route_folder)
        print(f"\nPeople+Date+Place folder suggestions for {args.route_folder} ({len(rows)} photo(s)):")
        for r in rows[:args.top]:
            dest = r["suggested_folder"] or "—"
            dt_tag = str(r["exif_date"])[:10] if r["exif_date"] else "no-date"
            print(f"  {Path(str(r['filepath'])).name:<28} | {dt_tag:<10} | [{r['people']}] -> {dest} ({r['reason']})")
        _export_rows(args.json_out, args.csv_out, rows)
        return

    if args.unknowns:
        unk = list_unknown_faces(top_k=args.top)
        print(f"\nTop {len(unk)} high-confidence unassigned faces:")
        for fp, fidx, sc, box in unk:
            print(f"  det={sc:.3f} {box:<9} face#{fidx} | {fp}")
        return

    if args.person or args.people:
        q_list = [args.person] if args.person else [x.strip() for x in args.people.split(",") if x.strip()]
        _, ids, names, _ = load_people_registry()
        id_to_name = dict(zip(ids, names))
        target_pids = _resolve_person_ids(q_list, ids, names)
        matches = query_by_people(target_pids, require_all=args.all, top_k=args.top)
        dates = _load_scan_dates()
        name_counts = Counter(id_to_name[p] for p in target_pids)
        label = (" + " if args.all else ", ").join(
            f"{id_to_name[p]} ({p})" if name_counts[id_to_name[p]] > 1 else id_to_name[p]
            for p in target_pids
        )
        print(f"\nTop {len(matches)} photos with [{label}]:")
        export = []
        for fp, avg_s, pids_found in matches:
            dt = dates.get(os.path.normcase(fp), "")
            pnames = ", ".join(id_to_name.get(p, p) for p in pids_found)
            print(f"  {avg_s*100:5.1f}% | {dt:<19} | [{pnames}] | {fp}")
            export.append({"filepath": fp, "similarity_pct": round(avg_s * 100, 1), "exif_date": dt, "people": pnames})
        _export_rows(args.json_out, args.csv_out, export)
        return

    parser.print_help()


if __name__ == "__main__":
    main()
