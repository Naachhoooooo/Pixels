---
name: pixels-recovery-and-versions
description: >-
  Guide to `GDrive_Naachhoooooo:` versioned backups (`RClone - Live Version`,
  `RClone - Checkpoint N`, `RClone - Base Version`, `RClone - Git Version`) and
  safely locating, pulling, and verifying deleted or previous file versions to
  `~/Downloads` for manual review.
---

# Project Pixels: Versioned Backups & File Recovery (`GDrive_Naachhoooooo:`)

Use this skill when recovering files flagged as `[Delete]` during `replicator` syncs, inspecting historical snapshots on `GDrive_Naachhoooooo:`, or pulling previous versions to `~/Downloads` for manual verification.

---

## 1. Replication & Version Topology

Defined in [`replicator/config.py`](../../replicator/config.py) and [`replicator/run.py`](../../replicator/run.py):

```text
D:\RClone - Active
  │  (Local Sync)
  ▼
GDrive_Ajubmx101:RClone - Active
  │  (Full Sync — Step 1)
  ▼
GDrive_Ajubmx101:RClone - Git Version
  │  (Shared into GDrive_Naachhoooooo:)
  ▼
GDrive_Naachhoooooo:RClone - Git Version
  │  (Full Sync — Step 2)
  ▼
GDrive_Naachhoooooo:RClone - Live Version - ...
  │  (--checkpoint --apply)
  ▼
GDrive_Naachhoooooo:RClone - Checkpoint <N> - Preserved - ...
```

### Folder Roles on `GDrive_Naachhoooooo:`
- **`RClone - Git Version`**: Shared read/sync bridge folder from `GDrive_Ajubmx101:`.
- **`RClone - Live Version - <X.XXX> GB - <N> Items`**: Latest synced mirror on `GDrive_Naachhoooooo:`. If a deletion just occurred locally (`Local Sync to Ajubmx101` showing `[Delete]`) and `--full-sync` has **not** run yet, the deleted files are still preserved here.
- **`RClone - Checkpoint <N> - Preserved - <X.XXX> GB - <N> Items`**: Immutable point-in-time snapshots copied server-side from `RClone - Live Version` via `python d:\Projects\Pixels\replicator\run.py --checkpoint --apply`. Use these when a `--full-sync` has already propagated a deletion into `Live Version`.
- **`RClone - Base Version - Preserved - <X.XXX> GB - <N> Items`**: Original baseline snapshot preserved on `GDrive_Naachhoooooo:`.

> [!NOTE]
> `Live Version` and `Checkpoint` folder names dynamically embed their byte size and item count (e.g., `RClone - Live Version - 268.055 GB - 35776 Items`), so always discover the exact folder name first rather than hardcoding it.

---

## 2. Step-by-Step Recovery Workflow (Pull to `Downloads`)

### Step 1: Discover Available Versions
List top-level directories on `GDrive_Naachhoooooo:` to get the exact `Live Version` and `Checkpoint` folder names and timestamps:
```powershell
rclone lsd GDrive_Naachhoooooo:
```

### Step 2: Locate the Deleted / Target Files
Search the target version folder (starting with `RClone - Live Version - ...`, or walking backwards through `Checkpoint N` folders) using `--include` filters scoped as narrowly as possible:
```powershell
rclone lsl "GDrive_Naachhoooooo:<Version Folder>/<Subpath>" `
  --include "file1.JPG" `
  --include "file2.mp4"
```
Verify the relative path, byte size, and modification timestamp of each match before copying.

### Step 3: Copy to a Staging Folder in `Downloads`
Pull the located files to a dated staging directory in `C:\Users\<User>\Downloads\` using anchored `--include "/Subfolder/Filename"` patterns so directory context is preserved without overwriting anything in `D:\RClone - Active`:
```powershell
rclone copy "GDrive_Naachhoooooo:<Version Folder>/<Subpath>" "C:\Users\Nachoo\Downloads\Deleted_Verification_YYYY-MM-DD" `
  --include "/Mysore/IMG_5407.JPG" `
  --include "/Others/VIDEO-2025-05-24-22-39-22.mp4" `
  -v
```

### Step 4: Verify Checksum & Size Parity
Run `rclone check` with the exact same `--include` filters to confirm MD5 and byte-size parity (`0 differences found`):
```powershell
rclone check "GDrive_Naachhoooooo:<Version Folder>/<Subpath>" "C:\Users\Nachoo\Downloads\Deleted_Verification_YYYY-MM-DD" `
  --include "/Mysore/IMG_5407.JPG" `
  --include "/Others/VIDEO-2025-05-24-22-39-22.mp4"
```

### Step 5: Present Manifest & Await User Verification
1. Record the recovered file roster (source version, relative subpath, size, remote mtime, local clickable path) in an **IDE Markdown Artifact** — never paste raw path dumps into chat.
2. **Do not open or view** personal image/video files during recovery unless explicitly requested.
3. Wait for the user to manually verify the downloaded files:
   - **If confirmed intentional**: Clean up the temporary `Downloads` staging folder only when asked (`Remove-Item -LiteralPath ... -Recurse -Force`).
   - **If restoration to `D:\RClone - Active` is requested**: Present exact `Move-Item -LiteralPath` / `Copy-Item -LiteralPath` commands and SHA-256 hashes for explicit approval first.

---

## 3. Creating a New Checkpoint Snapshot

Before major reorganizations or bulk deletions, preserve the current `RClone - Live Version` state on `GDrive_Naachhoooooo:`:
```powershell
# Preview next checkpoint name and source
python d:\Projects\Pixels\replicator\run.py --checkpoint

# Create the preserved server-side checkpoint
python d:\Projects\Pixels\replicator\run.py --checkpoint --apply
```
