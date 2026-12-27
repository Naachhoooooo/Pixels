---
name: pixels-deep-sweep
description: >-
  Proactive library-wide forensic sweep, 100% EXIF date coverage campaign, visual-duplicate hunting,
  and queued task/job management for Project Pixels. Use when auditing any folder or period
  autonomously, pairing CSV/JSON/ExifTool/devices.json data with contact-sheet visual analysis,
  or queuing findings to consult with the user when free.
---

# Project Pixels: Deep Sweep & 100% EXIF Date Coverage

Use this skill for **proactive, open-ended forensic sweeps** across any folder, life chapter, or the whole library—pairing maximum data (`scan full *.csv`, `scan no date *.csv`, `folders index *.json`, `devices.json`, `places.json`) with **visual contact-sheet analysis** (`pixels-visual-analysis`), and queuing actionable jobs into `pixels-pending`. *(For deep 6-phase inspection of a single dated folder, hand off to `pixels-folder-audit`.)*

Always follow [`AGENTS.md`](../../AGENTS.md): **never modify or view media in `D:\RClone - Active` without explicit user approval**, and respect **`engine/exclude_folders.json`** (`Family\Afiya's Data`, `Family\Old memories (20es)` — dad's old archive: **leave completely unbothered**, using their counts only for accurate CSV/telemetry totals).

> [!IMPORTANT]
> **Scope Boundary (`Personal\` Default)**: `pixels-deep-sweep` operates **only on `D:\RClone - Active\Personal\`** by default. **NEVER** sweep `D:\RClone - Active\Family\` unless the user explicitly approves sweeping a specific `Family\` folder.

---

## 1. Unified 5-Level Roadmap to 100% EXIF Date Coverage

Goal: Bring gallery-critical EXIF dates toward **100% coverage** step-by-step (never as a blind overnight bulk edit):

| Level | Target | Method |
| :--- | :--- | :--- |
| **Level 1: Filename Dates** | `IMG/VID-YYYYMMDD-WA*`, `Screenshot_*`, `FB_IMG_<ms>`, `recorded-<ms>`, `PHOTO/VIDEO-YYYY-MM-DD-*` | Extract date/time from filename after verifying no conflict in `scan full *.csv`. |
| **Level 2: Event & Neighbor Interpolation** | Undated clips inside dated albums (`VVIET`, `Whoami`, `Banglore`, `Model`, `GHSSK`) | Sort folder by sequence (`IMG_XXXX`) and anchor between verified neighbor timestamps. |
| **Level 3: QuickTime & Social Repairs** | `0000:00:00` `.mp4`/`.mov` (`no_date`) & UTC/wrong-AM Snapchat exports | Repair all 6 QuickTime atoms with `-api QuickTimeUTC=1` (`pixels-metadata-repair`). |
| **Level 4: Visual Clue Recovery** | Ambiguous undated files in `Organize\` or event albums | Generate contact sheets (`pixels-visual-analysis`), read Snapchat clock stickers, receipts, lighting, and match to destination albums. |
| **Level 5: Archival / Intentional Exclusions** | Legacy dumps outside `exclude_folders.json` (e.g. `Family Others`) | Consult user on approximate year/event tags or adding purely archival folders to `exclude_folders.json`. |

---

## 2. Proactive Sweep & Visual Duplicate Detection

When sweeping a folder or chapter:
1. **Cross-Check Governance & Telemetry**:
   - Skip mutations/sweeps inside `engine/exclude_folders.json` (`Afiya's Data`, `Old memories (20es)`).
   - Check `engine/devices.json` for device-specific quirks (e.g., Pixel 3 UTC filenames, iPhone QuickTime atom splits); update `devices.json` if a phone shows unreliable timestamps or GPS.
2. **Hunt Silent Inconsistencies**:
   - Unflagged `no_date` files, mixed-year outliers, UTC-vs-IST Snapchat shifts, and out-of-place screenshots (inform user before moving; offer tag-strip & crop if keeping).
3. **Detect Visually Identical Images & Videos**:
   - Look for **visually identical** pairs where the same capture exists in two encodings/crops/sources (e.g., friend's original `.HEIC`/`.MOV` alongside a WhatsApp `IMG-*-WA*` or re-encoded `.JPG`/`.MP4` with a different SHA-256) using `scripts/find_visual_dupes.py --dhash` and `scripts/visual_search.py "<target_image>" --mode dupe --scope "Personal"`.
   - Flag candidate pairs by matching capture timestamp ($\pm 5\text{ s}$ / same minute), video duration ($\pm 0.5\text{ s}$), or aspect ratio, then confirm side-by-side via a **visual contact sheet** (`pixels-visual-analysis`) before queuing for user decision.

---

## 3. Persistent Work Queue for User Consultation

Never rush or force decisions when the user is busy or focused on another batch. Log discovered tasks into the priority-tiered queue files under **`d:\Projects\Pixels\skills\pixels-pending\queues\`** (`critical_integrity.md`, `nodate_coverage.md`, `organize_clusters.md`, `visual_duplicates.md`, `screenshots_and_crops.md`, `devices_and_renames.md`) so they survive across conversations and are ready whenever the user has free time:
- **Each queued job includes**: Status (`[ ]` pending / `[x]` done), Folder/Scope, Issue Type (`no_date`, `visual-duplicate`, `screenshot-crop`, `device-quirk`, `misfiled-cluster`), File Count, Contact Sheet link (when applicable), and Suggested Action.
- **Strictly Read-Only Scripts**: Use `scripts/` (`nodate_campaign.py`, `find_visual_dupes.py`, `visual_search.py`, `cluster_report.py`, `inspect_folder.py`, `device_scanner.py`, `hasher.py`, `contact_sheet.py`, `health_check.py`) **only for read-only analysis**. All actual file/metadata edits require explicit user approval and reviewed PowerShell `.ps1` execution.
- Present queued items **one batch at a time** when the user asks what's next or has time to review.
