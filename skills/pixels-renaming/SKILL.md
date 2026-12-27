---
name: pixels-renaming
description: >-
  Professional file and folder renaming runbook for Project Pixels (`D:\RClone - Active`). Use when
  converting Snapchat GDPR export UUIDs (`YYYY-MM-DD_<UUID>-main.*`) into native `Snapchat-<31bit_int>.*`
  names, cleaning WhatsApp/generic filenames (`VIDEO-*`, `recorded-*`, UUIDs) to chronological timestamps,
  standardizing dated event folder names for `anomaly_engine.py`, or resolving suffix collisions with
  `fix_collision.py`.
---

# Project Pixels: File & Folder Renaming Standards

Consistent, deterministic filenames and folder names ensure flawless sorting across **Google Photos, Apple Photos, Immich, and Synology Photos**, while keeping `anomaly_engine.py` (`E1`, `E2`, `E5`) accurate.

Always follow [`AGENTS.md`](../../AGENTS.md): **never rename any file or folder in `D:\RClone - Active` without explicit user approval**, and present Source → Proposed Name, SHA-256 pre-hashes, and exact PowerShell (`Rename-Item -LiteralPath`) in an **IDE Markdown Artifact**.

---

## 1. Golden Rules of Renaming

1. **Incremental, Turn-by-Turn Renaming**: Never run a sudden library-wide bulk rename across all folders. Rename messy exports (`PHOTO-YYYY-MM-DD-HH-MM-SS.jpg`, `YYYY-MM-DD_<UUID>-main.jpg`, etc.) **only when that specific date or folder has its turn** during processing.
2. **Preserve Authentic Camera & AirDrop Stems**: Never rename native camera originals (`PXL_YYYYMMDD_HHMMSS*`, `IMG_XXXX.*`, `20250505_203909.heic`, `DSC_*`) or harmless **AirDrop UUID files** (`63DFDC03-DBBE-45A3-BB02-80C5A4BDF4CB.jpg`). Keep AirDrop UUID names intact unless the user explicitly asks to rename them.
3. **Never Collide & Pre-Hash**: Always verify the target filename does not already exist in the destination folder and record SHA-256 pre-hashes (`python d:\Projects\Pixels\scripts\hasher.py "<folder>"`) before proposing a rename.
4. **Use `-LiteralPath` in PowerShell**: Always run `Rename-Item -LiteralPath "<full_src>" -NewName "<new_basename>"`.
5. **Update Governance Keys on Folder Rename**: Whenever a dated folder is renamed, immediately check and update matching keys in `engine/intended.json` and `engine/exclude_folders.json`.

---

## 2. File Naming Patterns

### A. Snapchat GDPR Export UUIDs → Native `Snapchat-<digits>.*`
- **Why native files look like `Snapchat-559588846.jpg`**:
  Android Snapchat saves Snaps to the Camera Roll using a random **positive 31-bit integer** (`0` to `2,147,483,647`, i.e., `2^31 - 1`) — not a timestamp or sequence counter.
- **GDPR/Memories Export format**: `YYYY-MM-DD_<UUID>-main.jpg` / `.mp4` (e.g. `2022-12-21_66ecb341-a4fd-a930-8c83-b0aeb01a9ed7-main.jpg`).
- **Deterministic Conversion Rule**:
  Compute a deterministic 31-bit positive integer from the UUID via CRC32 (`& 0x7FFFFFFF`, bumping `< 100_000_000` by `+ 1_000_000_000` if needed for 9–10 digit consistency), and verify zero collision in the target folder:
  ```python
  import os, zlib
  uuid_str = "66ecb341-a4fd-a930-8c83-b0aeb01a9ed7"
  num = zlib.crc32(uuid_str.encode("utf-8")) & 0x7FFFFFFF
  if num < 100_000_000:
      num += 1_000_000_000
  new_name = f"Snapchat-{num}.jpg"
  ```
