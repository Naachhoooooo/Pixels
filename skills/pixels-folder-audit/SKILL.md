---
name: pixels-folder-audit
description: >-
  Forensic methodology and step-by-step procedures for auditing, verifying, cross-examining, and remediating dated event folders in Project Pixels (D:\RClone - Active). Use whenever inspecting dated folders, cross-examining outlier files, detecting QuickTime MP4 atom splits, correlating contact sheets, aligning multi-day trips or overnight hangouts, stripping duplicate suffixes, or codifying intent in engine/intended.json.
---

# Project Pixels: Forensic Folder Audit & Verification Skill

This skill codifies the complete, forensically rigorous methodology developed for **Project Pixels** to inspect, audit, verify, and remediate dated event folders in `D:\RClone - Active`.

The ultimate objective is achieving **flawless chronological and spatial sorting across modern gallery platforms** (Google Photos, Apple Photos, Immich, Synology Photos) while strictly preserving file integrity, data safety, and personal privacy.

---

## 1. Prime Directives & Safety Protocols

Always adhere strictly to the Project Pixels Prime Directives:

1. **Strict Approval Gate (Zero Assumptions)**:
   - **NEVER** move, rename, delete, touch, or write metadata to any file or folder without explicit, itemized user review and approval.
   - Present every proposed action in an IDE Markdown Artifact with:
     - Source path vs. Destination path
     - Current metadata / filename vs. Proposed change
     - Exact PowerShell command(s) to execute
2. **Zero Data Loss Guarantee**:
   - Never run `Remove-Item` on media files. All operations must be non-destructive (relocation, metadata update, or isolation).
   - Prepend SHA-256 hash checks (`Get-FileHash -LiteralPath ... -Algorithm SHA256`) before and after any modification.
3. **Strict Privacy Guardrails (Media Viewing Restricted)**:
   - **NEVER** view, render, or inspect image or video files (e.g. via `view_file` or browser rendering) unless the user has explicitly requested or approved viewing that specific media file.
   - Conduct all forensic diagnostics strictly through metadata, scan CSVs, ExifTool stdout, file attributes, and visual contact sheets stamped with metadata.
4. **Strict Separation of Data & Dialogue**:
   - All data rosters, diffs, tables, and command blocks reside in dedicated **IDE Markdown Artifacts**.
   - Chat is reserved strictly for conversation, conceptual explanation, analytical reasoning, and requesting approvals.
5. **QuickTime UTC Standard**:
   - **ALWAYS** append `-api QuickTimeUTC=1` to any ExifTool command reading or writing QuickTime/MP4 video files (`.mp4`, `.mov`, `.3gp`, `.m4v`).
   - Container `CreateDate` and `ModifyDate` are stored in UTC on disk; omitting this flag leads to erroneous local/UTC shifts (e.g. 5h30m in IST).
6. **Literal Paths & `.ps1` Scripts in PowerShell**:
   - **ALWAYS** use `-LiteralPath` for all PowerShell commands (`Move-Item`, `Rename-Item`, `Get-Item`, `Get-FileHash`) to prevent wildcard expansion bugs on folder names with brackets `[...]`.
   - For multi-file mutations or ExifTool writes, write a `.ps1` script in `scratch/` and run `powershell -NoProfile -ExecutionPolicy Bypass -File "<script.ps1>"` instead of inline `-Command '...'` with nested quotes.
7. **Maximum-Data Cross-Examination**:
   - Always correlate folder contents against the latest `reports/scan full *.csv`, `reports/folders index *.json`, `reports/anomaly report *.csv`, and decimal GPS (`exiftool -n`) alongside contact sheets (`pixels-visual-analysis`) and naming rules (`pixels-renaming`).

---

## 2. The 6-Phase Forensic Inspection Pipeline

Whenever a folder is selected for audit or remediation, execute these 6 phases in order:

