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

### Mode D: Perceptual Visual & Facial Similarity Search (`visual_search.py` + `people_query.py`)
Use [`scripts/visual_search.py`](../../scripts/visual_search.py) (`pHash` + `dHash` + 48-D CIE Lab color-structure vector in `cache/similarity/visual_index.npz`, optionally paired with InsightFace embeddings in `cache/vision/face_index.npz`) when locating matching scenes, people, outfits, or duplicate re-encodes across the library:
- **Find same-scene / same-event matches**: `python d:\Projects\Pixels\scripts\visual_search.py "<target_image>" --mode sequence --top 15 --sheet`
- **Find same-person / same-cast matches (across lighting & outfits)**: `python d:\Projects\Pixels\scripts\visual_search.py "<target_image>" --cached-only --mode faces --top 15 --sheet`
- **Hybrid scene + face search filtered to specific people**: `python d:\Projects\Pixels\scripts\visual_search.py "<target_image>" --cached-only --mode sequence --with-faces --people "Ajmal,Hashir" --all-people`
- **Find near-duplicates / WhatsApp compressions**: `python d:\Projects\Pixels\scripts\visual_search.py "<target_image>" --mode dupe --scope "Personal\VVIET 2022 - 2025"`
- **Identify faces or query by person (`people_query.py`)**: `python d:\Projects\Pixels\scripts\people_query.py --who "<target_image>"` or `--people "Ajmal,Hashir" --all`
- **Refresh visual index only**: `python d:\Projects\Pixels\scripts\visual_search.py --index-only`

### Mode C: Artifact-Embedded Visual Analysis Report (Default for Manual Review)
Use **[`pixels-intelligent-report`](../pixels-intelligent-report/SKILL.md)** for the full multi-section `.md` report template and conditional trigger matrix (Staging/Candidate + Suggested Destination + conditional Same-Day Context sheets embedded directly inside `<appDataDir>\brain\<conversation-id>\sheets\` rather than `exports/`).

---

## 2. Systematic Forensic Clue Checklist

When reading a contact sheet, extract **every** visual signal and cross-check it against `scan full *.csv` and `exiftool`:

1. **Burned-In Snapchat Cues, Filters & Clock/Day Stickers**:
   - Recognize **Snapchat exports** on contact sheets via translucent horizontal caption bars, Snapchat emojis/Bitmoji, AR/color filters, vertical `480x848` / `720x1280` re-encodes, and burned-in clock/day stickers (e.g., `3:50 PM TUESDAY`, `12:41 PM WEDNESDAY`).
   - Treat `Personal\Organize\Snapchat\` files as Snapchat exports, and note that iOS-saved `VIDEO-YYYY-MM-DD-HH-MM-SS.mp4` / `PHOTO-*` files may also be Snapchat exports whose filename reflects the **save date**, not the capture date.
   - Cross-check the day-of-week / lighting / event neighbors against EXIF `DateTimeOriginal`:
     - If EXIF is `07:12:05` when sticker says `12:42 PM` (or `UserData:DateTimeOriginal` is `-05:30` behind `QuickTime:CreateDate`), EXIF was stored in **UTC** (`+05:30` = `12:42:05`).
     - If EXIF or filename says `00:37` / `02:52 AM` when sticker or surrounding photos are daytime/evening, treat it as a broken re-export/save timestamp and align EXIF + filename (`Snapchat-<digits>.*`) to the visually verified event window.
2. **Receipts, Tickets & Store Signage**:
   - Food court / restaurant receipts (e.g., KFC Dine-In receipt timestamp `21:45:29`) anchor surrounding undated Snaps (`Chinese Wok`, table selfies) to the exact minute.
   - Highway/street signs (`K.R. Circle / Railway Station / D.C. Office`), theater posters, and mall storefronts confirm GPS/location when `GPSPosition` is missing (`-`).
3. **Clothing, Mirror, Table & Lighting Continuity**:
   - Match shirt/hoodie patterns, caps, glasses, mirror frames, table surfaces, and lighting (daylight vs. blue-hour vs. night sodium streetlamps) across `Organize` candidates and destination albums.
4. **Device & Camera Signature Correlation**:
   - Pair visual continuity with `Model` (`Pixel 3`, `iPhone XS`, `iPhone 14`, `Galaxy S23`) and `FileModifyDate` bulk-copy batches (e.g. `2024:05:23 19:06:22+05:30`).

---

## 3. Output Hygiene

- Prefer embedding sheets directly inside the **IDE Markdown Artifact** (`<appDataDir>\brain\<conversation-id>\sheets\`) for one-stop manual review.
- When `d:\Projects\Pixels\exports\` is used, clean obsolete/superseded sheets after batch execution so `exports/` never stays cluttered.
