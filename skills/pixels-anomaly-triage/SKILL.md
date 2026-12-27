---
name: pixels-anomaly-triage
description: >-
  Step-by-step triage and remediation workflow for Project Pixels anomaly reports (E1–E7).
  Use when inspecting `reports/anomaly report *.csv` or `.html`, diagnosing false positives,
  prioritizing high/medium/low findings, updating `engine/triage_state.json`, `engine/intended.json`,
  or `engine/exclude_folders.json`, or using the Analyst Console `pixels://` protocol.
---

# Project Pixels: Anomaly Triage & Engine Remediation Runbook

Use this skill whenever `python d:\Projects\Pixels\engine\run.py` finishes and you need to systematically triage, classify, and propose safe remediations using **maximum available data** across `reports/` and `engine/`.

Always follow [`AGENTS.md`](../../AGENTS.md): **never modify or view media in `D:\RClone - Active` without explicit user approval**, and put all data tables, path rosters, diffs, and PowerShell commands in an **IDE Markdown Artifact**.

---

## 1. Maximum-Data Discovery Order

Before diagnosing any single anomaly, auto-discover the **latest** artifacts in `d:\Projects\Pixels\reports\` by `LastWriteTime` descending:
1. `anomaly report *.csv` — E1–E7 findings, severities, and 12-char SHA-1 anomaly IDs.
2. `scan full *.csv` — full library metadata (`DateTimeOriginal`, `MediaCreateDate`, `CreateDate`, `GPSDateStamp`, `GPSPosition`, `status`).
3. `scan no date *.csv` & `scan no gps *.csv` — missing-metadata rosters.
4. `folders index *.json` & `folders tree *.txt` / `.json` — $O(1)$ album hierarchy, spans, and item counts (plus `scripts/inspect_folder.py` and `scripts/hasher.py` for read-only folder checks and SHA-256 pre-hashes).
5. Governance & telemetry files in `d:\Projects\Pixels\engine\`: `intended.json`, `triage_state.json`, `exclude_folders.json` (keep `Afiya's Data` & `Old memories (20es)` unbothered while keeping their CSV telemetry), `devices.json`, `places.json`, `metrics_history.json`, `resolved_baseline.json`, and `manifest.json` (excluding `people.json`).

---

## 2. Triage Order of Operations

1. **Check Governance Drift First**:
   - Stale or renamed paths in `engine/intended.json` (update keys immediately whenever a folder is renamed).
   - Newer `~/Downloads/triage_state*.json` or `manifest*.json` awaiting `run.py` auto-import.
   - Missing archival dumps in `engine/exclude_folders.json`.
2. **High Severity First (`E1 -> E3 -> E2 -> E5`)**:
   - **E1 High ($>30$d)**: Check for folder year typos, genuine misfiling (`folders index *.json`), or QuickTime atom splits (`pixels-metadata-repair`).
   - **E3 High (GPS Noise & Impossible Travel)**: Verify decimal coordinates (`exiftool -n`) and `scan full *.csv` neighbors. Distinguish stale cell-tower/GPS snaps on transit routes (`false-positive`) from genuine wrong-city outliers.
   - **E2 High / E5 High**: Cross-check camera sequence (`IMG_XXXX`), burned-in visual clues (`pixels-visual-analysis`), and `scan full *.csv` before proposing ExifTool writes or renames (`pixels-renaming`).
3. **Medium & Low Clusters**:
   - **E1 Low ($\le 2$d)**: Check if real-world outing started before midnight or extended past midnight:
     - Use **`overnight_event`** (`extend_to`) when an event extends past `23:59:59` into the next morning.
     - Use **`custom_window`** (`start` + `end` with `HH:MM:SS`) when an overnight trip **starts the evening before** the folder's stated date (e.g., `2023-01-07 21:00:00` to `2023-01-08 23:59:59`).
   - **E4 / E5 / E6 / E7**: Hand off catch-alls, screenshot leaks, and scattered dates to `pixels-library-organizer`.

---

## 3. Governance Files & `pixels://` Protocol

### `engine/intended.json`
- Keys are forward-slash paths relative to `D:\RClone - Active` (e.g. `"Personal/VVIET 2022 - 2025/Banglore 7 - 8 Jan 2023 Hashir Hashim Zain Akshay"`).
- Always include explicit timestamps (`HH:MM:SS`) on `start`/`end`/`extend_to`, optional `allow_bursts: true`, `file_count`, and a concise `reason`.
- Verify every key resolves to an existing directory under `D:\RClone - Active`.

### `engine/triage_state.json` & `pixels://`
- Supports both `<engine_id>::<filepath>` keys and 12-char SHA-1 anomaly IDs.
- Verify `engine/registry/install_pixels_protocol.ps1` if HTML dashboard buttons fail to launch actions.

---

## 4. Validation After Triage

1. Present all proposed file moves, ExifTool writes, and governance edits in an **IDE Markdown Artifact** with `- [ ]` checklists.
2. Execute only explicitly approved batches using `.ps1` scripts, `-LiteralPath`, and SHA-256 pre-checks.
3. Re-run `python d:\Projects\Pixels\engine\run.py` and `python d:\Projects\Pixels\scripts\health_check.py` to confirm targeted anomalies drop to zero and all governance JSON paths/skills remain valid.
