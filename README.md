# Project Pixels

**Forensic media curation, metadata verification, and anomaly detection suite for personal photo & video libraries.**

Built around `D:\RClone - Active` to ensure reliable chronological and spatial sorting across gallery platforms (Google Photos, Immich, Apple Photos, Synology Photos).

---

## Core Pipeline (`engine/`)

Run the end-to-end metadata extraction, E1–E7 anomaly detection, cryptographic folder verification, and HTML reporting pipeline:

```powershell
python engine/run.py
```

### Common Flags

| Flag | Description |
| :--- | :--- |
| `--scan-dir DIR` | Root directory to scan (default: `D:\RClone - Active`) |
| `--output-dir DIR` | Output directory for CSV, JSON, and HTML reports (default: `reports/`) |
| `--rotate-cache` | Regenerate thumbnail caches with fresh random video frames |
| `--thumbnail-repair` | Verify cached thumbnails, build missing ones, and repair corrupt/undersized entries |
| `--fresh-metadata` | Bypass `scan_manifest.json` cache and re-extract metadata for all files |
| `--gap-hours HOURS` | Hour threshold for E6 sequence breaks (default: `4.0`) |
| `--workers N` | Concurrent ExifTool worker count |
| `-v`, `--verbose` | Enable debug logging across all pipeline stages |

### Pipeline Stages & Outputs

1. **Metadata Extraction (`metadata_scanner.py`)** — Persistent ExifTool `-stay_open` workers with `scan_cache.py` fingerprinting (`cache/anomaly/scan_manifest.json`). Emits `scan full *.csv`, `scan no date *.csv`, `scan no gps *.csv`, and `scan summary *.txt`.
2. **Anomaly Detection (`anomaly_engine.py`)** — Evaluates seven forensic engines (`E1`–`E7`) with deterministic SHA-1 finding IDs, governance rules (`intended.json`, `places.json`, `exclude_folders.json`), and false-positive suppression (`triage_state.json`).
3. **Catalog & Cryptographic Verification (`folder_indexer.py`, `folder_verification.py`)** — Builds O(1) folder hierarchy indexes (`folders index *.json`, `folders tree *`) and tracks SHA-256 folder manifests (`engine/manifest.json`) with an interactive verification UI (`folder verification *.html`).
4. **Visual Dashboards (`html_generator.py`, `heatmap.py`)** — Compiles the interactive Analyst Console (`anomaly report *.html`) with cached previews and `pixels://` desktop actions, alongside a library risk treemap (`heatmap *.html`).

---

## Anomaly Engines (`E1`–`E7`)

- **E1 Temporal Drift** — Flags EXIF timestamps outside folder date ranges and suggests matching albums.
- **E2 Filename + Burst** — Detects filename-vs-EXIF mismatches and continuous shooting bursts.
- **E3 Geolocation** — Identifies DBSCAN spatial outliers (`places.json`) and impossible travel speeds.
- **E4 Folder Structure** — Flags thin folders, deep single-file leaves, mixed documents, and overlapping sibling windows.
- **E5 Metadata Integrity** — Cross-checks filename, folder, and EXIF dates plus identical batch-export timestamps.
- **E6 Sequence Break** — Detects multi-gap catch-all directories and screenshots inside camera rolls.
- **E7 Scattered Dates** — Surfaces same-day media fragmented across multiple folders.

---

## Companion Apps & Utilities

| Component | Path | Purpose |
| :--- | :--- | :--- |
| **Exify** | `exify/app.py` (`Run Exify.cmd`) | Desktop UI for folder EXIF checks, date syncing, and single-file inspection |
| **Metadata Sync** | `metadata sync/app.py` (`Run MetadataSync.cmd`) | Desktop UI for inspecting and syncing EXIF/QuickTime timestamps |
| **Folderizer** | `folderizer/run.py` | Swipe-based web UI for sorting `Organize\` catch-all folders |
| **iOS Syncer** | `ios syncer/` (`ios-syncer`) | Read-only AFC/HouseArrest iPhone media sync with Live Photo pairing |
| **Replicator** | `replicator/run.py` | Async RClone local/cloud mirror, sync, and deduplication tool |
| **Motion Binder** | `motion_binder.py` | Combines Apple Live Photo pairs (`.HEIC`/`.JPG` + `.MOV`) into Motion Photos |
| **Collision Fixer** | `fix_collision.py` | Safely resolves `(1)` / `- Copy` duplicate suffixes using BLAKE2b hashing |
| **Health Check** | `scripts/health_check.py` | Read-only validator for governance JSONs, disk paths, and skills |

---

## Prerequisites & Safety

- **Requirements:** Python 3.10+, `exiftool` and `ffmpeg` available on `PATH` (for thumbnail extraction).
- **Non-Destructive Workflow:** Pipeline scans and dashboards read media metadata without modifying files. Generated remediation commands use `-LiteralPath` and `pixels://` actions remain scoped to `D:\RClone - Active`.
- **Governance Validation:** Run `python scripts/health_check.py` to verify `engine/*.json` integrity and disk path references.
