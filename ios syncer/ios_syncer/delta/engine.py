"""
Delta Engine: Evaluates remote media items against the local SQLite catalog.
Eliminates duplicate transfers by pre-filtering already-synchronized items.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ios_syncer.livephoto.bundle import LivePhotoBundle, SingleMediaUnit, SyncUnit

if TYPE_CHECKING:
    from .db import SyncDatabase

logger = logging.getLogger("ios_syncer.delta.engine")


@dataclass(frozen=True)
class DeltaResult:
    """Encapsulates the pre-flight delta analysis."""
    pending_units: list[SyncUnit]
    skipped_units_count: int
    pending_bytes: int
    skipped_bytes: int

    @property
    def total_units(self) -> int:
        return len(self.pending_units) + self.skipped_units_count


class DeltaEngine:
    """Pre-flight signature comparison engine."""

    def __init__(self, db: SyncDatabase) -> None:
        self._db = db

    def evaluate(self, device_udid: str, units: list[SyncUnit]) -> DeltaResult:
        """
        Filters out already-synchronized units based on (remote_path, file_size_bytes).
        LivePhotoBundles are evaluated atomically: if either asset is missing or changed,
        the entire bundle is queued for ingestion.
        """
        pending_units: list[SyncUnit] = []
        skipped_count = 0
        pending_bytes = 0
        skipped_bytes = 0

        for unit in units:
            if isinstance(unit, SingleMediaUnit):
                is_synced = self._db.is_file_synced(
                    device_udid=device_udid,
                    remote_path=unit.item.remote_path,
                    file_size_bytes=unit.item.size_bytes,
                )
                if is_synced:
                    skipped_count += 1
                    skipped_bytes += unit.item.size_bytes
                else:
                    pending_units.append(unit)
                    pending_bytes += unit.item.size_bytes

            elif isinstance(unit, LivePhotoBundle):
                img_synced = self._db.is_file_synced(
                    device_udid=device_udid,
                    remote_path=unit.image.remote_path,
                    file_size_bytes=unit.image.size_bytes,
                )
                vid_synced = self._db.is_file_synced(
                    device_udid=device_udid,
                    remote_path=unit.video.remote_path,
                    file_size_bytes=unit.video.size_bytes,
                )

                # Both assets must be completed for the bundle to be considered skipped
                if img_synced and vid_synced:
                    skipped_count += 1
                    skipped_bytes += unit.total_size_bytes
                else:
                    pending_units.append(unit)
                    pending_bytes += unit.total_size_bytes

        logger.info(
            "Delta evaluation for %s: %d pending (%s MB), %d skipped (%s MB).",
            device_udid,
            len(pending_units),
            round(pending_bytes / (1024 * 1024), 2),
            skipped_count,
            round(skipped_bytes / (1024 * 1024), 2),
        )

        return DeltaResult(
            pending_units=pending_units,
            skipped_units_count=skipped_count,
            pending_bytes=pending_bytes,
            skipped_bytes=skipped_bytes,
        )
