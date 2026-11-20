# iOS Syncer

**iOS Syncer** is an automated, enterprise-grade, read-only media and documents synchronization engine designed to bridge Apple iPhones and Windows workstations over USB (`usbmuxd`) or secure local Wi-Fi TLS tunnels.

Built for seamless archival, forensic accuracy, and zero iOS database corruption, iOS Syncer extracts photos, videos, Live Photos, and Files app documents directly from device storage without requiring iTunes, iCloud, or third-party cloud intermediaries.

---

## Key Capabilities

1. **Strict Read-Only Architecture (`/DCIM`)**:
   - Accesses storage strictly through read-only AFC operations (`listdir`, `stat`, `file_seek`, `file_read`). Never issues mutations (`remove_path`, `file_write`) over AFC, guaranteeing zero risk of corrupting iOS internal databases (`Photos.sqlite`) or the `assetsd` daemon.

2. **Universal Two-Tier Live Photo Pairing**:
   - **Tier 1 (Fast-Path)**: In-memory stem grouping at $O(N)$ for symmetrical pairs (`IMG_1024.HEIC` + `IMG_1024.MOV`).
   - **Tier 2 (Zero-Payload Remote Seeker)**: Uses random-access `file_seek()` on the remote device to inspect QuickTime `moov` atoms and Apple MakerNote tag `0x0011` (`ContentIdentifier` UUIDs) without downloading multi-megabyte videos. Seamlessly links edited variants (`IMG_E1024.JPG` + `IMG_1024.MOV`) and shared album exports.

3. **Android / Google Motion Photo Binding (`--motion-photo`)**:
   - Binds Apple Live Photo pairs into single-file Android-compatible Motion Photos (`.jpg` or `.heic`) embedding Google Camera XMP metadata (`GCamera:MicroVideo="1"` and Container Directory RDF).
   - Enables native motion playback across Windows Photos, Google Photos, Immich, and Android galleries.

4. **Apple Files App Document Extraction (`HouseArrest`)**:
   - Mounts and syncs application document sandboxes under "On My iPhone" using Apple's `HouseArrestService`. Supports VLC, Microsoft Lens, Acrobat, Documents, Keynote, Pages, and all file-sharing enabled apps.

5. **Multi-Channel Notification Pipeline**:
   - **iOS Status Bar Spinner**: Triggers the native iOS spinning sync arrows in the status bar while transfers occur via Darwin notification proxy (`com.apple.mobile.notification_proxy`).
   - **iOS Lockscreen Push Alerts**: Sends instant lockscreen notifications via `ntfy.sh` or custom webhooks.
   - **Windows Desktop Toast Notifications**: Native notifications on device connect and sync completion.

6. **Transactional Delta Engine (SQLite WAL)**:
   - Tracks file signatures, sizes, modification times, and MD5 checksums in `sync_catalog.db`. Already-synced files cost 0 bytes of network transfer.

7. **Atomic Streaming Pipeline**:
   - Incoming streams are chunked (512 KB–1 MB) and written to staging files (`.part`) with MD5 hashing on-the-fly. Files are only committed via `os.replace` once cryptographic verification passes.

---

## Architecture & Project Structure

```text
ios syncer/
├── pyproject.toml                     # Package definition & CLI entry points
├── README.md                          # Unified documentation & operational guide
├── install_background_service.ps1     # 1-click Windows Scheduled Task installer
│
├── ios_syncer/                        # Core Python Package
│   ├── __init__.py
│   ├── cli.py                         # Typer CLI entry points (ios-syncer)
│   ├── config.py                      # Global paths & settings
│   ├── engine.py                      # SyncCoordinator orchestration engine
│   │
│   ├── transport/                     # Apple Protocol Layer
│   │   ├── device.py                  # Usbmuxd & Wi-Fi lockdown client
│   │   └── pairing.py                 # Trusted pairing records validation
│   │
│   ├── crawler/                       # Remote Filesystem & Seeker
│   │   ├── afc_client.py              # Read-only AFC wrapper
│   │   ├── atom_seeker.py             # Zero-payload QuickTime/MakerNote parser
│   │   └── house_arrest.py            # Apple Files app document container crawler
│   │
│   ├── livephoto/                     # Live Photo Engine
│   │   ├── detector.py                # Fast-path stem & UUID detector
│   │   ├── bundle.py                  # Dual-asset representation
│   │   └── binder.py                  # Motion Photo GCamera XMP binder
│   │
│   ├── delta/                         # Transactional State Engine
│   │   ├── db.py                      # SQLite WAL connection manager
│   │   └── engine.py                  # Delta evaluator & catalog
│   │
│   ├── pipeline/                      # Data Movement & Writes
│   │   ├── stream.py                  # Chunked streaming reader
│   │   └── writer.py                  # Atomic disk writer (.part -> replace)
│   │
│   ├── organizer/                     # Virtual Album Organization
│   │   ├── metadata.py                # EXIF & QuickTime UTC parser
│   │   └── planner.py                 # YYYY/MM chronological path routing
│   │
│   └── notifier/                      # Multi-Channel Notifications
│       ├── ios_status.py              # Darwin sync spinner indicator
│       ├── push.py                    # ntfy.sh lockscreen push client
│       └── windows_toast.py           # Native Windows desktop toast alerts
│
└── tests/                             # Comprehensive Automated Test Suite
    ├── test_cli_and_coordinator.py
    ├── test_crawler_and_seeker.py
    ├── test_delta_engine.py
    ├── test_device_manager.py
    ├── test_house_arrest.py
    ├── test_livephoto_detector.py
    ├── test_motion_photo_binder.py
    ├── test_notifier.py
    ├── test_organizer.py
    └── test_streaming_pipeline.py
```

