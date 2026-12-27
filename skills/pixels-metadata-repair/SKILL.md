---
name: pixels-metadata-repair
description: >-
  Step-by-step metadata repair runbook for Project Pixels: fixing `no_date` and `no_gps` files,
  resolving QuickTime/MP4 atom splits with `-api QuickTimeUTC=1`, writing all 6 video date atoms,
  handling Snapchat UTC-vs-IST & GPS stripping policies, running `Exify` and `Metadata Sync`,
  binding Live Photos with `motion_binder.py`, and deduplicating collisions with `fix_collision.py`.
---

# Project Pixels: Metadata Repair, Live Photos & Collision Resolution

Use this skill whenever repairing missing/drifted timestamps, timezone offsets, GPS tags, Apple Live Photo pairs, or duplicate suffixes.

Always follow [`AGENTS.md`](../../AGENTS.md): **never touch or view media files in `D:\RClone - Active` without explicit user approval**, and present every proposed command batch with SHA-256 pre-checks in an **IDE Markdown Artifact**.

---

## 1. Non-Negotiable ExifTool & PowerShell Standards

1. **QuickTime UTC Flag**: ALWAYS pass `-api QuickTimeUTC=1` when reading or writing `.mov`, `.mp4`, `.m4v`, or `.3gp` files so `mvhd` / `mdhd` UTC container atoms convert cleanly to local timezone (`+05:30` IST).
2. **Large File Support**: Include `-api LargeFileSupport=1` for video operations.
3. **Never Use Inline `-Command '...'` With Nested Quotes**: Write multi-file PowerShell mutations to a `.ps1` script in `scratch/` and execute via `powershell -NoProfile -ExecutionPolicy Bypass -File "<script.ps1>"` with `-LiteralPath` and `Get-FileHash -Algorithm SHA256`.
4. **Policy for Social / Snapchat Files**:
   - Gallery apps sort primarily by **`DateTimeOriginal` / `QuickTime:CreateDate` + `+05:30` offset + `FileModifyDate`**.
   - **Always write clean EXIF/QuickTime dates & `+05:30` offsets** to Snapchat exports, and **check `Organize\Snapchat\` `.mp4`s for `-05:30` UTC splits** (`UserData:DateTimeOriginal` / `XMP` in UTC vs. `QuickTime:CreateDate` in `+05:30` IST).
   - **Strip any unwanted/synthetic GPS** (`exiftool -P -overwrite_original_in_place "-GPS:all="`) unless the user explicitly asks to attach venue GPS.
   - **Verify timing visually via contact sheets** (`pixels-visual-analysis`), especially when a Snapchat clip was saved as `VIDEO-YYYY-MM-DD-HH-MM-SS.mp4` (where the filename reflects the save date rather than the capture date).
5. **Device Registry & Read-Only Scripts (`engine/devices.json`, `scripts/`)**:
   - Check `engine/devices.json` for known phone quirks (UTC filenames, QuickTime splits, GPS drops), and update it periodically whenever a new device is encountered or found unreliable (`scripts/device_scanner.py`).
   - Use `scripts/nodate_campaign.py`, `scripts/inspect_folder.py`, and `scripts/hasher.py` strictly for read-only diagnostics.
   - Leave folders in `engine/exclude_folders.json` (`Afiya's Data`, `Old memories (20es)`) untouched.

---

## 2. Step-by-Step Repair Workflows

### A. Images (`JPG` / `HEIC` / `PNG`) — Timestamp & Timezone Sync
```powershell
exiftool -overwrite_original_in_place `
    "-DateTimeOriginal=YYYY:MM:DD HH:MM:SS" `
    "-CreateDate=YYYY:MM:DD HH:MM:SS" `
    "-ModifyDate=YYYY:MM:DD HH:MM:SS" `
    "-OffsetTimeOriginal=+05:30" "-OffsetTimeDigitized=+05:30" "-OffsetTime=+05:30" `
    "-FileModifyDate=YYYY:MM:DD HH:MM:SS+05:30" "<filepath>"
