---
name: pixels-anomaly-triage
description: >-
  Step-by-step triage and remediation workflow for Project Pixels anomaly reports (E1–E7).
  Use when inspecting `reports/anomaly report *.csv` or `.html`, diagnosing false positives,
  prioritizing high/medium/low findings, updating `engine/triage_state.json`, `engine/intended.json`,
  or `engine/exclude_folders.json`, or using the Analyst Console `pixels://` protocol.
---

# Project Pixels: Anomaly Triage & Engine Remediation Runbook

Use this skill whenever `python d:\Projects\Pixels\engine\run.py` finishes and you need to systematically triage, classify, and propose safe remediations for the generated `reports/anomaly report *.csv`.

Always follow the Prime Directives in [`AGENTS.md`](../../AGENTS.md): **never modify or view media in `D:\RClone - Active` without explicit user approval**, and put all data tables, path rosters, diffs, and PowerShell commands in an **IDE Markdown Artifact**.

---

## 1. Triage Order of Operations

Always work top-down by **signal-to-noise ratio** and **severity**:

1. **Locate Latest Report**:
   Sort `d:\Projects\Pixels\reports\anomaly report *.csv` and `scan full *.csv` by `LastWriteTime` descending. Never hardcode report timestamps.
2. **Check Governance Drift First**:
   Before blaming media files, check whether findings are caused by:
   - Stale or missing paths in `engine/intended.json` (folders renamed or moved on disk).
   - Unmatched keys in `engine/triage_state.json` (decisions exported from the HTML Analyst Console).
   - Missing folders in `engine/exclude_folders.json` (e.g. archival data dumps that shouldn't be scanned).
3. **Triage High Severity First (E1 -> E3 -> E2 -> E5)**:
   - **E1 High ($>30$d drift)**: Check whether the folder name has a typo (e.g. wrong year), the files belong to another existing event folder (`find_matching_event_folder`), or a video has a QuickTime atom split (handoff to `pixels-metadata-repair`).
   - **E3 High (GPS Noise & Impossible Travel)**:
     - *Impossible travel ($\le 60$s apart on a trip)*: Usually stale GPS cache snapping during highway/train transit — verify timestamps & coordinates in `scan full *.csv`, then mark as false positive if on an active route.
     - *Single absurd coordinate (e.g. 1,800 km away in 25 min)*: Confirm which of the two files is the outlier vs. folder majority cluster! Never blindly strip GPS from the second file if the *first* file is the bad coordinate.
   - **E2 High / E5 High**: Filename vs. EXIF conflict $>60$d or 3-way conflict (`Filename != EXIF != Folder`). Cross-check camera sequence neighbors in `scan full *.csv` before proposing ExifTool writes or renames.
4. **Triage Medium & Low Clusters**:
   - **E1 Low ($\le 2$d)**: Check if real-world outing ran past midnight (`overnight_event` / `multi_day_trip` in `intended.json`).
   - **E3 Medium (Minority GPS clusters)**: Often multi-city trips (`Goa`, `Munnar`, `Mysore`, `iPhone Data` dumps) where legitimate travel spans $>100\text{ km}$. Confirm route vs. genuinely misfiled photos.
   - **E4 Folder Structure**:
     - *Mixed non-media*: Propose moving PDFs/docs out of media folders into `Documents/` or archive storage.
     - *Deep leaf / Thin folders*: Propose merging or flattening after checking `folders tree *.txt`.
     - *Overlapping siblings*: Expected for generic buckets like `Organize\Mysore` vs. `Organize\Snapchat`.
   - **E5 Batch-Export ($\ge 5$ files sharing exact second)**: Distinguish WhatsApp/Snapchat re-saves (`false-positive` in `triage_state.json`) from genuine stripped camera timestamps (`12:00:00` placeholders needing sequence interpolation).
   - **E6 Sequence & Gap**: Catch-all folders (`>180`d, `>=3` gaps) and screenshot leaks (`Screenshot_*` inside camera folders). Propose isolating screenshots or organizing catch-alls via `pixels-library-organizer`.
   - **E7 Scattered Dates**: Same-day files split across generic buckets (`PG`, `College`, `Hangouts`, `Family Others`, `Organize\*`). Group by `date_key` and hand off to `pixels-library-organizer`.

---

## 2. Governance Files & Safe Updates

### `engine/intended.json`
- Keys are forward-slash paths relative to `D:\RClone - Active` (e.g. `"Personal/VVIET 2022 - 2025/Chamundi 7 Oct 2023"`).
- Always provide explicit `start`/`end` with timestamps (`HH:MM:SS`) for `single_event`, `custom_window`, and `extended_event`, and `extend_to` (`YYYY-MM-DD HH:MM:SS`) for `overnight_event` and `multi_day_trip`.
- Verify every key exists on disk under `D:\RClone - Active` before committing rules.

### `engine/triage_state.json` & Analyst Console (`pixels://`)
- Decisions exported from `anomaly report *.html` download to `~/Downloads/triage_state*.json` and are auto-imported on the next `python run.py`.
- Both `<engine_id>::<filepath>` keys and 12-char SHA-1 anomaly IDs can represent false-positive suppressions.
- Ensure the `pixels://` protocol handler (`engine/registry/install_pixels_protocol.ps1`) is installed when using one-click open/execute actions from the HTML dashboard; it enforces that all targets reside inside `D:\RClone - Active`.

---

## 3. Validation After Triage

1. Present all proposed file moves, ExifTool writes, `intended.json` edits, and `triage_state.json` updates in an **IDE Markdown Artifact** with `- [ ]` checklists.
2. Execute only explicitly approved batches using `-LiteralPath` and SHA-256 pre-checks.
3. Re-run `python d:\Projects\Pixels\engine\run.py` and confirm the targeted anomaly IDs drop to zero without introducing new drift.