---

## Installation & Requirements

### Prerequisites
- **Python**: 3.10+ (Tested on Python 3.13 Windows 11).
- **Apple Mobile Device Service / iTunes**: Required for `usbmuxd` USB communication.
- **ExifTool & FFmpeg** (Optional for Motion Photo binding): Available in system `PATH`.

### Setup
From the repository root or package directory:
```bash
pip install -e "c:\Users\Nachoo\Downloads\pixels\ios syncer"
```

Or run directly without installation:
```bash
python -m ios_syncer.cli --help
```

---

## CLI Usage Guide

The CLI command is available as `ios-syncer` (or `python -m ios_syncer.cli`):

### 1. Discover Connected Devices
List USB and paired Wi-Fi devices, connection state, and battery status:
```bash
ios-syncer devices
```
Options:
- `--transport [auto|usb|wifi]`: Filter transport type (default: `auto`).

### 2. Pre-Flight Scan (Dry-Run)
Inspect remote camera roll and Files app without transferring files:
```bash
ios-syncer scan --dest "D:\Media\iPhone" --transport usb
```

### 3. Synchronize Media Library
Sync photos and videos chronologically into `/<dest>/YYYY/MM/`:
```bash
ios-syncer sync --dest "D:\Media\iPhone" --transport auto
```

### 4. Synchronize with Android Motion Photo Binding
Automatically bind Apple Live Photo pairs into single-file Motion Photos (`.jpg` / `.heic`):
```bash
ios-syncer sync --dest "D:\Media\iPhone" --motion-photo
```

### 5. Access Apple Files App Documents ("On My iPhone")
List apps that have document sharing enabled and their file counts:
```bash
ios-syncer files list
```

Sync all documents from app containers (e.g. VLC movies, Microsoft Lens scans, PDFs):
```bash
ios-syncer files sync --dest "D:\Media\iPhone\FilesApp"
```

### 6. Catalog Status & Sync Statistics
Inspect total tracked files, storage footprint, and device history:
```bash
ios-syncer status
```

### 7. Continuous Daemon Mode
Run an interactive background worker polling for device connections:
```bash
ios-syncer daemon --interval 300 --dest "D:\Media\iPhone"
```

### 8. Windows Background Service (Autostart on Logon)
To run iOS Syncer automatically in the background whenever you log into Windows:
```powershell
# Register Windows Scheduled Task
.\install_background_service.ps1 -Install -IntervalSeconds 300

# To start immediately
Start-ScheduledTask -TaskName "iOS-Syncer-Daemon"

# To uninstall
.\install_background_service.ps1 -Uninstall
```

---

## Persistent Configuration

Save default preferences in `~/.ios_syncer/config.json` so you don't need to specify command-line flags on every run:

```json
{
  "destination_dir": "D:\\Media\\iPhone",
  "transport_mode": "auto",
  "motion_photo_mode": true,
  "daemon_interval_seconds": 300,
  "ntfy_topic": "my_private_ios_sync_alerts"
}
```

---

## Automated Test Suite

Run the full pytest test suite (29 tests covering transport, AFC crawler, atom seeker, Live Photo detection, delta engine, streaming pipeline, organizer, house arrest, notifications, and binder):

```bash
python -m pytest "c:\Users\Nachoo\Downloads\pixels\ios syncer\tests" -v
```
