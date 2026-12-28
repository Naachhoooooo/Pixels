---
name: pixels-library-organizer
description: >-
  Step-by-step workflow for resolving E7 Scattered Dates, E6 catch-all folders, E4 thin/mixed/overlapping
  structures, and organizing `Organize\` / catch-all buckets in `D:\RClone - Active` using `Folderizer`,
  `folders index *.json`, `folders tree *.txt`, `scan full *.csv`, `local_tree_report.py`, and
  `rclone_tree_report.py`.
---

# Project Pixels: Library Organization & Catch-All Consolidation

Use this skill when organizing `Personal\Organize\` (`Hangouts\`, `Mysore\`, `Snapchat\`, `Review - YYYY-MM-DD\`) or resolving **E7 Scattered Dates**, **E6 Sequence & Gap**, and **E4 Folder Structure** findings.

Always follow [`AGENTS.md`](../../AGENTS.md): **present every folder creation, move, or split in an IDE Markdown Artifact and wait for explicit user approval before executing any `Move-Item`**.

---

## 0. Life-Period & Multi-Device Library Taxonomy

`D:\RClone - Active` is organized by **life & education chapters**, not by device:
- **`Family\`**: Family gatherings, Eid celebrations, family trips, milestones, and legacy archives (`Old memories (20es)`).
- **`Personal\`** *(chronological life/education eras)*:
  1. `GHSSK 2019` — High school era
  2. `Model 2020 - 2022` — Higher secondary era
  3. `VVIET 2022 - 2025` — Engineering college era (Mysuru)
  4. `Kochi 2025` — Post-college Cochin chapter
  5. `Banglore 2025 - 2026` — Early career / Bengaluru chapter
  6. `Whoami` — Personal, hometown, cousins, and solo roaming memories
  7. `Organize` — Active staging inbox (`Hangouts\`, `Mysore\`, `Snapchat\`)
- **Multi-Device Event Rule**: Keep **all captures from friends' phones** (`iPhone`, `Galaxy S23`, `Pixel`, WhatsApp/Snapchat shares) **inside the same dated event folder** alongside your own phone's captures. Never split an event by camera model—only separate files when GPS/time proves a distinct sub-event.

---

## 1. Maximum-Data Pre-Organization Discovery (Read-Only)

1. **Load Pre-Computed Catalogs**:
   - Auto-discover the latest `reports/folders index *.json` and `reports/folders tree *.txt` for $O(1)$ album names, parent paths, and item counts.
   - Cross-query the latest `reports/scan full *.csv` to find **all library-wide neighbors** on the target date(s) (`date ± 1 day`) before proposing a new folder or consolidation.
2. **Run Read-Only Staging & Hash Scripts (`scripts/`)**:
   - `python d:\Projects\Pixels\scripts\cluster_report.py "Personal\Organize"` — cluster staging files by `YYYY-MM-DD` and match `±1 day` against `folders index *.json`.
   - `python d:\Projects\Pixels\scripts\hasher.py "<folder>"` — compute SHA-256 pre-hashes and spot exact byte-identical duplicates.
   - `python d:\Projects\Pixels\scripts\contact_sheet.py` — generate visual verification sheets (`1` batch at a time).
   - `python d:\Projects\Pixels\scripts\visual_search.py "<target_image>" --mode sequence --with-faces --top 15 --sheet` — find visually matching event folders (`--mode dupe` for near-duplicates, `--mode faces` for same-cast lookup).
   - `python d:\Projects\Pixels\scripts\people_query.py --route-folder "Personal\Organize"` — suggest destinations using EXIF date windows, `places.json`, and people overlap (read-only).
   - `python d:\Projects\Pixels\scripts\inspect_folder.py "<folder>"` — read-only timeline, outlier, and atom-split inspection.
3. **Tree & Storage Reports** *(when comparing local vs. cloud)*:
   ```powershell
   python d:\Projects\Pixels\local_tree_report.py "D:\RClone - Active"
   python d:\Projects\Pixels\rclone_tree_report.py "<remote>:<path>"
   python d:\Projects\Pixels\get_extensions.py "D:\RClone - Active"
   ```

---

## 2. Step-by-Step Consolidation Workflows

### A. Date-Cluster & Staging Organization (`Organize\Hangouts`, `Mysore`, `Snapchat`)
1. **Cluster by Contiguous Time + Decimal GPS (`exiftool -n`)**:
   - Group same-day or overnight files by camera sequence, time gap, and GPS proximity (e.g., separating an `8.9 km` distant fuel stop from a Gokulam hangout, or grouping Mysuru Station + KSR Bengaluru overnight train clips).
2. **Check Existing Dated Destinations First**:
   - Search `folders index *.json` for an existing album on `date ± 1 day`.
   - Always check SHA-256 against the destination folder (`0` duplicates) before proposing moves.
3. **Stage Ambiguous Video Batches (`Review - YYYY-MM-DD`)**:
   - When a date cluster contains many ambiguous clips, stage them into `Organize\Review - YYYY-MM-DD\` for manual verification, and generate contact sheets **one batch at a time** (`pixels-visual-analysis`).
4. **Canonical Folder Naming**:
   - Follow `pixels-renaming` standards (`<Place/Event> <D Mon YYYY>` or `<Place/Event> <D - D Mon YYYY>`).

### B. Resolving E7 Scattered Dates, E6 Catch-Alls & Visual Duplicates
- **E7 Scattered Dates**: Group by `date_key` in `anomaly report *.csv`; consolidate genuine outings into existing or new dated albums; leave unrelated daily snaps separate.
- **E6 Screenshot Leaks**: **Never** auto-move `Screenshot_*` files to `Screenshots\` silently. Inform the user first; if they approve keeping a screenshot in the event folder, hand off to `pixels-renaming` to **strip the `Screenshot` tag** and **ask whether to crop** UI/timing clutter.
- **Visually Identical Images & Videos**: When consolidating friend-phone captures + WhatsApp/Snapchat shares, check for visually identical pairs (same moment/duration in different encodings) via contact sheets (`pixels-visual-analysis`) and `pixels-deep-sweep` before finalizing.
- **Respect `engine/exclude_folders.json`**: Never reorganize or touch `Family\Afiya's Data` or `Family\Old memories (20es)` (dad's old archive) — keep them strictly in read-only CSV/telemetry counts.
- **E4 Mixed Non-Media / Deep Leaves**: Move `.pdf`/documents out of media folders; flatten single-file leaves after checking `folders tree *.txt`.

### C. Interactive Visual Triage (`Folderizer`)
```powershell
python d:\Projects\Pixels\folderizer\run.py
```

---

## 3. Post-Organization Codification

1. Update `engine/intended.json` for any newly created overnight, multi-day, or burst folder (`pixels-anomaly-triage`).
2. Re-run `python d:\Projects\Pixels\engine\run.py` so `folders index *.json` and `manifest.json` reflect the updated tree.
