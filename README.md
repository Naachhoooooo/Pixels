<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="logo/Pixels%20White%20Logo%20background%20removed.png" />
  <source media="(prefers-color-scheme: light)" srcset="logo/Pixels%20Black%20Logo%20background%20removed.png" />
  <img alt="Project Pixels" src="logo/Pixels%20Black%20Logo%20background%20removed.png" width="260" />
</picture>

### Forensic Media Curation, Metadata Verification & Anomaly Detection Suite

*Engineered to keep large personal photo & video archives (`D:\RClone - Active`) chronologically accurate, spatially verified, and cleanly structured across Google Photos, Immich, Apple Photos, and Synology Photos.*

<p>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Platform-Windows-0078D4?style=flat-square&logo=windows&logoColor=white" alt="Windows" />
  <img src="https://img.shields.io/badge/Forensic%20Engines-E1%E2%80%93E7-6366F1?style=flat-square" alt="E1-E7 Engines" />
  <img src="https://img.shields.io/badge/Metadata-ExifTool-0F172A?style=flat-square" alt="ExifTool" />
  <img src="https://img.shields.io/badge/Thumbnails-FFmpeg-007808?style=flat-square&logo=ffmpeg&logoColor=white" alt="FFmpeg" />
  <img src="https://img.shields.io/badge/Workflow-Non--Destructive-10B981?style=flat-square" alt="Non-Destructive" />
  <a href="https://github.com/Naachhoooooo/Pixels/commits/main"><img src="https://img.shields.io/github/last-commit/Naachhoooooo/Pixels?style=flat-square&color=3B82F6" alt="Last Commit" /></a>
</p>

<p>
  <a href="#-quick-start">Quick Start</a> •
  <a href="#-pipeline-architecture">Pipeline Architecture</a> •
  <a href="#-anomaly-engines-e1e7">Anomaly Engines</a> •
  <a href="#-companion-suite">Companion Suite</a> •
  <a href="#-safety--governance">Safety &amp; Governance</a>
</p>

</div>

---

## ✨ Highlights

- **Incremental EXIF Extraction** — Persistent multi-worker `ExifTool -stay_open` scanner backed by BLAKE3/SHA-256 fingerprint caching (`scan_manifest.json`) for fast re-scans.
- **7 Forensic Anomaly Engines (`E1`–`E7`)** — Vectorized pandas & DBSCAN analysis catching date drift, burst/batch exports, GPS outliers, structural fragmentation, sequence breaks, and scattered albums.
- **Cryptographic Folder Verification** — Per-folder SHA-256 manifests (`manifest.json`) detecting added, modified, or missing media with interactive diff modals.
- **Interactive Analyst Console** — Standalone HTML dashboards featuring historical telemetry trends, thumbnail previews, triage state persistence, risk heatmaps, and scoped `pixels://` desktop actions.
- **Non-Destructive by Design** — Reads archives without mutating media; exports copy-ready `-LiteralPath` PowerShell commands with SHA-256 pre-checks for manual review.

---

## 🧭 Pipeline Architecture

```mermaid
flowchart LR
    A["1. Metadata Scanner\n(metadata_scanner.py + scan_cache.py)"] --> B["2. Anomaly Engine E1–E7\n(anomaly_engine.py)"]
    B --> C["3. Catalog & SHA-256 Verify\n(folder_indexer.py + folder_verification.py)"]
    C --> D["4. Dashboards & Heatmap\n(html_generator.py + heatmap.py)"]
```

| Stage | Module(s) | Outputs (`reports/`) |
| :--- | :--- | :--- |
| **1. Metadata Extraction** | `engine/metadata_scanner.py`, `engine/scan_cache.py` | `scan full *.csv`, `scan no date *.csv`, `scan no gps *.csv`, `scan summary *.txt` |
| **2. Forensic Analysis** | `engine/anomaly_engine.py` | `anomaly report *.csv` |
| **3. Indexing & Verification** | `engine/folder_indexer.py`, `engine/folder_verification.py` | `folders index *.json`, `folders tree *`, `folder verification *.html` |
| **4. Visual Compilation** | `engine/html_generator.py`, `engine/heatmap.py` | `anomaly report *.html`, `heatmap *.html` |

---

## 🚀 Quick Start

### Prerequisites

- **Python 3.10+** (`pandas`, `numpy`, `python-dateutil`, `scikit-learn`, `typer`, `rich`, `Pillow`, `plotly`)
- **ExifTool** (`exiftool` on `PATH`)
- **FFmpeg** (`ffmpeg` on `PATH` for video frame thumbnails)

### Run the Pipeline

```powershell
# Standard incremental run (uses metadata & thumbnail caches)
python engine/run.py

# Refresh thumbnails with new random video frames
python engine/run.py --rotate-cache

# Verify and repair missing/corrupt thumbnails only
python engine/run.py --thumbnail-repair

# Full metadata re-extraction bypassing scan_manifest.json
python engine/run.py --fresh-metadata
```

