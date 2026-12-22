---
name: pixels-library-organizer
description: >-
  Step-by-step workflow for resolving E7 Scattered Dates, E6 catch-all folders, E4 thin/mixed/overlapping
  structures, and organizing uncategorized buckets in `D:\RClone - Active` using `Folderizer`,
  `folders index *.json`, `folders tree *.txt`, `local_tree_report.py`, and `rclone_tree_report.py`.
---

# Project Pixels: Library Organization & Catch-All Consolidation

Use this skill when addressing **E7 Scattered Dates**, **E6 Sequence & Gap (catch-all folders & screenshot leaks)**, **E4 Folder Structure**, or bulk-sorting unorganized staging folders (`Organize/`, `Hangouts/`, `College/`, `PG/`, `Family Others/`).

Always follow [`AGENTS.md`](../../AGENTS.md): **present every folder move, creation, or split in an IDE Markdown Artifact and wait for explicit user approval before executing any `Move-Item`**.

---

## 1. Pre-Organization Discovery (Read-Only)

1. **Load the Pre-Computed Catalog & Tree**:
   - Inspect the latest `reports/folders index *.json` and `reports/folders tree *.txt` to see existing dated albums, parent paths, and item counts in $O(1)$ without re-walking disk.
2. **Generate Fresh Tree Reports When Comparing Local vs. Cloud**:
   - Local tree with optional hashes:
     ```powershell
     python d:\Projects\Pixels\local_tree_report.py "D:\RClone - Active"
     ```
   - RClone remote tree:
     ```powershell
     python d:\Projects\Pixels\rclone_tree_report.py "<remote>:<path>"
     ```
   - Extension & storage telemetry:
     ```powershell
     python d:\Projects\Pixels\get_extensions.py "D:\RClone - Active"
     ```

---

## 2. Step-by-Step Consolidation Workflows

### A. Resolving E7 Scattered Dates
E7 flags dates where $\ge 3$ files from the same calendar day (`YYYYMMDD`) live across multiple folders (especially generic catch-alls like `PG`, `College`, `Hangouts`, `Snapchat`, `Organize\*`, `Family Others`).
1. Group E7 records in `reports/anomaly report *.csv` by `date_key` and list every source folder + file count + GPS cluster.
2. **Check Existing Dated Destinations**:
   - Search `folders index *.json` for an existing dated album matching that date (or $\pm 1$ day).
   - If a matching event folder already exists (e.g. `VVIET 2022 - 2025\Chamundi 7 Oct 2023`), propose consolidating companion files into it.
   - If all files sit in generic folders and clearly represent a distinct outing (same date + contiguous time + shared GPS), propose creating a canonical dated folder (`<Location/Event> <D Mon YYYY>`) under the right parent (`Personal\...` or `Family\...`).
   - If files from the same day are genuinely unrelated (e.g. random WhatsApp forwards + personal hometown photo + screenshot), recommend keeping them separate or marking the specific E7 record as a false positive / ignoring generic date overlaps.
3. **Safety Note on PowerShell Commands**:
   Always rewrite any raw E7 `Move-Item -Path` suggestions to **`Move-Item -LiteralPath`** with SHA-256 pre-checks before presenting for approval.

### B. Splitting E6 Catch-All Folders & Isolating Screenshots
1. **Screenshot Leaks (`E6 Low`)**:
   - Identify `Screenshot_*` / `Screen_Recording*` files inside camera folders.
   - Propose moving them to the appropriate `Screenshots/` bucket (`Personal\VVIET 2022 - 2025\Screenshots`, `Personal\Whoami\Screenshots`, etc.) with `-LiteralPath`.
2. **Catch-All Folders (`E6 Medium`)**:
   - Cluster files by contiguous date gaps ($\ge 3\text{ days}$) and GPS location.
   - Propose promoting dense event clusters ($\ge 5$ files) into dated event albums while keeping true ambient daily-life photos in the room/campus folder (and document ambient folders if intentional).

### C. Resolving E4 Structure Findings
- **Mixed Non-Media (`E4 Medium`)**: Move `.pdf` / document files out of media folders into `Documents/` or dedicated document archives.
- **Thin / Single-File Deep Leaves (`E4 Low`)**: Verify via `folders tree *.txt` whether the leaf should be merged up into its parent event folder.

### D. Interactive Visual Triage (`Folderizer`)
For manual swipe-based sorting of large generic folders (`Organize`, `Hangouts`, `College`), launch **Folderizer**:
```powershell
python d:\Projects\Pixels\folderizer\run.py
```
Configure target categories in `folderizer/.env` and review actions before finalizing.

---

## 3. Post-Organization Codification

After approved moves complete:
1. Update `engine/intended.json` if any newly created/consolidated folder has multi-day, overnight, or burst characteristics.
2. Re-run `python d:\Projects\Pixels\engine\run.py` so `folder_indexer.py` refreshes `folders index *.json` and `manifest.json` tracks moved folders.