```mermaid
flowchart TD
    P1["Phase 1: Physical Survey & Density\n(Enumerate files, extensions, duplicate suffixes)"] --> P2["Phase 2: Inferred Window & Buffer\n(Parse dates, apply ±24h real-world event buffer)"]
    P2 --> P3["Phase 3: Low-Level Atom Split Check\n(ExifTool -api QuickTimeUTC=1, Apple CreationDate)"]
    P3 --> P4["Phase 4: Sequence & Contact Sheet\n(Microsecond sequence interleaving, visual triage)"]
    P4 --> P5["Phase 5: Library-Wide Cross-Examination\n(Search chronological neighbors, find misfiled clips)"]
    P5 --> P6["Phase 6: Safe Execution & Codification\n(User approval gate, SHA-256 check, intended.json)"]
```

### Phase 1: Physical Survey & File Density
- Enumerate all files, file extensions, and file sizes in the target directory.
- Detect duplicate suffix markers:
  - Patterns like ` (2)`, ` (1)`, `_1`, `-1`.
  - Check whether a base file exists without the suffix. If both exist, compare SHA-256 hashes. If identical, quarantine the duplicate; if distinct, strip the suffix after validating uniqueness.
- Classify files into camera originals (HEIC, JPG, MOV, MP4) vs. re-exports / social media clips (WhatsApp, Instagram, Telegram).

### Phase 2: Inferred Window & Buffer Calculation
- Parse the folder name into a chronological event window `[folder_start, folder_end]` using `anomaly_engine.extract_folder_window()`.
- Real outings do not terminate at 23:59:59. Apply an automatic **$\pm 24$-hour buffer window**:
  - Friday night dinner/party extending to 04:00 AM Saturday morning is physically contiguous.
  - Multi-day road trips returning at 03:30 AM are contiguous.
- Partition files into:
  - **In-Window / Within Buffer**: Naturally part of the event.
  - **Outliers ($> 24$h outside)**: Require forensic investigation in Phase 3–5.

### Phase 3: Low-Level ExifTool & QuickTime Atom Split Extraction
For any video file (`.mov`, `.mp4`) flagged as an outlier:
- Run low-level ExifTool extraction:
  ```powershell
  exiftool -api QuickTimeUTC=1 -s -G1 -a -time:all -api LargeFileSupport=1 "<filepath>"
  ```
- **The QuickTime Atom Split Phenomenon**:
  - Apple iPhones record video with multiple internal timestamps:
    1. Container header atom (`moov.mvhd` / `CreateDate`)
    2. Video track header atom (`trak.mdia.mdhd` / `TrackCreateDate`)
    3. Apple UserData / Keys atom (`com.apple.quicktime.creationdate` / `CreationDate`)
    4. Sensor EXIF atom (`DateTimeOriginal`)
  - When a user exports, trims, AirDrops, or shares a clip via iCloud or WhatsApp, the container header (`CreateDate`) is frequently overwritten with the export/save date, but the embedded Apple `CreationDate` remains intact with the exact original shutter timestamp!
- **Remediation Pattern**:
  - If `CreationDate` matches the folder event window, rewrite container dates to match `CreationDate`:
    ```powershell
    exiftool -api QuickTimeUTC=1 -overwrite_original "-QuickTime:CreateDate=YYYY:MM:DD HH:MM:SS" "-QuickTime:ModifyDate=YYYY:MM:DD HH:MM:SS" -api LargeFileSupport=1 "<filepath>"
    ```

### Phase 4: Chronological Interleaving & Contact Sheet Correlation
- Interleave outlier files into the continuous timeline of the folder:
  - Sort all files in the folder by capture timestamp and by camera sequence numbering (e.g. `IMG_9414` $\rightarrow$ `IMG_9479`).
  - Check where the outlier's camera sequence fits. If `IMG_9397.MOV` sits numerically between `IMG_9396.MOV` (20:43) and `IMG_9401.JPG` (21:00) during the same photo session, it is forensically confirmed as part of that session.
