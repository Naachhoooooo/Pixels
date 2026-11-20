---
name: pixels-engine-rules
description: Project Pixels rules for memory library curation, 6 anomaly engines, dynamic scan CSVs, and safety.
---

# Project Pixels: Memory Library & Anomaly Engine Rules

Operational principles, forensic rules, safety protocols, and data contracts for **Project Pixels** (curating memories primarily in `D:\RClone - Active`).

---

## 1. Prime Directives: Safety, Approval & Privacy

### 1.1 Never Touch Anything Without Explicit Approval
- **Zero Assumptions**: Never guess intent or proceed with modifications based on assumptions.
- **Strict Approval Gate**: Never move, rename, delete, touch, or write metadata to any file or folder unless **each specific operation or curated batch is explicitly reviewed and approved by the user**.
- **Action Presentation Protocol**: Always clearly present proposed changes before touching anything:
  - Source path vs. Destination path
  - Current metadata / filename vs. Proposed change
  - Exact command(s) to be executed
- **Zero Data Loss Guarantee**: Never delete media files (`Remove-Item`). All operations must be non-destructive, using quarantine/isolation directories or metadata updates.

### 1.2 Step-by-Step Execution for Universal Gallery Sorting
- **The Ultimate Goal**: Curate a forensically reliable set of memories achieving **flawless chronological and spatial sorting across modern gallery platforms (Google Photos, Immich, Apple Photos, Synology Photos, etc.)**.
- **Extra-Precise Standards**: Sorting depends strictly on valid embedded timestamps (`DateTimeOriginal`, QuickTime `CreateDate`), proper timezone offsets (`-api QuickTimeUTC=1`), and coherent event windows. Execute step-by-step; never bulk-edit blindly.

### 1.3 Strict Privacy Guardrails: Media Viewing Restricted
- **Do Not View Media Unless Explicitly Approved**: The assistant must **NEVER** view, preview, render, or inspect image or video files (e.g., via `view_file` on binary media, thumbnails, or image rendering tools) unless the user has explicitly requested or approved viewing that specific media file.
- **Confirm Before Viewing**: Never assume approval to inspect personal memories. If visual inspection is genuinely required to disambiguate an issue, explicitly confirm first.
- **Metadata-First Operations**: Perform all forensic analysis, sorting, and diagnostic work strictly through metadata, scan CSVs, ExifTool stdout, file attributes, and directory structures.

### 1.4 Strict Separation: Data in Artifacts, Explanation in Chat
- **Data Strictly in Artifacts**: All datasets, forensic rosters, metadata tables, file path listings, diffs, and PowerShell command blocks must reside exclusively inside a dedicated **IDE Markdown Artifact**.
- **Chat Strictly for Conversation & Explanation**: The chat must be reserved strictly for natural pair-programming dialogue, conceptual explanations, analytical reasoning, and requesting approvals. Never paste data dumps, path rosters, or scripts directly into chat.
- **Side-by-Side Workflow**: The chat provides context and next steps with a clickable link to the artifact; the artifact holds scannable tables, checklists (`- [ ]`), and remediation proposals for review.

---

## 2. System Architecture & The 7 Engine Modules

Pipeline located in `c:\Users\Nachoo\Downloads\pixels\engine`:

