# QuickTime Atom Splits: Forensic Guide & Remediation Protocols

In forensic media curation, QuickTime/MP4 container timestamps represent one of the most common sources of chronological drift and gallery sorting failures.

This document details why atom splits occur, how to detect them using ExifTool, and the exact commands to restore temporal alignment across modern gallery platforms (Google Photos, Apple Photos, Immich, Synology Photos).

---

## 1. QuickTime & MP4 Container Anatomy

A QuickTime (`.mov`) or ISO Base Media (`.mp4`) file is organized into hierarchical data structures called **atoms** (or boxes):

```text
[ftyp] File Type Box
[moov] Movie Atom (Container Metadata)
  ├── [mvhd] Movie Header Atom
  │     ├── Creation Time (Seconds since 1904-01-01 UTC)
  │     └── Modification Time
  ├── [trak] Track Atoms (Video & Audio Tracks)
  │     └── [mdia] Media Atom
  │           └── [mdhd] Media Header Atom
  │                 └── Track Creation Time (Seconds since 1904-01-01 UTC)
  ├── [udta] User Data Atom
  └── [meta] Metadata Atom (Apple QuickTime Keys)
        ├── keys: com.apple.quicktime.creationdate (ISO 8601 with Offset: 2024-07-01T21:36:39+05:30)
        ├── keys: com.apple.quicktime.location.ISO6709
        └── keys: com.apple.quicktime.make / model
[mdat] Media Data (Raw H.264 / HEVC / AAC Streams)
```

---

## 2. The Atom Split Phenomenon

### Why Does an Atom Split Occur?
1. **Camera Sensor Shutter**:
   When an iPhone or Android device records a video, it writes both:
   - The low-level QuickTime container header (`mvhd.CreateDate` in UTC).
   - The embedded Apple/Android metadata key (`com.apple.quicktime.creationdate` / `CreationDate`).
2. **Re-Export / Trim / AirDrop / Cloud Sync**:
   When a user performs any secondary action (trimming a clip in iOS Photos, exporting via WhatsApp, downloading from iCloud, or sharing via AirDrop), modern operating systems and apps frequently **re-write the top-level container header (`mvhd.CreateDate`) to the current system clock**.
3. **The Embedded Key Survives**:
   However, the underlying Apple UserData atom (`com.apple.quicktime.creationdate` or `TrackCreateDate`) is typically preserved intact without modification.
4. **Gallery Engine Conflict**:
   - Google Photos and Immich often inspect `QuickTime:CreateDate` first. If `CreateDate` says `2024:07:03`, the video is sorted under July 3.
   - Apple Photos inspects `Apple:CreationDate`. It displays the video on `2024:07:01`.
   - Result: Inconsistent chronological order and broken albums across devices.

---

## 3. Detecting Atom Splits via ExifTool

To diagnose an atom split, run ExifTool with the `-G1` (group 1) and `-api QuickTimeUTC=1` flags:

```powershell
exiftool -api QuickTimeUTC=1 -s -G1 -a -time:all -api LargeFileSupport=1 "<filepath>"
```

### Example Diagnostic Output
```text
[QuickTime]     CreateDate                      : 2024:07:03 02:30:12+05:30  <-- DRIFTED (Export Moment)
[QuickTime]     ModifyDate                      : 2024:07:03 02:30:13+05:30
[Track1]        TrackCreateDate                 : 2024:07:03 02:30:12+05:30
[Track1]        MediaCreateDate                 : 2024:07:03 02:30:12+05:30
[QuickTime]     CreationDate                    : 2024:07:01 20:27:52+05:30  <-- TRUE SHUTTER TIMESTAMP!
```

In this real example from `Chamundi 1 July 2024`:
- The container was created on 3 July at 02:30 AM (export moment).
- The true capture time in Apple `CreationDate` was **1 July 2024 at 20:27:52** (exact sunset on Chamundi Hill).

---

## 4. The Critical Role of `-api QuickTimeUTC=1`

- QuickTime specifications mandate that `CreateDate` and `ModifyDate` in the `mvhd` atom are stored as **seconds since midnight, January 1, 1904, UTC**.
- By default, ExifTool on Windows does not convert this UTC timestamp to local system time unless `-api QuickTimeUTC=1` is passed.
- **Without `-api QuickTimeUTC=1`**: An Indian Standard Time (+05:30) timestamp of `15:00:00` will be read or written with a 5-hour-30-minute skew!
- **Rule**: ALWAYS pass `-api QuickTimeUTC=1` for both reading and writing any video file.

---

## 5. Remediation Protocols

Once confirmed, synchronize the container dates to the authentic `CreationDate`:

```powershell
# 1. SHA-256 Pre-check
Get-FileHash -LiteralPath "<filepath>" -Algorithm SHA256

# 2. ExifTool Container Sync
exiftool -api QuickTimeUTC=1 -overwrite_original "-QuickTime:CreateDate=YYYY:MM:DD HH:MM:SS" "-QuickTime:ModifyDate=YYYY:MM:DD HH:MM:SS" -api LargeFileSupport=1 "<filepath>"

# 3. Post-Verification
exiftool -api QuickTimeUTC=1 -s -G1 -time:all "<filepath>"
```

This guarantees 100% universal chronological sorting across all gallery engines.

