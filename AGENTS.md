# Project Pixels — Centralized Operational Manual & Rules

**Project Pixels** is a forensic memory curation, metadata repair, synchronization, and library verification suite for **`D:\RClone - Active`**, rooted at **`d:\Projects\Pixels`**.

---

## 1. Prime Directives: Safety, Approval & Privacy

### 1.1 Never Touch Media Without Explicit Approval
- **Zero Assumptions**: Never guess user intent or modify files/folders based on assumptions.
- **Strict Approval Gate**: Never move, rename, delete, touch, or write metadata to any media file or folder in `D:\RClone - Active` unless **each specific operation or curated batch is explicitly reviewed and approved by the user**.
- **Action Presentation Protocol**: Always present proposed changes before touching anything:
  - Source path vs. Destination path
  - Current metadata / filename vs. Proposed change
  - Exact PowerShell command(s) to execute
- **Zero Data Loss Guarantee**: Never delete media files (`Remove-Item`). All operations must be non-destructive, using quarantine/isolation directories or reversible metadata updates.

### 1.2 Step-by-Step Execution for Universal Gallery Sorting
- **Ultimate Goal**: Curate a forensically reliable memory library achieving **flawless chronological and spatial sorting across modern gallery platforms** (Google Photos, Immich, Apple Photos, Synology Photos).
- **Precision Standards**: Sorting depends on valid embedded timestamps (`DateTimeOriginal`, QuickTime `CreateDate`), proper timezone offsets (`-api QuickTimeUTC=1`), and coherent event windows. Execute step-by-step; never bulk-edit blindly.

### 1.3 Strict Privacy Guardrails (Media Viewing Restricted)
- **Do Not View Media Unless Explicitly Approved**: Never view, preview, render, or inspect personal image or video files unless the user has explicitly requested or approved viewing that specific file.
- **Confirm Before Viewing**: Never assume approval to inspect personal memories. If visual inspection is genuinely needed to disambiguate an issue, explicitly confirm first.
- **Metadata-First Operations**: Perform all forensic analysis, sorting, and diagnostics strictly through metadata, scan CSVs, ExifTool stdout, file attributes, and directory structures.

### 1.4 Strict Separation: Data in Artifacts, Explanation in Chat
- **Data Strictly in Artifacts**: All datasets, forensic rosters, metadata tables, file path listings, diffs, and PowerShell command blocks must reside exclusively inside a dedicated **IDE Markdown Artifact**.
- **Chat Strictly for Conversation & Explanation**: Reserve chat for natural pair-programming dialogue, conceptual explanations, analytical reasoning, and requesting approvals. Never paste raw data dumps, path rosters, or bulk command scripts directly into chat.
- **Side-by-Side Workflow**: Chat provides context, findings summary, and next steps with clickable links to the artifact; the artifact holds scannable tables, checklists (`- [ ]`), and remediation proposals for review.

---

## 2. Unified Workspace Architecture (`d:\Projects\Pixels`)

### 2.1 Core Forensic Pipeline (`engine/`)
Run end-to-end via `python d:\Projects\Pixels\engine\run.py` (or `Workflow.cmd`).

| Module | Core Function & Responsibility | Outputs / Artifacts |
| :--- | :--- | :--- |
| **`metadata_scanner.py`** | Persistent ExifTool daemon (`-stay_open`) extraction classifying `has_date`, `no_date`, `corrupted`, `missing`. | `reports/scan full *.csv`, `scan no date *.csv`, `scan no gps *.csv`, `scan summary *.txt` |
| **`scan_cache.py`** | Fingerprint cache `(path, size, mtime_ns)` with BLAKE3 / SHA-256 to skip unchanged files. | `engine/data/scan_manifest.json` |
| **`anomaly_engine.py`** | Vectorized forensic analysis across E1–E7 with SHA-1 anomaly IDs, `intended.json`, `excluded.json`, and `triage_state.json`. | `reports/Anomaly Report - Findings.csv` |
| **`html_generator.py`** | Interactive Analyst Console dashboard compiler with integrated Top-100 Risk Heatmap, cached thumbnails (`cache/thumbnails/`), and `pixels://` protocol actions. | `reports/Anomaly Report - Dashboard.html` |
| **`folder_indexer.py`** | Pre-computes folder catalog, hierarchy tree, event windows, EXIF spans, and item counts for $O(1)$ lookups. | `reports/folders index *.json`, `folders tree *.txt`, `folders tree *.json` |
| **`folder_verification.py`** | Computes SHA-256 tree fingerprints per folder against baseline state. | `reports/folder verification *.html`, updates `engine/manifest.json` |
| **`run.py`** | Orchestrator: cleans old reports, auto-imports newer `triage_state*.json` & `manifest*.json` from `~/Downloads`, runs Stages 1–4. | Full report bundle in `reports/` |
| **`registry/`** | Windows `pixels://` protocol handler (`pixels_handler.ps1`, `Install Protocol.cmd`). Restricted to `D:\RClone - Active`. | Desktop action bridge from HTML dashboard |

