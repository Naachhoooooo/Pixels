---
name: pixels-sync-and-verify
description: >-
  End-to-end device ingestion, RClone replication/deduplication, Google Drive ownership auditing,
  and cryptographic folder verification (`manifest.json`) for Project Pixels.
  Use when running `ios syncer`, `replicator`, `gdrive_ownership_inspector.py`, or `folder_verification.py`.
---

# Project Pixels: Sync, Replication & Cryptographic Verification

Use this skill for device ingestion (`ios syncer`), local/cloud mirroring and deduplication (`replicator`), Google Drive ownership checks, and cryptographic folder verification (`engine/folder_verification.py` & `engine/manifest.json`).

---

## 1. Device Ingestion (`ios syncer`)

Read-only extraction of photos, videos, Live Photos, and Apple Files app documents over USB (`usbmuxd`) or Wi-Fi TLS without mutating iOS databases:
- CLI entrypoint: `ios-syncer` (package in `d:\Projects\Pixels\ios syncer\`).
- Supports `--motion-photo` live binding, `HouseArrest` document extraction, and transactional SQLite WAL delta tracking (`sync_catalog.db`).
- Always verify newly ingested folders by running `python d:\Projects\Pixels\engine\run.py` before sorting them into `D:\RClone - Active`.

---

## 2. Mirroring & Cloud Deduplication (`replicator`)

Located in `d:\Projects\Pixels\replicator\`:
- **Local Sync**:
  ```powershell
  python d:\Projects\Pixels\replicator\run.py --local-sync
  ```
  (Or launch the full 3-tab terminal workspace via `Workflow.cmd`.)
- **Cloud Deduplication**:
  Always run with `--dry-run` first to preview RClone dedupe actions before any live apply.
- **Google Drive Ownership Audit**:
  Check for shared/unowned files in a Google Drive remote before syncing or deduplicating:
  ```powershell
  python d:\Projects\Pixels\gdrive_ownership_inspector.py --remote "<remote>:" --email "<your_email>" --tree
  ```

---

## 3. Cryptographic Folder Verification (`manifest.json`)

Stage 4 of `engine/run.py` runs `engine/folder_verification.py`:
1. Computes SHA-256 tree fingerprints across all media folders in `D:\RClone - Active` and updates `engine/manifest.json` (`cache`-accelerated by `(size, mtime)`).
2. Automatically detects moved/renamed folders when an exact SHA-256 tree fingerprint disappears from an old path and appears at a new path (`migrated_from`).
3. Generates `reports/folder verification *.html`.

### Governance & Skill Integrity Pre-Check
Run `python d:\Projects\Pixels\scripts\health_check.py` to validate `engine/data/*.json`, verify every `intended.json` and `excluded.json` directory exists on disk, and verify `skills/*/SKILL.md` frontmatter before or after pipeline runs.

### Completing Verification (`0 of N` -> `100%`)
If `run.py` reports `Verified end folders: 0 of 430 folders — 0%`:
1. Open the latest `reports/folder verification *.html` in your browser.
2. Audit and mark clean/finalized folders as **Verified** in the dashboard UI.
3. Export the updated **`manifest.json`** from the dashboard into `~/Downloads/`.
4. On the next `python d:\Projects\Pixels\engine\run.py`, `run.py` automatically imports the newer `~/Downloads/manifest*.json` into `engine/manifest.json` and preserves verification status across runs (flagging `needs_reverification: true` only if a folder's cryptographic fingerprint later changes).
