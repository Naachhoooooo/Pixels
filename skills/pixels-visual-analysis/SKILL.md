---
name: pixels-visual-analysis
description: >-
  Forensic visual contact-sheet generation, side-by-side comparison, and burned-in clue extraction
  for Project Pixels. Use when visually verifying candidate files against destination albums,
  inspecting video timelines (start/mid/end frames), reading Snapchat clock stickers/receipts/signs,
  or staging manual-review contact sheets in `exports/`.
---

# Project Pixels: Visual Contact-Sheet & Forensic Comparison

Visual verification bridges the gap when EXIF timestamps are missing (`no_date`), shifted (UTC vs. IST / wrong AM export), or ambiguous across same-day hangouts.

Always obey [`AGENTS.md`](../../AGENTS.md) **Strict Privacy Guardrails**:
- **NEVER** view or render personal media directly unless explicitly approved.
- **NEVER** view images inside `Confidential\` folders — audit `Confidential` strictly via metadata (`exiftool`, `scan full *.csv`, SHA-256).
- **1-Batch-at-a-Time Discipline**: Generate contact sheets for **one batch/date at a time** unless the user explicitly asks for multiple dates.
- **Attach Sheets on Visual/Timeline Questions**: Whenever answering a question about where a photo was taken, what happened during a time window, or whether candidates match an album, **generate and link a contact sheet** in the response (except `Confidential/`).
- **Keep `exports/` Clean**: After a batch is executed and verified, remove obsolete/superseded contact sheets from `d:\Projects\Pixels\exports\` so the folder never stays cluttered.

---

## 1. Contact-Sheet Generation Modes

### Mode A: Standard Folder / Candidate Contact Sheet
Use [`scripts/contact_sheet.py`](../../scripts/contact_sheet.py) for mixed image/video folders (`--date`, `--start`, `--end`, `--outliers`, `--files`, `--output`), stamping every tile with **filename + timestamp**.

### Mode B: Multi-Frame Video Strip (`start / mid / end`)
Use `python d:\Projects\Pixels\scripts\contact_sheet.py --files <videos...> --video-strips --output <name.jpg>` for `.mp4` / `.mov` batches where a single middle frame can miss quick transitions (e.g., Snapchat filter clips, car/bike rides, mall escalators), sampling **3 frames per video** (`frame 0`, `total // 2`, `total - 2`).

### Mode C: Candidate vs. Destination Side-by-Side Comparison
Whenever matching loose `Organize\` files against an existing dated album:
1. Ensure a destination contact sheet exists in `d:\Projects\Pixels\exports\Dest_<FolderName>\` (reuse if already generated).
2. Generate the candidate sheet in `d:\Projects\Pixels\exports\<YYYY-MM-DD>_<Topic>_Candidates.jpg`.
3. Inspect both side-by-side in high resolution (`MediaResolution: high`) before proposing any move or timestamp rewrite.

---

## 2. Systematic Forensic Clue Checklist

When reading a contact sheet, extract **every** visual signal and cross-check it against `scan full *.csv` and `exiftool`:

1. **Burned-In Snapchat Clock & Day Stickers**:
   - Look for vertical/horizontal Snapchat timestamps (e.g., `3:50 PM TUESDAY`, `3:34 PM WEDNESDAY`, `12:41 PM WEDNESDAY`).
   - Cross-check the day-of-week against the calendar and compare against EXIF `DateTimeOriginal`:
     - If EXIF is `07:12:05` when sticker says `12:42 PM`, EXIF was stored in **UTC** (`+05:30` = `12:42:05`).
     - If EXIF says `00:37` / `02:52 AM` when sticker or surrounding photos are daytime/evening, treat EXIF as a broken re-export timestamp.
2. **Receipts, Tickets & Store Signage**:
   - Food court / restaurant receipts (e.g., KFC Dine-In receipt timestamp `21:45:29`) anchor surrounding undated Snaps (`Chinese Wok`, table selfies) to the exact minute.
   - Highway/street signs (`K.R. Circle / Railway Station / D.C. Office`), theater posters, and mall storefronts confirm GPS/location when `GPSPosition` is missing (`-`).
3. **Clothing, Mirror, Table & Lighting Continuity**:
   - Match shirt/hoodie patterns, caps, glasses, mirror frames, table surfaces, and lighting (daylight vs. blue-hour vs. night sodium streetlamps) across `Organize` candidates and destination albums.
4. **Device & Camera Signature Correlation**:
   - Pair visual continuity with `Model` (`Pixel 3`, `iPhone XS`, `iPhone 14`, `Galaxy S23`) and `FileModifyDate` bulk-copy batches (e.g. `2024:05:23 19:06:22+05:30`).

---

## 3. Output Hygiene (`d:\Projects\Pixels\exports\`)

- Save all sheets in `d:\Projects\Pixels\exports\` with descriptive names (`YYYY-MM-DD_<Topic>.jpg` or `Dest_<Album>\`).
- Always link generated contact sheets in both the IDE Markdown Artifact and chat using clickable `file:///` links.
- Periodically clean completed sheets from `exports/` when the user requests flushing exports.