### 2.2 Companion Apps & CLI Utilities

| Component | Path | Purpose |
| :--- | :--- | :--- |
| **Exify** | `exify/app.py` (`Run Exify.cmd`) | PyWebView desktop UI for folder EXIF verification, single-file EXIF editing, date syncing, and contact sheets. |
| **Metadata Sync** | `metadata sync/app.py` (`Run MetadataSync.cmd`) | Flask web UI for inspecting and synchronizing media EXIF/QuickTime timestamps. |
| **Folderizer** | `folderizer/run.py` | Local/LAN swipe-based web app for sorting catch-all/unorganized folders into event directories. |
| **iOS Syncer** | `ios syncer/` (`ios-syncer` CLI) | Read-only AFC/HouseArrest iPhone media & document sync over USB/Wi-Fi with SQLite WAL delta tracking and Live Photo pairing. |
| **Replicator** | `replicator/run.py` | Async RClone local/cloud mirror, sync, and deduplication engine (`--local-sync`, dedupe workflows). |
| **Motion Binder** | `motion_binder.py` | Binds Apple Live Photo pairs (`.HEIC`/`.JPG` + `.MOV`) into Google/Samsung Motion Photos with XMP metadata. |
| **Collision Fixer** | `fix_collision.py` | Detects & resolves duplicate suffixes (`(1)`, `(2)`, `- Copy`, `_1`) using 2-stage BLAKE2b hashing and dry-run previews. |
| **Tree & Storage Tools** | `local_tree_report.py`, `rclone_tree_report.py`, `get_extensions.py`, `gdrive_ownership_inspector.py` | Directory size/hash tree reports, extension telemetry, and Google Drive non-owned file auditing. |
| **Vision & People Analysis** | `engine/vision_store.py`, `engine/face_indexer.py`, `scripts/people_query.py`, `scripts/visual_search.py` | **Standalone** InsightFace (`buffalo_l`) cache & perceptual visual search (`--mode faces`, `--with-faces`, `--people`) for read-only analysis; **not wired** into `engine/run.py` or `anomaly_engine.py`. |
| **Launchers** | `Workflow.cmd`, `Sorting.cmd` | Opens Windows Terminal pipeline tabs (`Engine`, `Replicator`, `Downloads`) and split Explorer triage windows. |

---

## 3. Centralized Skills Architecture (`skills/` via `.agents/skills.json`)

