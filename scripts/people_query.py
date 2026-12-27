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
import html
import json
import os
import sqlite3
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "engine"))

from pixels_common import PROJECT_ROOT, REPORTS_DIR, get_latest_report, resolve_library_path  # noqa: E402
from vision_store import (  # noqa: E402
    AVATARS_DIR,
    DEFAULT_MATCH_THRESHOLD,
    FACES_DB,
    build_avatar_filename_map,
    load_face_index_npz,
    load_people_registry,
    match_embeddings_to_people,
)


def _load_scan_dates() -> Dict[str, str]:
    dates: Dict[str, str] = {}
    csv_path = get_latest_report("scan full")
    if not csv_path or not os.path.isfile(csv_path):
        return dates
    with open(csv_path, "r", encoding="utf-8", errors="replace") as f:
        for r in csv.DictReader(f):
            fp = r.get("filepath", "")
            if fp:
                dates[os.path.normcase(fp)] = (
                    r.get("DateTimeOriginal") or r.get("CreateDate") or r.get("MediaCreateDate") or r.get("status") or ""
                )
    return dates


def _resolve_person_ids(query_names: List[str], ids: List[str], names: List[str]) -> List[str]:
    resolved: List[str] = []
    name_map = {n.lower(): pid for pid, n in zip(ids, names)}
    id_set = set(ids)
    for q in query_names:
        ql = q.strip().lower()
        if q.strip() in id_set:
            resolved.append(q.strip())
        elif ql in name_map:
            resolved.append(name_map[ql])
        else:
            partial = [pid for pid, n in zip(ids, names) if ql in n.lower()]
            if not partial:
                raise ValueError(f"Person not found in people.json: '{q}'")
            resolved.append(partial[0])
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
    folder_abs = resolve_library_path(folder)
    if not os.path.isdir(folder_abs):
        raise FileNotFoundError(f"Folder not found: {folder_abs}")
    folder_norm = os.path.normcase(folder_abs).rstrip("\\/")

    raw, ids, names, _ = load_people_registry()
    id_to_person = {p["id"]: p for p in raw.get("people", [])}
    idx = load_face_index_npz()
    fps = idx["filepaths"]
    pids = idx["person_ids"]

    by_photo: Dict[str, List[str]] = {}
    for i in range(len(fps)):
        fp = str(fps[i])
        if os.path.normcase(fp).startswith(folder_norm + os.sep):
            pid = str(pids[i])
            if pid:
                by_photo.setdefault(fp, []).append(pid)

    rows: List[Dict[str, object]] = []
    for fp in sorted(by_photo):
        found_pids = sorted(set(by_photo[fp]))
        people_names = [id_to_person[p]["name"] for p in found_pids if p in id_to_person]
        folder_votes: Counter[str] = Counter()
        for pid in found_pids:
            for tf in id_to_person.get(pid, {}).get("top_folders", []):
                fld = tf.get("folder", "")
                if "Organize" not in fld:
                    folder_votes[fld] += int(tf.get("count", 1))
        top_dest = folder_votes.most_common(1)[0][0] if folder_votes else ""
        rows.append({
            "filepath": fp,
            "people": ", ".join(people_names),
            "suggested_folder": top_dest,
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
        name = html.escape(str(p.get("name", pid)))
        grp = html.escape(str(p.get("group") or "Ungrouped"))
        photos = int(p.get("photo_count", 0))
        faces = int(p.get("face_count", 0))
        top_f = p.get("top_folders", [])
        top_folder = html.escape(top_f[0]["folder"]) if top_f else "—"
        avatar_path = AVATARS_DIR / avatar_map.get(pid, f"{pid}.jpg")
        if avatar_path.is_file():
            b64 = base64.b64encode(avatar_path.read_bytes()).decode("ascii")
            img_tag = f'<img src="data:image/jpeg;base64,{b64}" alt="{name}" />'
        else:
            img_tag = f'<div class="placeholder">{name[:1]}</div>'

        cards.append(
            f'<div class="card" data-name="{name.lower()}" data-group="{grp.lower()}">'
            f'<div class="avatar">{img_tag}</div>'
            f'<div class="meta"><div class="name">{name}</div>'
            f'<div class="sub">{photos:,} photos • {faces:,} faces • {grp}</div>'
            f'<div class="fld" title="{top_folder}">{top_folder}</div></div></div>'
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
        print(f"\nPeople-based folder suggestions for {args.route_folder} ({len(rows)} photo(s)):")
        for r in rows[:args.top]:
            print(f"  {Path(str(r['filepath'])).name:<30} | [{r['people']}] -> {r['suggested_folder']}")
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
        label = (" + " if args.all else ", ").join(id_to_name[p] for p in target_pids)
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
