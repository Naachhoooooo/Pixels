---
name: pixels-metadata-repair
description: >-
  Step-by-step metadata repair runbook for Project Pixels: fixing `no_date` and `no_gps` files,
  resolving QuickTime/MP4 atom splits with `-api QuickTimeUTC=1`, running `Exify` and `Metadata Sync`,
  binding Live Photos with `motion_binder.py`, and deduplicating suffix collisions with `fix_collision.py`.
---

# Project Pixels: Metadata Repair, Live Photos & Collision Resolution

Use this skill whenever repairing missing/drifted timestamps, corrupted GPS tags, Apple Live Photo pairs, or Windows/macOS duplicate filename suffixes (`(1)`, `(2)`, `- Copy`, `_1`).

Always follow [`AGENTS.md`](../../AGENTS.md): **never touch or view media files in `D:\RClone - Active` without explicit user approval**, and present every proposed command batch with SHA-256 pre-checks in an **IDE Markdown Artifact**.

---

## 1. Non-Negotiable ExifTool Standards

1. **QuickTime UTC Flag**: ALWAYS pass `-api QuickTimeUTC=1` when reading or writing `.mov`, `.mp4`, `.m4v`, or `.3gp` files so `mvhd` / `mdhd` UTC container atoms convert cleanly to local timezone (`+05:30` IST).
2. **Large File Support**: Include `-api LargeFileSupport=1` for videos $>2\text{ GB}$.
3. **SHA-256 Pre-Check**: Always record `Get-FileHash -LiteralPath "<file>" -Algorithm SHA256` before any in-place ExifTool mutation (`-overwrite_original`).
4. **Literal Paths**: Always quote paths and use `-LiteralPath` in PowerShell.

---

## 2. Step-by-Step Repair Workflows

### A. QuickTime / MP4 Atom Splits (Container vs. Apple `CreationDate`)
1. **Inspect all embedded timestamps**:
   ```powershell
   exiftool -api QuickTimeUTC=1 -s -G1 -a -time:all -api LargeFileSupport=1 "<filepath>"
   ```
2. **Diagnose**: If `[QuickTime] CreateDate` / `TrackCreateDate` shows an export/AirDrop date while `[QuickTime] CreationDate` (or sensor `DateTimeOriginal`) holds the authentic event timestamp:
3. **Propose & Execute Sync** (after user approval):
   ```powershell
   Get-FileHash -LiteralPath "<filepath>" -Algorithm SHA256
   exiftool -api QuickTimeUTC=1 -overwrite_original "-QuickTime:CreateDate=YYYY:MM:DD HH:MM:SS" "-QuickTime:ModifyDate=YYYY:MM:DD HH:MM:SS" "-Track*Date=YYYY:MM:DD HH:MM:SS" "-Media*Date=YYYY:MM:DD HH:MM:SS" -api LargeFileSupport=1 "<filepath>"
   exiftool -api QuickTimeUTC=1 -s -G1 -time:all "<filepath>"
   ```

### B. Recovering `no_date` Files (`reports/scan no date *.csv`)
Prioritize evidence sources in this order:
1. **Filename Timestamp**: Extract from `PXL_YYYYMMDD_HHMMSS`, `IMG_YYYYMMDD_HHMMSS`, `VID_YYYYMMDD_HHMMSS`, `IMG-YYYYMMDD-WA*`, or `Screenshot_YYYYMMDD-HHMMSS`.
   ```powershell
   exiftool -api QuickTimeUTC=1 "-AllDates<filename" "<filepath>"
   ```
2. **Sibling Sequence Interpolation**: Sort the folder by camera sequence (`IMG_XXXX`) and interpolate between verified neighbors, using **Exify** (`Run Exify.cmd` -> `exify/app.py`) or **Metadata Sync** (`Run MetadataSync.cmd` -> `metadata sync/app.py`).
3. **Folder Window Noon Fallback**: Only when exact time cannot be recovered and the event date is certain, write `"YYYY:MM:DD 12:00:00"` and document it in `intended.json`.

### C. Corrupted / Outlier GPS Cleanup (`E3 Geolocation`)
1. Verify against `scan full *.csv` whether the GPS coordinate is genuinely corrupted (e.g. wrong continent / 1,800 km jump in 20 minutes) vs. a legitimate multi-city trip or stale cell-tower cache.
2. Confirm which file has the bad GPS (note: for impossible travel pairs `[file_A -> file_B]`, either `file_A` or `file_B` can be the outlier!).
3. Strip only verified bad GPS tags after user approval:
   ```powershell
   Get-FileHash -LiteralPath "<filepath>" -Algorithm SHA256
   exiftool -gps:all= "<filepath>"
   ```

### D. Duplicate & Suffix Collisions (`fix_collision.py`)
1. **Always start with dry-run** (zero disk mutations):
   ```powershell
   python d:\Projects\Pixels\fix_collision.py "D:\RClone - Active\<TargetFolder>" --dry-run
   ```
2. Present the 2-stage BLAKE2b hash comparison in an artifact:
   - **Byte-identical duplicate**: Move duplicate to a quarantine folder (never `Remove-Item` blindly).
   - **Unique file with `(2)` / `_1` suffix**: Strip suffix after verifying base filename is vacant.

### E. Apple Live Photo -> Google/Samsung Motion Photo (`motion_binder.py`)
1. Preview or bind a folder of `.HEIC`/`.JPG` + `.MOV` pairs into unified backup outputs (never overwrite originals in place):
   ```powershell
   python d:\Projects\Pixels\motion_binder.py "<source_folder>" --dest "<dest_folder>" --format jpeg --include-standalone
   ```

---

## 3. Verification

Re-run `python d:\Projects\Pixels\engine\metadata_scanner.py` (or full `run.py`) and verify:
- `Corrupted / Unread` remains `0`.
- Target files move from `scan no date *.csv` into `has_date` with proper timezone offsets.