<details>
<summary><strong>All CLI Options (<code>python engine/run.py --help</code>)</strong></summary>

| Option | Default | Description |
| :--- | :--- | :--- |
| `--scan-dir DIR` | `D:\RClone - Active` | Root media directory to scan |
| `--output-dir DIR` | `reports/` | Destination directory for generated reports |
| `--anomaly-report FILE` | Auto-timestamped CSV | Custom output path for the anomaly CSV report |
| `--rotate-cache` | `False` | Clear thumbnail caches and regenerate fresh previews |
| `--thumbnail-repair` | `False` | Verify required thumbnails and create/repair missing entries |
| `--fresh-metadata` | `False` | Re-extract metadata across the full library |
| `--gap-hours HOURS` | `4.0` | Hour gap threshold for E6 sequence break detection |
| `--exiftool PATH` | `exiftool` | ExifTool executable name or full path |
| `--workers N` | Auto | Concurrent ExifTool worker processes |
| `-v`, `--verbose` | `False` | Enable debug logging across all pipeline stages |

</details>

---

## 🔎 Anomaly Engines (`E1`–`E7`)

| ID | Engine | What It Detects | Remediation Guidance |
| :--- | :--- | :--- | :--- |
| **E1** | `E1 Temporal Drift` | Embedded EXIF date falls outside the parent folder's chronological window | Suggests matching destination album (`Move-Item`) or EXIF date alignment |
| **E2** | `E2 Filename/EXIF Burst` | Filename timestamps conflict with EXIF metadata, or high-density shooting bursts | Option tabs to rename from EXIF or write EXIF from filename |
| **E3** | `E3 Geolocation` | DBSCAN spatial outliers (`places.json`) and impossible travel velocities | Highlights coordinates & geofence names with Google Maps links |
| **E4** | `E4 Folder Structure` | Near-empty folders, deep single-file leaves, mixed non-media, sibling overlaps | Recommends consolidation or isolating documents cleanly |
| **E5** | `E5 Metadata Integrity` | 3-way filename vs. folder vs. EXIF conflicts & shared-second batch exports | Surfaces cross-source timeline mismatches |
| **E6** | `E6 Sequence Break` | Multi-gap catch-all directories (`>180d`, `≥3` gaps) and mixed screenshots | Identifies timeline breaks and camera-roll clutter |
| **E7** | `E7 Scattered Dates` | Same-day events dispersed across multiple directories (`≥3` files) | Generates ordered consolidation scripts into primary albums |

---

## 🧰 Companion Suite

### Interactive Apps

| App | Entrypoint | Purpose |
| :--- | :--- | :--- |
| **Exify** | `exify/app.py` (`Run Exify.cmd`) | Desktop UI for folder EXIF verification, contact sheets, and targeted tag editing |
| **Metadata Sync** | `metadata sync/app.py` (`Run MetadataSync.cmd`) | Desktop UI for inspecting and synchronizing EXIF & QuickTime date atoms |
| **Folderizer** | `folderizer/run.py` | Local/LAN swipe web app for sorting `Organize\` buckets into event folders |

### Sync, Deduplication & Audit Utilities

| Tool | Purpose |
| :--- | :--- |
| `ios syncer/` (`ios-syncer`) | Read-only AFC/HouseArrest iPhone media & document sync with Live Photo UUID pairing |
| `replicator/run.py` | Async RClone local/cloud mirror, sync, and deduplication workflows |
| `motion_binder.py` | Pairs `.HEIC`/`.JPG` + `.MOV` Apple Live Photos into XMP Motion Photos |
| `fix_collision.py` | Resolves `(1)`, `(2)`, and `- Copy` collisions using two-stage BLAKE2b hashing |
| `gdrive_ownership_inspector.py` | Audits Google Drive directories for non-owned remote files |
| `local_tree_report.py`, `rclone_tree_report.py`, `get_extensions.py` | Directory size/hash tree telemetry and extension breakdown reporting |
| `scripts/health_check.py` | Read-only validator for governance JSONs, disk paths, and skills frontmatter |

---

## 🛡️ Safety & Governance

All rules, exceptions, and triage decisions live declaratively inside `engine/`:

| File | Role |
| :--- | :--- |
| `engine/intended.json` | Approved overrides (`overnight_event`, `multi_day_trip`, `custom_window`, `allow_bursts`) |
| `engine/places.json` | Geofenced landmark coordinates and radii for E3 clustering |
| `engine/triage_state.json` | Persistent Analyst Console decisions (`reviewed` / `false-positive` suppression) |
| `engine/exclude_folders.json` | Explicitly excluded archive folder prefixes |
| `engine/manifest.json` | Baseline SHA-256 verification state across all library folders |
| `engine/registry/` | Windows `pixels://` custom URL protocol handler scoped strictly to `D:\RClone - Active` |

Run governance & path validation anytime:

```powershell
python scripts/health_check.py
```
