"""
Read-Only AFC Client & DCIM Crawler.
Wraps pymobiledevice3's AfcService to provide strictly immutable access to iOS media storage.
Supports both synchronous and asynchronous AfcService wrappers across pymobiledevice3 versions.
"""

from __future__ import annotations

import asyncio
import datetime
import logging
import os
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import AsyncGenerator, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from pymobiledevice3.services.afc import AfcService

logger = logging.getLogger("ios_syncer.crawler.afc_client")

SUPPORTED_MEDIA_EXTENSIONS = {
    ".heic",
    ".jpg",
    ".jpeg",
    ".mov",
    ".mp4",
    ".png",
    ".gif",
    ".dng",
    ".m4v",
    ".3gp",
    ".aae",  # Apple adjustment edits
}


@dataclass(frozen=True)
class RemoteMediaItem:
    """Represents a discovered media asset on the iOS device."""
    remote_path: str
    folder: str
    filename: str
    stem: str
    extension: str
    size_bytes: int
    mtime: int  # Timestamp in seconds

    @property
    def is_live_photo_candidate(self) -> bool:
        """Indicates if the file could be part of a Live Photo pair."""
        return self.extension.lower() in {".heic", ".jpg", ".jpeg", ".mov"}


class ReadOnlyAfcClient:
    """Strictly read-only wrapper around Apple File Conduit (AfcService)."""

    def __init__(self, afc_service: AfcService) -> None:
        self._afc = afc_service

    async def listdir(self, remote_path: str = "/DCIM") -> list[str]:
        """Lists directory entries safely, awaiting coroutines when necessary."""
        try:
            res = self._afc.listdir(remote_path)
            if asyncio.iscoroutine(res):
                res = await res
            return res
        except Exception as exc:
            logger.debug("Failed to list %s: %s", remote_path, exc)
            return []

    async def stat(self, remote_path: str) -> Optional[dict]:
        """Retrieves POSIX-like file statistics from the iOS device."""
        try:
            st = self._afc.stat(remote_path)
            if asyncio.iscoroutine(st):
                st = await st
            return st
        except Exception as exc:
            logger.debug("Failed to stat %s: %s", remote_path, exc)
            return None

    async def crawl_dcim(self, dcim_root: str = "/DCIM") -> list[RemoteMediaItem]:
        """
        Recursively enumerates all media files inside /DCIM.
        Does not pull file contents; only reads metadata headers.
        """
        results: list[RemoteMediaItem] = []
        folders_to_visit = [dcim_root]

        while folders_to_visit:
            curr_folder = folders_to_visit.pop()
            entries = await self.listdir(curr_folder)

            for entry in entries:
                if entry in {".", ".."}:
                    continue

                full_path = f"{curr_folder}/{entry}".replace("//", "/")
                item_stat = await self.stat(full_path)
                if not item_stat:
                    continue

                st_ifmt = item_stat.get("st_ifmt", "")

                # Recurse into subdirectories
                if st_ifmt == "S_IFDIR":
                    folders_to_visit.append(full_path)
                    continue

                # Filter media files
                ext = PurePosixPath(entry).suffix.lower()
                if ext in SUPPORTED_MEDIA_EXTENSIONS:
                    st_size = int(item_stat.get("st_size", 0))

                    # Parse st_mtime safely (datetime or integer timestamp)
                    mtime_val = item_stat.get("st_mtime", 0)
                    if isinstance(mtime_val, datetime.datetime):
                        mtime_sec = int(mtime_val.timestamp())
                    else:
                        mtime_raw = int(mtime_val)
                        mtime_sec = (
                            mtime_raw // 1_000_000_000
                            if mtime_raw > 10_000_000_000
                            else mtime_raw
                        )

                    stem = PurePosixPath(entry).stem
                    parent_dir = str(PurePosixPath(full_path).parent)

                    results.append(
                        RemoteMediaItem(
                            remote_path=full_path,
                            folder=parent_dir,
                            filename=entry,
                            stem=stem,
                            extension=ext,
                            size_bytes=st_size,
                            mtime=mtime_sec,
                        )
                    )

        logger.info("DCIM crawl discovered %d media assets.", len(results))
        return results

    # --- Read & Seek Primitives (Strictly Non-Mutating) ---

    async def fopen(self, remote_path: str) -> int:
        """Opens a remote file handle for reading only."""
        handle = self._afc.fopen(remote_path, "r")
        if asyncio.iscoroutine(handle):
            handle = await handle
        return handle

    async def fseek(self, handle: int, offset: int, whence: int = 0) -> None:
        """Seeks to byte offset in remote open file."""
        res = self._afc.fseek(handle, offset, whence)
        if asyncio.iscoroutine(res):
            await res

    async def fread(self, handle: int, size: int) -> bytes:
        """Reads up to size bytes from remote open file."""
        chunk = self._afc.fread(handle, size)
        if asyncio.iscoroutine(chunk):
            chunk = await chunk
        return chunk

    async def fclose(self, handle: int) -> None:
        """Closes remote file handle."""
        try:
            res = self._afc.fclose(handle)
            if asyncio.iscoroutine(res):
                await res
        except Exception as exc:
            logger.debug("Error closing handle %s: %s", handle, exc)

    async def stream_chunks(
        self, remote_path: str, chunk_size: int = 524288, max_retries: int = 3
    ) -> AsyncGenerator[bytes, None]:
        """Yields chunks of a remote file for streaming downloads with transient retry."""
        handle = await self.fopen(remote_path)
        total_read = 0
        try:
            while True:
                chunk = None
                for attempt in range(1, max_retries + 1):
                    try:
                        chunk = await self.fread(handle, chunk_size)
                        break
                    except Exception as read_err:
                        if attempt == max_retries:
                            raise
                        logger.warning(
                            "Transient AFC read error on %s (attempt %d/%d): %s; retrying in %0.1fs...",
                            remote_path,
                            attempt,
                            max_retries,
                            read_err,
                            0.5 * attempt,
                        )
                        await asyncio.sleep(0.5 * attempt)
                        try:
                            await self.fclose(handle)
                        except Exception:
                            pass
                        handle = await self.fopen(remote_path)
                        await self.fseek(handle, total_read, 0)

                if not chunk:
                    break
                total_read += len(chunk)
                yield chunk
        finally:
            await self.fclose(handle)