| Module | Core Function & Responsibility | Outputs / Artifacts |
| :--- | :--- | :--- |
| **1. `metadata_scanner.py`** | High-throughput metadata extraction via persistent ExifTool daemon (`-stay_open`). Classifies files into `has_date`, `no_date`, `corrupted`, or `missing`. | `reports/scan_full_*.csv`, `scan_no_date_*.csv`, `scan_no_gps_*.csv`, `scan_summary_*.txt` |
| **2. `scan_cache.py`** | Scan fingerprint cache `(path, size, mtime_ns)` with BLAKE3 / SHA-256. Bypasses ExifTool re-runs on unchanged files. | `cache/anomaly/scan_manifest.json` |
| **3. `anomaly_engine.py`** | Vectorized forensic analysis engine evaluating the 6 detection engines (E1–E6 + E7). Deduplicates with SHA-1 anomaly IDs and suppresses false positives. | `reports/anomaly_report *.csv` |
| **4. `html_generator.py`** | Interactive Analyst Console dashboard compiler with cached thumbnails (`cache/anomaly/`) and `pixels://` protocol execution. | `reports/anomaly_report *.html` |
| **5. `folder_verification.py`** | Cryptographic verification engine computing SHA-256 tree fingerprints for media folders against baseline. | `reports/folder verification *.html`, updates `manifest.json` |
| **6. `heatmap.py`** | Library Risk Treemap visualizer using Plotly. $\text{Score} = (10 \times \text{High}) + (5 \times \text{Medium}) + (1 \times \text{Low/Info})$. | `reports/heatmap *.html` |
| **7. `folder_indexer.py`** | Instant folder catalog & hierarchy tree generator. Pre-computes event windows, EXIF spans, and item counts for $O(1)$ lookups. | `reports/folders_index.json`, `folders_tree.txt`, `folders_tree.json` |

> **Pipeline Orchestrator (`run.py`)**: Sequentially cleans previous reports, checks `Downloads` for newer `triage_state.json` and `manifest.json`, discovers the newest scan CSV via `locate_newest_scan()`, executes `folder_indexer.py`, and runs the full pipeline end-to-end.

---

## 3. The 6 Anomaly Detection Engines (Forensic Analysis Rules)

Strictly follow the detection logic and thresholds of `anomaly_engine.py`:

### E1: Temporal Drift Engine
- **Principle**: True capture date must match folder chronological window (`DD Mon YYYY`, `YYYY - YYYY`, `D - D Mon YYYY`, `DD.MM.YYYY`, `YYYY`).
- **Logic**: Compares EXIF date (`dt`) with folder window `[folder_start, folder_end]`.
- **Severity**: `High` ($> 30$d outside window), `Medium` ($> 2$d), `Low` ($\le 2$d).
- **Remediation**: Check `find_matching_event_folder()`. If matching event exists ($\le 14$d or shared parent), offer **Option A**: Move file (`Move-Item -LiteralPath ...`). Offer **Option B**: Rewrite EXIF to match folder (`exiftool [-api QuickTimeUTC=1] "-AllDates=YYYY:MM:DD 12:00:00"`).

### E2: Filename + Burst Engine
- **Principle**: Camera filenames (`PXL_`, `IMG_`, `VID_`, `DSC_`, `*-WA*`) reflect capture time. Discrepancies indicate re-exports or clock drift.
- **Logic**: Filename date vs EXIF date conflict $\ge 2$d (`Medium`) or $> 60$d (`High`). Bursts: $\ge 8$ files in a folder sharing the exact same second (`info`).
- **Remediation**: **Option A**: Rename from EXIF (`exiftool [-api QuickTimeUTC=1] "-FileName<DateTimeOriginal" -d "%Y%m%d_%H%M%S%%-c.%%e"` or `QuickTime:CreateDate`). **Option B**: Rewrite EXIF from filename (`exiftool [-api QuickTimeUTC=1] "-AllDates<filename"`).

### E3: Geolocation Engine
- **Principle**: Photos in an event folder should share geographic proximity.
- **Logic**: DBSCAN ($\epsilon = 100\text{ km}$). Noise points (`-1`) $\rightarrow$ `High`; minority clusters $\rightarrow$ `Medium`. Impossible Travel: consecutive files in same folder with distance $\ge 10\text{ km}$ and speed $> 900\text{ km/h}$ $\rightarrow$ `High`.
- **Remediation**: Strip corrupted GPS tags via `exiftool -gps:all= "<filepath>"`.

### E4: Folder Structure Engine
- **Principle**: Balanced directory density and clean event boundaries.
- **Logic**: Thin folders (file count log-normal $z$-score $< -1.5$, `Low`). Deep leaf (single-file leaf at depth $> 4$, `Low`). Mixed content (non-media mixed with $> 5$ media items, `Medium`). Overlapping windows (sibling folders overlapping $> 7$d, `Medium`).
- **Remediation**: Consolidate thin folders; move non-media files to document storage.