- Visual Triage via Contact Sheets:
  - Run `scripts/contact_sheet.py` to compile tiled contact sheets stamped with timestamps, filenames, and resolution.
  - Correlate visual cues (lighting, clothing, background, subject matter) with surrounding verified files without needing to open personal media directly.

### Phase 5: Library-Wide Cross-Examination & Chronological Neighbor Matching
- If an outlier has no atom split and genuinely belongs to another date:
  - Search `D:\RClone - Active\Personal\` and `Family\` for folders whose stated or EXIF date matches the outlier's date.
  - Determine if the file is:
    - A misplaced file that belongs in another existing folder.
    - An orphaned follow-up memory that needs a new dedicated folder.
    - Part of an extended multi-day family or friend gathering.

### Phase 6: Safe Execution Protocol & Intent Codification
1. **Present Proposal in IDE Markdown Artifact**:
   - Provide a scannable table of current metadata vs. proposed metadata, SHA-256 pre-hashes, and the exact PowerShell command block.
2. **Obtain Explicit User Approval**:
   - Never execute without the user replying with confirmation.
3. **Execute Non-Destructively**:
   - Run the approved PowerShell commands with `-LiteralPath` and SHA-256 pre/post validation.
5. **Update Master Dossier**:
   - Record the cleared folder and actions in `references/library_wide_cross_examination_dossier.md`.

---

## 3. Intent Rules Schema (`engine/intended.json`)

When a folder's real-world boundary is confirmed with the user, codify it using one of these declarative schema types:

| Rule Type | When to Use | JSON Structure |
| :--- | :--- | :--- |
| `single_event` | Single-day or fixed-hours outing with explicit start/end timestamps. | `{"type": "single_event", "start": "YYYY-MM-DD HH:MM:SS", "end": "YYYY-MM-DD HH:MM:SS", "allow_bursts": true, "reason": "..."}` |
| `overnight_event` | Single outing extending past midnight into the early morning of the next day. | `{"type": "overnight_event", "extend_to": "YYYY-MM-DD 04:00:00", "reason": "..."}` |
| `multi_day_trip` | Continuous multi-day journey, vacation, or festival trip spanning multiple days. | `{"type": "multi_day_trip", "extend_to": "YYYY-MM-DD HH:MM:SS", "reason": "..."}` |
| `extended_event` | Function or life event with preparation, pre-visits, or recovery period across days/weeks. | `{"type": "extended_event", "start": "YYYY-MM-DD", "end": "YYYY-MM-DD", "reason": "..."}` |
| `custom_window` | Event named by topic or year rather than exact day (e.g. movie release date). | `{"type": "custom_window", "start": "YYYY-MM-DD", "end": "YYYY-MM-DD", "reason": "..."}` |
| `event_bursts` | Event where authentic camera rapid bursts (`_CS`, `_001`..`_090`) were fired. | `{"type": "event_bursts", "allow_bursts": true, "reason": "..."}` |

---

## 4. Reusable Scripts & Reference Links

- **Folder Verifier Script**: [`scripts/inspect_folder.py`](../../scripts/inspect_folder.py)
- **SHA-256 Pre-Hash & Collision Script**: [`scripts/hasher.py`](../../scripts/hasher.py)
- **Contact Sheet Generator**: [`scripts/contact_sheet.py`](../../scripts/contact_sheet.py)
- **Governance & Path Validator**: [`scripts/health_check.py`](../../scripts/health_check.py)
- **QuickTime Atom Splits Deep-Dive**: [`references/quicktime_atom_splits.md`](./references/quicktime_atom_splits.md)
- **Intent Rules Schema Specification**: [`references/intent_rules_schema.md`](./references/intent_rules_schema.md)
- **Master Tracking Dossier (Archived in `pixels-pending`)**: [`library_wide_cross_examination_dossier.md`](../pixels-pending/references/library_wide_cross_examination_dossier.md)

