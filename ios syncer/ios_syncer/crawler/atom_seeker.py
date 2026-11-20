"""
Remote Zero-Payload Atom & Metadata Seeker.
Inspects remote QuickTime (.MOV) and Image (.HEIC/.JPG) containers over AFC byte streams
without downloading multi-megabyte media payloads.
"""

from __future__ import annotations

import asyncio
import logging
import re
import struct
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from .afc_client import ReadOnlyAfcClient

logger = logging.getLogger("ios_syncer.crawler.atom_seeker")

# Canonical 36-character UUID pattern: 8-4-4-4-12 hex digits
UUID_REGEX = re.compile(
    rb"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)

QT_CONTENT_IDENTIFIER_KEY = b"com.apple.quicktime.content.identifier"
QT_STILL_IMAGE_TIME_KEY = b"com.apple.quicktime.still-image-time"


class RemoteAtomSeeker:
    """Extracts Apple Live Photo UUIDs by seeking directly to metadata headers over AFC."""

    def __init__(self, afc_client: ReadOnlyAfcClient) -> None:
        self._afc = afc_client

    async def extract_uuid(self, remote_path: str, ext: str) -> Optional[str]:
        """
        Dispatches remote header inspection based on file extension.
        Returns the canonical 36-char UUID string or None.
        """
        ext_lower = ext.lower()
        if ext_lower in {".mov", ".mp4"}:
            return await self.extract_quicktime_uuid(remote_path)
        elif ext_lower in {".heic", ".jpg", ".jpeg"}:
            return await self.extract_image_uuid(remote_path)
        return None

    async def extract_quicktime_uuid(self, remote_path: str) -> Optional[str]:
        """
        Traverses top-level QuickTime atoms over AFC.
        Skips massive 'mdat' payloads via fseek and only reads the 'moov' atom.
        """
        handle = self._afc.fopen(remote_path)
        if asyncio.iscoroutine(handle):
            handle = await handle

        if handle is None or handle < 0:
            return None

        try:
            current_offset = 0
            max_atoms_to_scan = 30  # Guard against malformed atom loops

            for _ in range(max_atoms_to_scan):
                header_bytes = await self._afc.fread(handle, 8)
                if len(header_bytes) < 8:
                    break

                atom_size, fourcc = struct.unpack(">I4s", header_bytes)
                header_len = 8

                if atom_size == 1:
                    # 64-bit extended size atom
                    ext_size_bytes = await self._afc.fread(handle, 8)
                    if len(ext_size_bytes) < 8:
                        break
                    atom_size = struct.unpack(">Q", ext_size_bytes)[0]
                    header_len = 16
                elif atom_size == 0:
                    # Atom extends to the end of the file
                    break

                if fourcc == b"moov":
                    # Found the Movie atom! Read only the moov payload into memory.
                    payload_len = atom_size - header_len
                    # Guard against reading more than 30MB in case of abnormal headers
                    payload_len = min(payload_len, 30 * 1024 * 1024)
                    moov_data = await self._afc.fread(handle, payload_len)
                    return self._parse_moov_bytes(moov_data)
                else:
                    # Skip 'mdat', 'free', 'wide', 'ftyp', etc. via byte seeking
                    current_offset += atom_size
                    await self._afc.fseek(handle, current_offset, 0)

            return None
        except Exception as exc:
            logger.debug("Failed QuickTime header inspection on %s: %s", remote_path, exc)
            return None
        finally:
            res = self._afc.fclose(handle)
            if asyncio.iscoroutine(res):
                await res

    async def extract_image_uuid(self, remote_path: str) -> Optional[str]:
        """
        Reads only the first 64 KB of a HEIC or JPEG file over AFC to extract
        Apple MakerNote Tag 0x0011 (ContentIdentifier) or XMP identifier.
        """
        handle = self._afc.fopen(remote_path)
        if asyncio.iscoroutine(handle):
            handle = await handle

        if handle is None or handle < 0:
            return None

        try:
            # Read first 65,536 bytes (contains EXIF, MakerNotes, and ISOBMFF meta box)
            header_bytes = await self._afc.fread(handle, 65536)
            if not header_bytes:
                return None
            return self._extract_uuid_from_image_header(header_bytes)
        except Exception as exc:
            logger.debug("Failed image header inspection on %s: %s", remote_path, exc)
            return None
        finally:
            res = self._afc.fclose(handle)
            if asyncio.iscoroutine(res):
                await res

    # --- In-Memory Binary Parsers ---

    @staticmethod
    def _parse_moov_bytes(moov_data: bytes) -> Optional[str]:
        """
        Locates 'com.apple.quicktime.content.identifier' inside the moov box
        and extracts the associated 36-character UUID string.
        """
        key_pos = moov_data.find(QT_CONTENT_IDENTIFIER_KEY)
        if key_pos != -1:
            # Search within a 512-byte window after the key for the UUID pattern
            search_window = moov_data[key_pos : key_pos + 512]
            match = UUID_REGEX.search(search_window)
            if match:
                return match.group(0).decode("ascii").upper()

        # Fallback: General UUID scan inside moov if key name was stored in a non-standard atom layout
        match = UUID_REGEX.search(moov_data)
        if match:
            return match.group(0).decode("ascii").upper()

        return None

    @staticmethod
    def _extract_uuid_from_image_header(header_bytes: bytes) -> Optional[str]:
        """
        Extracts the Apple ContentIdentifier UUID from raw EXIF/MakerNote/XMP headers.
        """
        # Look for explicit Apple MakerNote marker or XMP ContentIdentifier tag
        markers = [
            b"ContentIdentifier",
            b"apple-fi:ContentIdentifier",
            b"MediaGroupUUID",
            b"Apple iOS",
        ]

        for marker in markers:
            pos = header_bytes.find(marker)
            if pos != -1:
                # Scan 256 bytes around marker for the UUID
                window = header_bytes[max(0, pos - 64) : pos + 256]
                match = UUID_REGEX.search(window)
                if match:
                    return match.group(0).decode("ascii").upper()

        # Fallback: Scan entire first 64KB for any standard UUID string
        match = UUID_REGEX.search(header_bytes)
        if match:
            return match.group(0).decode("ascii").upper()

        return None