```
- When EXIF is already valid (`20240904_195430.heic`) but `FileModifyDate` reflects a later bulk copy, sync only filesystem time:
  ```powershell
  exiftool "-FileModifyDate<DateTimeOriginal" "<filepath>"
  ```

### B. Videos (`MP4` / `MOV` / `M4V`) — QuickTime Atom Splits & `no_date` Repair
1. **Inspect all embedded timestamps**:
   ```powershell
   exiftool -api QuickTimeUTC=1 -api LargeFileSupport=1 -s -G1 -a -time:all "<filepath>"
   ```
2. **Repair all 6 QuickTime date atoms + `FileModifyDate`** (only after user approval):
   ```powershell
   exiftool -api QuickTimeUTC=1 -api LargeFileSupport=1 -overwrite_original_in_place `
       "-QuickTime:CreateDate=YYYY:MM:DD HH:MM:SS" "-QuickTime:ModifyDate=YYYY:MM:DD HH:MM:SS" `
       "-TrackCreateDate=YYYY:MM:DD HH:MM:SS" "-TrackModifyDate=YYYY:MM:DD HH:MM:SS" `
       "-MediaCreateDate=YYYY:MM:DD HH:MM:SS" "-MediaModifyDate=YYYY:MM:DD HH:MM:SS" `
       "-FileModifyDate=YYYY:MM:DD HH:MM:SS+05:30" "<filepath>"
   ```
3. **Copy Verified Venue GPS to Video** *(only when explicitly requested)*:
   ```powershell
   exiftool -P -api LargeFileSupport=1 -overwrite_original_in_place -TagsFromFile "<ref_photo>" `
       "-Keys:GPSCoordinates<GPSPosition" "-UserData:GPSCoordinates<GPSPosition" "<filepath>"
   ```

### C. Recovering `no_date` & Shifted Files (`scan no date *.csv`)
Prioritize evidence sources in this order:
1. **Filename Timestamp**: Extract from `PXL_YYYYMMDD_HHMMSS` (UTC -> `+05:30`), `IMG_YYYYMMDD_HHMMSS`, `VID_YYYYMMDD_HHMMSS`, or `VIDEO-YYYY-MM-DD-HH-MM-SS`.
2. **Burned-In Visual Clues** *(handoff to `pixels-visual-analysis`)*: Snapchat clock/day stickers (`3:50 PM TUESDAY`) and receipts (`21:45:29`) override broken export timestamps (`00:37`/`02:52` AM) or UTC-shifted EXIF (`07:12:05` -> `12:42:05+05:30`).
3. **Library-Wide Neighbor Sequence**: Query `reports/scan full *.csv` to anchor between adjacent camera shots (`IMG_XXXX`) or `FileModifyDate` bulk batches.
4. **Interactive Tools**: Use **Exify** (`Run Exify.cmd` -> `exify/app.py`) or **Metadata Sync** (`Run MetadataSync.cmd` -> `metadata sync/app.py`) for visual batch syncing.

### D. GPS Forensics (`E3 Geolocation` & Multi-Location Splits)
1. Extract decimal GPS with `exiftool -n` (`GPSLatitude`, `GPSLongitude`) to verify physical distance between clusters (e.g., separating an `8.9 km` distant fuel stop from a Gokulam hangout).
2. Strip verified bad GPS tags only after user approval:
   ```powershell
   Get-FileHash -LiteralPath "<filepath>" -Algorithm SHA256
   exiftool -P -overwrite_original_in_place "-GPS:all=" "<filepath>"
   ```

### E. Live Photos & Collision Deduplication
- **Live Photo Motion Binding** (`motion_binder.py`):
  ```powershell
  python d:\Projects\Pixels\motion_binder.py "<source_folder>" --dest "<dest_folder>" --format jpeg --include-standalone
  ```
- **Suffix Collision Dry-Run** (`fix_collision.py`):
  ```powershell
  python d:\Projects\Pixels\fix_collision.py "D:\RClone - Active\<TargetFolder>" --dry-run
  ```

---

## 3. Verification

Verify every modified file directly with `exiftool -api QuickTimeUTC=1 -s -G1 -DateTimeOriginal -CreateDate -OffsetTimeOriginal -FileModifyDate -GPSPosition`, and re-run `python d:\Projects\Pixels\engine\run.py` after major batches to confirm `Corrupted = 0` and target files leave `scan no date *.csv`.