- **Metadata Pairing & Visual Timing**:
  - Pair every `Snapchat-<digits>.*` rename with accurate `DateTimeOriginal` / `QuickTime:CreateDate` (`+05:30` IST) and `FileModifyDate`; **do not inject synthetic GPS** into Snapchat files unless explicitly requested by the user.
  - All files in `Personal\Organize\Snapchat\` are Snapchat exports; iOS-saved `VIDEO-YYYY-MM-DD-HH-MM-SS.mp4` / `PHOTO-*` files in `Organize\Others\` or `Hangouts\` can also be Snapchat exports whose filename reflects the **save date**, not the capture date.
  - Always verify timing visually on **contact sheets** (`pixels-visual-analysis`) against same-day/event neighbors before finalizing EXIF dates or destination moves.

### B. WhatsApp (`PHOTO-*` / `VIDEO-*`), Screen Recordings & Generic Exports → Chronological Names
For messy re-exports (`PHOTO-2025-06-08-13-32-36.jpg`, `VIDEO-2025-05-24-22-39-22.mp4`, `recorded-1652673788565.mp4`) **when their date/folder is being processed**:
1. Determine the verified capture timestamp (`YYYYMMDD_HHMMSS`) from ExifTool, contact-sheet correlation, or sequence neighbors.
2. Rename cleanly to match the folder style:
   - **`YYYYMMDD_HHMMSS.<ext>`** (preserving extension case consistency).
   - If multiple clips share the same minute/second, increment seconds (`+1s`) deterministically in sequence order.
3. **Leave AirDrop UUIDs (`63DFDC03-...-B0C5A4BDF4CB.jpg`) untouched** unless explicitly requested — they are harmless.

### C. Screenshots (`Screenshot_*`) — Tag Stripping & Crop Prompt
- **Do NOT auto-move** screenshots to `Screenshots\` without informing the user first.
- If the user approves keeping a screenshot inside an event/album folder:
  1. **Strip the `Screenshot_*` tag/prefix** from the filename (e.g., `Screenshot_20241007_044308_Gallery.jpg` → `20241007_044308.jpg`).
  2. **Ask the user if they want it cropped** (e.g., removing top status-bar timing, battery icons, or navigation clutter).

### D. Duplicate & Visually Identical Collisions (`fix_collision.py`)
Windows/cloud syncs often create `IMG_1234 (1).JPG`, `IMG_1234 - Copy.JPG`, or `IMG_1234_1.JPG`.
1. Always preview first:
   ```powershell
   python d:\Projects\Pixels\fix_collision.py "D:\RClone - Active\<TargetFolder>" --dry-run
   ```
2. Check 2-stage BLAKE2b / SHA-256 hashes:
   - **Byte-identical**: Quarantine the suffixed duplicate (never `Remove-Item`).
   - **Distinct content**: Strip the suffix only if the base name is vacant; otherwise assign a clean sequential suffix.

---

## 3. Dated Event Folder Naming Standards

`anomaly_engine.py` parses folder windows automatically from folder names. Follow these canonical formats:

| Event Type | Canonical Folder Name | Examples |
| :--- | :--- | :--- |
| **Single-Day Event** | `<Place/Event> <D Mon YYYY>` | `Gokulam 5 May 2025`, `Nexus 22 Nov 2022`, `Good Morning Mysore 21 Dec 2022` |
| **Multi-Day / Overnight** | `<Place/Event> <D - D Mon YYYY>` | `Banglore 7 - 8 Jan 2023 Hashir Hashim Zain Akshay`, `Munnar 4 - 6 July 2024` |
| **Named Sub-Group** | `<Event> <D Mon YYYY> (<Context>)` | `University Festival 9 Oct 2023`, `Kuttappi Hair Cutting 24 May 2025` |
| **Review Staging** | `Organize\Review - YYYY-MM-DD` | Temporary manual verification bucket inside `Personal\Organize\` |

---

## 4. Verification Checklist

- [ ] No existing file overwritten or collided in destination.
- [ ] `E2 Filename/EXIF` and `E5 Metadata Integrity` show `0` new conflicts between filename date and EXIF date.
- [ ] Any renamed folder path updated in `engine/intended.json` (if present).
