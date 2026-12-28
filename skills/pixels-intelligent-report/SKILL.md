---
name: pixels-intelligent-report
description: >-
  Intelligent, multi-section IDE Markdown Artifact (`.md`) report generator for Project Pixels
  (`D:\RClone - Active`). Use whenever analyzing staging files, date clusters, folder audits,
  or duplicate candidates for manual reading and approval—automatically selecting and embedding
  Staging/Candidate, Suggested Destination Folder, and conditional Same-Day Context contact sheets
  directly inside the `.md` report instead of dumping loose files into `exports/`.
---

# Project Pixels: Intelligent `.md` Visual & Forensic Report Standard

Use this skill whenever producing a manual-review analysis or remediation proposal for files or folders in `D:\RClone - Active`.

Always follow [`AGENTS.md`](../../AGENTS.md):
- **Data strictly in IDE Markdown Artifacts; conversation strictly in chat.**
- **Zero assumptions & explicit approval gate**: never move, rename, or alter metadata before the user approves the report.
- **Privacy hard-block**: **never** generate contact sheets or inspect images inside `Confidential\` folders (audit `Confidential\` strictly via metadata tables and SHA-256).

---

## 1. Core Design Principle: Right-Sized Visual + Forensic Context

A good manual-review report lets the user **verify everything in a single scroll** without opening Explorer, jumping to `exports/`, or reading walls of raw CSV dumps:
1. **Embed sheets inside the artifact**: Save generated contact sheets in the conversation's artifact directory (`<appDataDir>\brain\<conversation-id>\sheets\`) and embed them directly with `![Section Title](C:/.../sheet.jpg)` using forward slashes. Reserve `d:\Projects\Pixels\exports\` only when the user explicitly requests standalone files there.
2. **State the verdict before the evidence**: Start with a 2–3 line Executive Verdict and a compact Action Summary table (`File(s)` → `Suggested Destination` + `Confidence` + `Why`) before showing contact sheets and commands.
3. **Never dump redundant sheets**: Every included contact sheet must answer a distinct question (*What is this file?*, *Does it match the suggested folder?*, *What else happened on this day?*).

---

## 2. Intelligent Multi-Section Contact Sheet Matrix

Select contact-sheet sections dynamically based on the scenario:

| Scenario | Section 1: Staging / Candidate Preview | Section 2: Suggested Destination Folder Preview | Section 3: Same-Day Cross-Library Context |
| :--- | :--- | :--- | :--- |
| **A. Staging File(s) → Existing Album**<br>*(e.g. `Organize\Review*` or loose `Hangouts` file)* | **Always**. Use `--video-strips` (`start/mid/end`) for dark, short, or ambiguous `.mp4`/`.mov` clips; standard grid for photos. | **Always** when proposing an existing target (`<= 25` representative tiles from the destination folder for outfit/venue/lighting match). | **Conditional** — include **only** if `> 1` folder is active on that date, the filename has a save-date vs. capture-date conflict (`VIDEO-*`, Snapchat), or `no_date` ambiguity exists. |
| **B. Date Cluster → New Dated Folder**<br>*(e.g. `2022-12-30` or `2025-05-28` across `Organize\`)* | **Always**. Render all `Organize` candidates sorted chronologically (`--cols 5 --rows 5`) and call out any visual outliers by tile position. | **Conditional** — include **only** for sub-groups routed to *existing* folders (e.g. a midnight clip going to `Theatre 27 May 2025`). Skip for the new folder itself. | **Conditional** — include if other non-`Organize` folders hold files on that exact date (`date ± 1d`) that might overlap. |
| **C. Folder Forensic Audit / Outlier Split**<br>*(e.g. `Discover College 6 - 7 Jan 2023`, `Garuda Mall`)* | **Always**. Show the flagged outlier(s) (`--outliers` or explicit `--files`, using `--video-strips` for outlier videos). | **Always** — show `<= 25` in-window baseline tiles from the same folder to confirm or reject continuity, plus the alternative destination folder if moving an outlier out. | **Skip** when the outlier is proved to belong to the same folder (UTC/export shift) or clearly came from a different camera roll. |
| **D. Visual Duplicate / Re-Encode Triage** | **Always** — side-by-side grid pairing original `.HEIC`/`.MOV` next to suspected WhatsApp/re-encode copy with duration/resolution/size diff. | **Skip** (unless needed to decide which album retains the master). | **Skip**. |

### Smart Video & Snapchat Rules (Mandatory Checks)
- **Dark / Ambiguous Videos**: Never rely on a single frame when frame 0 is dark or indoor—run `scripts/contact_sheet.py --video-strips` so start, midpoint, and end frames appear together.
- **Snapchat Export Cues**: Flag translucent horizontal caption bars, Snapchat emojis/Bitmoji, AR/color filters, burned-in clock/day stickers, and `480x848` / `720x1280` vertical re-encodes. Treat `Organize\Snapchat\` and iOS `VIDEO-YYYY-MM-DD-HH-MM-SS.mp4` / `PHOTO-*` filenames as **save/export dates** until confirmed visually against same-day neighbors (`pixels-visual-analysis`, `pixels-renaming`).

---

## 3. Canonical `.md` Report Structure

Every generated `.md` analysis report follows this clean, scannable skeleton (omit unused optional sections):

```markdown
# <Report Title: Date / Folder / Batch>

