"""
Metadata and timestamp extraction for media files.
Resolves accurate capture dates from EXIF (DateTimeOriginal), QuickTime (mvhd), and remote timestamps.
"""

from __future__ import annotations

import datetime
import logging
import struct
from pathlib import Path
from typing import Optional

logger = logging.getLogger("ios_syncer.organizer.metadata")

# QuickTime epoch offset (seconds between 1904-01-01 and 1970-01-01)
QUICKTIME_EPOCH_OFFSET = 2082844800
EXIF_DATETIME_ORIGINAL_TAG = 36867  # 0x9003


class MetadataResolver:
    """Extracts true capture dates for chronological routing."""

    @classmethod
    def extract_capture_date(
        cls, file_path: Path, fallback_timestamp: Optional[int] = None
    ) -> datetime.datetime:
        """
        Attempts to read the true capture date from embedded metadata.
        Falls back to fallback_timestamp (e.g. remote iOS mtime) or current UTC time.
        """
        ext = file_path.suffix.lower()

        dt: Optional[datetime.datetime] = None

        if ext in {".mov", ".mp4", ".m4v"}:
            dt = cls._extract_quicktime_mvhd_date(file_path)
        elif ext in {".jpg", ".jpeg", ".heic", ".png"}:
            dt = cls._extract_image_exif_date(file_path)

        if dt is not None and cls._is_valid_date(dt):
            return dt

        # Fallback to iOS remote mtime
        if fallback_timestamp and fallback_timestamp > 0:
            try:
                fallback_dt = datetime.datetime.fromtimestamp(
                    fallback_timestamp, tz=datetime.timezone.utc
                )
                if cls._is_valid_date(fallback_dt):
                    return fallback_dt
            except Exception:
                pass

        # Final fallback: current UTC timestamp
        return datetime.datetime.now(datetime.timezone.utc)

    @classmethod
    def _extract_image_exif_date(cls, file_path: Path) -> Optional[datetime.datetime]:
        """Extracts DateTimeOriginal from image EXIF using Pillow."""
        try:
            from PIL import Image

            with Image.open(file_path) as img:
                exif = img.getexif()
                if not exif:
                    return None

                # Check standard Exif sub-IFD (tag 0x8769 / 34665)
                exif_sub_ifd = exif.get_ifd(34665)
                date_str = exif_sub_ifd.get(EXIF_DATETIME_ORIGINAL_TAG) or exif.get(306)

                if date_str and isinstance(date_str, str):
                    # Standard EXIF date format: "YYYY:MM:DD HH:MM:SS"
                    cleaned = date_str.strip()[:19]
                    return datetime.datetime.strptime(cleaned, "%Y:%m:%d %H:%M:%S").replace(
                        tzinfo=datetime.timezone.utc
                    )
        except Exception as exc:
            logger.debug("Failed EXIF read on %s: %s", file_path.name, exc)
        return None

    @classmethod
    def _extract_quicktime_mvhd_date(cls, file_path: Path) -> Optional[datetime.datetime]:
        """
        Extracts creation timestamp directly from the QuickTime 'mvhd' atom.
        Computes Unix epoch from 1904 QuickTime time.
        """
        try:
            with open(file_path, "rb") as f:
                # Read initial segment to locate 'moov' and 'mvhd'
                data = f.read(524288)  # Read first 512 KB
                mvhd_pos = data.find(b"mvhd")
                if mvhd_pos == -1:
                    return None

                # mvhd structure: 4 bytes size, 4 bytes 'mvhd', 1 byte version, 3 bytes flags
                version_pos = mvhd_pos + 4
                if len(data) < version_pos + 12:
                    return None

                version = data[version_pos]

                if version == 0:
                    # 32-bit creation time at version_pos + 4
                    create_time_bytes = data[version_pos + 4 : version_pos + 8]
                    qt_seconds = struct.unpack(">I", create_time_bytes)[0]
                elif version == 1:
                    # 64-bit creation time at version_pos + 4
                    create_time_bytes = data[version_pos + 4 : version_pos + 12]
                    qt_seconds = struct.unpack(">Q", create_time_bytes)[0]
                else:
                    return None

                # Convert QuickTime epoch (1904) to Unix epoch (1970)
                unix_seconds = qt_seconds - QUICKTIME_EPOCH_OFFSET
                if unix_seconds > 0:
                    return datetime.datetime.fromtimestamp(unix_seconds, tz=datetime.timezone.utc)
        except Exception as exc:
            logger.debug("Failed QuickTime mvhd parse on %s: %s", file_path.name, exc)
        return None

    @staticmethod
    def _is_valid_date(dt: datetime.datetime) -> bool:
        """Sanity check: Year must be between 1990 and 2099."""
        return 1990 <= dt.year <= 2099