All procedural runbooks live in **`d:\Projects\Pixels\skills\`** and are auto-discovered via **`.agents/skills.json`**. Activate the matching skill before executing its workflow:

| Skill | Path | When to Use |
| :--- | :--- | :--- |
| **`pixels-folder-audit`** | [`skills/pixels-folder-audit/SKILL.md`](skills/pixels-folder-audit/SKILL.md) | Auditing dated event folders, QuickTime MP4 atom splits, contact sheet correlation, and codifying rules in `engine/intended.json`. |
| **`pixels-anomaly-triage`** | [`skills/pixels-anomaly-triage/SKILL.md`](skills/pixels-anomaly-triage/SKILL.md) | Triaging E1–E7 anomaly reports, diagnosing engine false positives, updating `triage_state.json`, `intended.json`, and `exclude_folders.json`. |
| **`pixels-metadata-repair`** | [`skills/pixels-metadata-repair/SKILL.md`](skills/pixels-metadata-repair/SKILL.md) | Fixing `no_date` / `no_gps` files, QuickTime UTC shifts, GPS stripping for social exports, `Exify`, `Metadata Sync`, `motion_binder.py`, and `fix_collision.py`. |
| **`pixels-renaming`** | [`skills/pixels-renaming/SKILL.md`](skills/pixels-renaming/SKILL.md) | Deterministic `Snapchat-<31bit_int>` UUID conversion, WhatsApp/generic chronological renaming, dated folder naming, and collision resolution. |
| **`pixels-visual-analysis`** | [`skills/pixels-visual-analysis/SKILL.md`](skills/pixels-visual-analysis/SKILL.md) | Contact-sheet generation (1 batch at a time, 3-frame video strips, side-by-side comparisons) and burned-in clue extraction (Snapchat stickers, receipts, signage). |
| **`pixels-intelligent-report`** | [`skills/pixels-intelligent-report/SKILL.md`](skills/pixels-intelligent-report/SKILL.md) | Intelligent multi-section `.md` visual/forensic reports embedding Staging, Suggested Destination, and conditional Same-Day contact sheets directly in IDE artifacts. |
| **`pixels-deep-sweep`** | [`skills/pixels-deep-sweep/SKILL.md`](skills/pixels-deep-sweep/SKILL.md) | Proactive visual + data sweeps, 5-level 100% EXIF date coverage campaign, visually identical duplicate detection, and queued consultation tasks. |
| **`pixels-pending`** | [`skills/pixels-pending/SKILL.md`](skills/pixels-pending/SKILL.md) | Priority-tiered pending work queues split by issue type (`critical_integrity`, `nodate_coverage`, `organize_clusters`, `visual_duplicates`, `screenshots_and_crops`, `devices_and_renames`). |
| **`pixels-library-organizer`** | [`skills/pixels-library-organizer/SKILL.md`](skills/pixels-library-organizer/SKILL.md) | Resolving E7 scattered dates and E6 catch-all folders using `Folderizer`, `folders index/tree`, `scan full *.csv`, and safe batch consolidation. |
| **`pixels-sync-and-verify`** | [`skills/pixels-sync-and-verify/SKILL.md`](skills/pixels-sync-and-verify/SKILL.md) | Running `ios syncer`, `replicator` local/cloud sync, `gdrive_ownership_inspector.py`, and cryptographic `folder_verification.py` (`manifest.json`). |
| **`pixels-recovery-and-versions`** | [`skills/pixels-recovery-and-versions/SKILL.md`](skills/pixels-recovery-and-versions/SKILL.md) | Navigating `GDrive_Naachhoooooo:` versions/checkpoints (`Live Version`, `Checkpoint N`, `Base Version`) and pulling deleted files to `Downloads` for verification. |

---

## 4. The 7 Anomaly Detection Engines (E1–E7)

1. **E1 Temporal Drift**: Compares EXIF `dt` against folder window (`[folder_start, folder_end]` + `intended.json`). `High` ($>30$d), `Medium` ($>2$d), `Low` ($\le 2$d). Suggests moving to `find_matching_event_folder()` or rewriting EXIF.
2. **E2 Filename + Burst**: Flags filename date vs. EXIF conflict ($\ge 2$d `Medium`, $>60$d `High`) and bursts ($\ge 8$ files sharing the exact second, `info`, suppressed by `allow_bursts: true`).
3. **E3 Geolocation**: DBSCAN ($\epsilon = 100\text{ km}$, `min_samples=2`) per folder (`-1` noise $\rightarrow$ `High`, minority cluster $\rightarrow$ `Medium`) + impossible travel ($\ge 10\text{ km}$ at $>900\text{ km/h}$ $\rightarrow$ `High`).
4. **E4 Folder Structure**: Thin folders (log-normal $z < -1.5$, `Low`), single-file deep leaf (`depth > 4`, `Low`), mixed non-media with $>5$ media (`Medium`), overlapping sibling windows ($>7$d, `Medium`).
5. **E5 Metadata Integrity**: 3-way Filename vs. EXIF vs. Folder check (Score 2 $\rightarrow$ `High`, Score 1 $\rightarrow$ `Low`) + batch-export shared timestamp ($\ge 5$ files at exact same second, `Medium`).
6. **E6 Sequence & Gap**: Catch-all folders ($>180$d span with $\ge 3$ gaps $>14$d, `Medium`, excluding whitelisted names) + screenshot leaks inside camera folders ($\ge 5$ camera files, `Low`).
7. **E7 Scattered Dates**: Groups same-day media scattered across $>1$ folder ($\ge 3$ files) and recommends consolidation into the primary non-generic event folder.

---

## 5. Data Contracts & Governance Protocols

### Scan CSV & Folder Catalog
- Always discover the **latest scan CSV** in `reports/` by sorting `scan full *.csv` (or `scan_full_*.csv`) by modification time descending.
- **EXIF Date Priority**: `DateTimeOriginal` $\rightarrow$ `CreateDate` $\rightarrow$ `MediaCreateDate` $\rightarrow$ `GPSDateStamp` (rejects `0000:00:00`, `1904:01:01`, `1970:01:01`, or years $<1980$).
- **Fast Folder Lookups**: Use `reports/folders index *.json` and `reports/folders tree *.txt` / `.json` for $O(1)$ hierarchy and span lookups.

### Governance Files (`engine/`)
- **`engine/intended.json`**: Declarative ground-truth overrides (`overnight_event`, `multi_day_trip`, `multi_day_event`, `single_event`, `custom_window`, `extended_event`, `event_bursts` / `allow_bursts`).
- **`engine/triage_state.json`**: Persistent Analyst Console decisions (`false-positive` suppression). Supports both `<engine_id>::<filepath>` keys and 12-char SHA-1 anomaly IDs.
- **`engine/exclude_folders.json`**: Explicitly ignored folder prefixes (e.g. `Family\Afiya's Data`, `Family\Old memories (20es)` — dad's old archive: unbothered by sweeps/edits, counted in CSV telemetry).
- **`engine/devices.json`**: Lightweight overview of encountered mobile phones and reliability notes, updated periodically when new devices are processed or found unreliable.
- **`engine/places.json`**: Geofenced landmark catalog (`name`, `lat`, `lon`, `radius_km`, `aliases`) used to resolve GPS coordinates to named places (Home, College Front/Back Gate, Sonu 3rd Year Room, etc.).
- **`engine/metrics_history.json`**: Time-series snapshots of `run.py` progress (`pending`, `missing_date`, `organize_total`, `verified_files_pct`).
- **`engine/resolved_baseline.json`**: Tracks anomaly IDs (`first_seen`, `resolved_at`) across pipeline runs.
- **`engine/data/manifest.json` & `engine/data/scan_manifest.json`**: Cryptographic folder verification baseline and ExifTool fingerprint cache.
- **`engine/data/people.json` & `cache/vision/`**: Standalone facial-identity registry (`faces.sqlite`, `face_index.npz`) used strictly by `vision_store.py`, `face_indexer.py`, `people_query.py`, and `visual_search.py` for read-only analysis (kept unwired from `engine/run.py` and `anomaly_engine.py`).
- **Downloads Sync**: `run.py` automatically imports newer `~/Downloads/triage_state*.json` and `~/Downloads/manifest*.json` into `engine/` before scanning.

---

## 6. Safe Operations & PowerShell Standards

- **Always use `-LiteralPath`** on all PowerShell file operations (prevents wildcard bugs on `[...]` brackets):
  ```powershell
  Move-Item -LiteralPath "D:\RClone - Active\Path [With Brackets]\File.jpg" -Destination "D:\RClone - Active\Target\"
  ```
- **SHA-256 Pre-Check for High Severity / Mutations**:
  ```powershell
  Get-FileHash -LiteralPath "<file>" -Algorithm SHA256 ; <remediation_command>
  ```
- **QuickTime UTC Flag**: Always pass `-api QuickTimeUTC=1` when reading or writing video timestamps (`.mp4`, `.mov`, `.3gp`, `.m4v`), plus `-api LargeFileSupport=1` for large video files.
- **Scripted Multi-File Mutations**: Write multi-file PowerShell mutations to a `.ps1` file in `scratch/` and execute via `-File` rather than inline `-Command '...'` with nested quotes.