> [!IMPORTANT]
> **Approval Required**: No files or metadata have been modified. Review the proposed actions below before approving execution.

## 1. Executive Verdict & Action Summary
- 1–2 sentence synthesis of what the batch is and any splits/outliers found.

| File / Group | Count | Current Location | Suggested Action / Destination | Confidence | Why (1-Line Evidence) |
| :--- | :---: | :--- | :--- | :---: | :--- |

## 2. Visual Evidence
### A. Staging / Candidate Preview
- 1–2 concise bullets calling out key visual cues (outfits, signage, license plates, stickers, outliers by row/col).
![Staging Preview](C:/.../sheets/staging.jpg)

### B. Suggested Destination Folder Preview — `<Target Folder>` *(omit if creating brand-new folder only)*
- 1–2 concise bullets comparing candidate cues against the destination baseline.
![Destination Preview](C:/.../sheets/dest.jpg)

### C. Same-Day Context (`YYYY-MM-DD`) *(include only when triggered by multi-folder/date ambiguity)*
- 1 concise bullet noting what else happened on this date across the library.
![Same-Day Context](C:/.../sheets/sameday.jpg)

## 3. Forensic Details, SHA-256 Pre-Hashes & Execution Plan
- [ ] Checklist of discrete proposed steps (`Create folder`, `Move`, `Repair EXIF/QuickTime`, `Rename`, `Update intended.json`).
- Compact SHA-256 table + exact PowerShell `.ps1` block (`-LiteralPath`, `-api QuickTimeUTC=1`).
```

---

## 4. Workflow Integration

1. **Discover data first (Read-Only)**: Query `reports/Scan Report - Full Library.csv`, `reports/Folder Report - Index.json`, `engine/data/places.json`, and `engine/data/devices.json`. Use `scripts/inspect_folder.py` for folder timeline/atom checks, `scripts/hasher.py` for SHA-256 pre-hashes & duplicate checks, `scripts/people_query.py` (`--who`, `--route-folder`) for cast identification, and `scripts/visual_search.py` (`--mode sequence` / `--mode dupe` / `--mode faces` / `--with-faces`) or `scripts/find_visual_dupes.py --dhash` when hunting matching scenes, people, or re-encoded duplicates.
2. **Generate only triggered sheets**: Invoke `python d:\Projects\Pixels\scripts\contact_sheet.py` into `<appDataDir>\brain\<conversation-id>\sheets\` (`--cols 5 --rows 5`, `--video-strips` for ambiguous videos).
3. **Inspect sheets at high resolution** (`read_file` with `MediaResolution: high`) before writing verdicts—never guess visual content from filenames alone.
4. **Write the `.md` artifact** (`RequestFeedback: true`) and give a **3–5 bullet conversational summary in chat** with a clickable `file:///` link to the report.
5. **Post-Approval Execution**: Run the approved `.ps1` script from `scratch/`, verify with `exiftool -api QuickTimeUTC=1`, update `intended.json` if needed, and mark `[x]` in the artifact (`RequestFeedback: false`).