### E5: Metadata Integrity Engine
- **Principle**: 3-Way verification of Filename Date, Folder Date Window, and EXIF Date.
- **Logic**: Score 2 (Filename $\neq$ EXIF $\neq$ Folder) $\rightarrow$ `High`. Score 1 (Single conflict) $\rightarrow$ `Low`/`Medium`. Batch-Export Fingerprint: $\ge 5$ files sharing exact same second timestamp $\rightarrow$ `Medium`.
- **Remediation**: Score 2: rewrite EXIF from filename. Score 1: rename filename or move folder.

### E6: Sequence & Gap Engine
- **Principle**: Event folders have continuous timelines. Breaks suggest generic catch-all folders.
- **Logic**: Catch-all: folders spanning $> 180$d with $\ge 3$ gaps of $\ge 14$d (`Medium`, excludes whitelisted names like `camera roll`, `gallery`, `dcim`). Screenshot leak: screenshots inside camera roll ($\ge 5$ camera media items, `Low`).
- **Remediation**: Split catch-all folders into discrete event albums; isolate screenshots.

*(Extension E7 Scattered Dates)*: Aggregates media files sharing capture day scattered across $> 1$ generic folder (`PG`, `College`, `Hangouts`, `Whatsapp Media`, etc.) and suggests consolidation.

---

## 4. Scan CSV & Fast Folder Catalog Protocols

### Dynamic Discovery of `reports/scan_full_*.csv`
- Always discover the **latest scan CSV** by sorting `reports/scan_full_*.csv` by modification time descending. Never hardcode timestamps.
- **12 Schema Columns**: `filepath`, `filename`, `folder`, `extension`, `category`, `status`, `DateTimeOriginal`, `MediaCreateDate`, `CreateDate`, `GPSDateStamp`, `GPSPosition`, `error_message`.
- **EXIF Date Priority**: $\text{DateTimeOriginal} \rightarrow \text{MediaCreateDate} \rightarrow \text{CreateDate} \rightarrow \text{GPSDateStamp}$. Null / sentinel values rejected: `0000:00:00`, `1904:01:01`, `1970:01:01`, or years $< 1980$.

### Fast Folder Catalog & Tree Indexes (`folders_index.json` & `folders_tree.txt`)
- **`reports/folders_index.json`**: Pre-indexed flat catalog mapping every folder path to its leaf name, parent, depth, inferred event window, actual EXIF spans, and item counts for instant $O(1)$ lookups and collision checks.
- **`reports/folders_tree.txt` & `.json`**: Pre-computed visual tree structure of the full library hierarchy for checking parent/child boundaries and fragmentation.
- **Auto-Updating**: Refreshed automatically during Stage 2.5 of `run.py` via `folder_indexer.py`.

---

## 5. Triage State & Exclusion Governance

1. **Persistent Triage State (`engine/triage_state.json`)**: Any finding marked `"status": "false-positive"` is suppressed during anomaly runs. Never re-flag suppressed anomaly IDs.
2. **Folder Exclusions (`engine/exclude_folders.json`)**: Explicitly ignored paths (e.g. `Family\Afiya's Data`, `Family\Old memories (20es)`). Skip during analysis.
3. **Downloads Synchronization**: `run.py` automatically imports newer `~/Downloads/triage_state*.json` and `~/Downloads/manifest*.json` into `engine/` before scanning.

---

## 6. Safe Operations & PowerShell Standards

- **Always use `-LiteralPath`**:
  ```powershell
  Move-Item -LiteralPath "D:\RClone - Active\Path [With Brackets]\File.jpg" -Destination "D:\RClone - Active\Target\"
  ```
- **Safety Pre-Check for High Severity**: Prepend SHA-256 validation before modification:
  ```powershell
  Get-FileHash -LiteralPath "<file>" -Algorithm SHA256 ; <remediation_command>
  ```
- **QuickTime UTC Flag**: Always append `-api QuickTimeUTC=1` for video formats (`.mp4`, `.mov`, `.3gp`, `.m4v`).
