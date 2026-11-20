"""
Atomic Windows Disk Writer with in-stream hashing and timestamp synchronization.
Guarantees zero corrupt partial files by writing to .part files and atomically renaming upon verification.
"""

from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path
from typing import Optional

logger = logging.getLogger("ios_syncer.pipeline.writer")


class AtomicFileWriter:
    """
    Safely writes data to a temporary .part file on Windows and performs an
    atomic rename (os.replace) to the final target path only after successful commit.
    """

    def __init__(self, target_path: str | Path) -> None:
        self.target_path = Path(target_path)
        self.part_path = self.target_path.with_name(f"{self.target_path.name}.part")
        self._file = None
        self._hasher = hashlib.md5()
        self._bytes_written = 0
        self._committed = False

    def open(self) -> None:
        """Creates target directory and opens the .part staging file."""
        self.target_path.parent.mkdir(parents=True, exist_ok=True)
        self._file = open(self.part_path, "wb")
        self._bytes_written = 0
        self._hasher = hashlib.md5()
        self._committed = False

    def write(self, chunk: bytes) -> None:
        """Writes chunk to staging file and updates in-flight MD5."""
        if not self._file:
            raise RuntimeError("AtomicFileWriter is not open.")
        self._file.write(chunk)
        self._hasher.update(chunk)
        self._bytes_written += len(chunk)

    def commit(self, expected_size: Optional[int] = None, mtime: Optional[int] = None) -> str:
        """
        Closes the staging file, verifies size, atomically renames to target_path,
        synchronizes original timestamp, and returns the hex MD5 digest.
        """
        if not self._file:
            raise RuntimeError("Cannot commit unopened AtomicFileWriter.")

        self._file.flush()
        self._file.close()
        self._file = None

        if expected_size is not None and self._bytes_written != expected_size:
            self.rollback()
            raise IOError(
                f"Byte size mismatch for {self.target_path.name}: "
                f"expected {expected_size}, got {self._bytes_written} bytes."
            )

        # Atomic replacement on Windows
        os.replace(self.part_path, self.target_path)
        self._committed = True

        # Timestamp synchronization
        if mtime and mtime > 0:
            try:
                os.utime(self.target_path, (mtime, mtime))
            except Exception as utime_err:
                logger.debug("Failed setting timestamp on %s: %s", self.target_path.name, utime_err)

        md5_digest = self._hasher.hexdigest()
        logger.debug("Committed %s (Size: %d, MD5: %s)", self.target_path.name, self._bytes_written, md5_digest)
        return md5_digest

    def rollback(self) -> None:
        """Cleans up the .part file if transfer fails or is aborted."""
        if self._file:
            try:
                self._file.close()
            except Exception:
                pass
            self._file = None

        if self.part_path.exists() and not self._committed:
            try:
                self.part_path.unlink()
                logger.debug("Rolled back and unlinked orphaned part file: %s", self.part_path)
            except Exception as exc:
                logger.warning("Failed to remove part file %s: %s", self.part_path, exc)

    @property
    def bytes_written(self) -> int:
        return self._bytes_written

    def __enter__(self) -> AtomicFileWriter:
        self.open()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if exc_type is not None:
            self.rollback()
