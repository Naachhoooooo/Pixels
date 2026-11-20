"""
Streaming transfer pipeline connecting AFC remote streams to local atomic writers.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, TYPE_CHECKING

from .writer import AtomicFileWriter
from ios_syncer.crawler.afc_client import RemoteMediaItem
from ios_syncer.livephoto.bundle import LivePhotoBundle, SingleMediaUnit, SyncUnit

if TYPE_CHECKING:
    from ios_syncer.crawler.afc_client import ReadOnlyAfcClient
    from ios_syncer.delta.db import SyncDatabase

logger = logging.getLogger("ios_syncer.pipeline.stream")

ProgressCallback = Callable[[int, int, str], None]


@dataclass(frozen=True)
class TransferResult:
    """Outcome of a sync operation."""
    success: bool
    bytes_transferred: int
    md5_hashes: dict[str, str]  # remote_path -> md5_hash
    error: Optional[str] = None


class TransferPipeline:
    """Orchestrates chunked AFC streaming, atomic disk writes, and database recording."""

    def __init__(
        self,
        afc_client: ReadOnlyAfcClient,
        db: SyncDatabase,
        chunk_size: int = 524288,  # 512 KB streaming buffer
    ) -> None:
        self._afc = afc_client
        self._db = db
        self.chunk_size = chunk_size

    async def transfer_item(
        self,
        device_udid: str,
        item: RemoteMediaItem,
        target_path: Path,
        on_progress: Optional[ProgressCallback] = None,
    ) -> TransferResult:
        """Streams a single RemoteMediaItem to target_path using an atomic writer."""
        writer = AtomicFileWriter(target_path)
        writer.open()

        try:
            total_read = 0
            async for chunk in self._afc.stream_chunks(item.remote_path, chunk_size=self.chunk_size):
                writer.write(chunk)
                total_read += len(chunk)
                if on_progress:
                    on_progress(total_read, item.size_bytes, item.filename)

            md5_hash = writer.commit(expected_size=item.size_bytes, mtime=item.mtime)

            # Record in SQLite catalog
            self._db.record_file_sync(
                device_udid=device_udid,
                remote_path=item.remote_path,
                filename=item.filename,
                stem=item.stem,
                extension=item.extension,
                file_size_bytes=item.size_bytes,
                remote_mtime=item.mtime,
                local_rel_path=str(target_path),
                md5_hash=md5_hash,
                sync_status="completed",
            )

            return TransferResult(
                success=True,
                bytes_transferred=total_read,
                md5_hashes={item.remote_path: md5_hash},
            )
        except Exception as exc:
            writer.rollback()
            logger.error("Failed transfer of %s: %s", item.filename, exc)
            return TransferResult(
                success=False,
                bytes_transferred=0,
                md5_hashes={},
                error=str(exc),
            )

    async def transfer_live_photo_bundle(
        self,
        device_udid: str,
        bundle: LivePhotoBundle,
        target_image_path: Path,
        target_video_path: Path,
        on_progress: Optional[ProgressCallback] = None,
    ) -> TransferResult:
        """
        Transfers both the image and companion motion video as an atomic entity.
        If either asset fails to download or hash verification fails, both are rolled back.
        """
        img_writer = AtomicFileWriter(target_image_path)
        vid_writer = AtomicFileWriter(target_video_path)

        img_writer.open()
        vid_writer.open()

        try:
            # 1. Stream image
            img_bytes = 0
            async for chunk in self._afc.stream_chunks(bundle.image.remote_path, self.chunk_size):
                img_writer.write(chunk)
                img_bytes += len(chunk)
                if on_progress:
                    on_progress(img_bytes, bundle.total_size_bytes, bundle.image.filename)

            # 2. Stream video
            vid_bytes = 0
            async for chunk in self._afc.stream_chunks(bundle.video.remote_path, self.chunk_size):
                vid_writer.write(chunk)
                vid_bytes += len(chunk)
                if on_progress:
                    on_progress(img_bytes + vid_bytes, bundle.total_size_bytes, bundle.video.filename)

            # 3. Commit both atomically with capture timestamps
            img_hash = img_writer.commit(expected_size=bundle.image.size_bytes, mtime=bundle.image.mtime)
            vid_hash = vid_writer.commit(expected_size=bundle.video.size_bytes, mtime=bundle.video.mtime)

            # 4. Record both in SQLite catalog
            img_file_id = self._db.record_file_sync(
                device_udid=device_udid,
                remote_path=bundle.image.remote_path,
                filename=bundle.image.filename,
                stem=bundle.image.stem,
                extension=bundle.image.extension,
                file_size_bytes=bundle.image.size_bytes,
                remote_mtime=bundle.image.mtime,
                local_rel_path=str(target_image_path),
                md5_hash=img_hash,
                live_photo_uuid=bundle.uuid,
                sync_status="completed",
            )

            vid_file_id = self._db.record_file_sync(
                device_udid=device_udid,
                remote_path=bundle.video.remote_path,
                filename=bundle.video.filename,
                stem=bundle.video.stem,
                extension=bundle.video.extension,
                file_size_bytes=bundle.video.size_bytes,
                remote_mtime=bundle.video.mtime,
                local_rel_path=str(target_video_path),
                md5_hash=vid_hash,
                live_photo_uuid=bundle.uuid,
                sync_status="completed",
            )

            # 5. Link in live_photo_bundles table
            bundle_key = bundle.uuid or f"{device_udid}:{bundle.stem}"
            self._db.record_bundle_sync(
                content_identifier=bundle_key,
                device_udid=device_udid,
                stem=bundle.stem,
                image_file_id=img_file_id,
                video_file_id=vid_file_id,
                bundle_status="synced",
                local_dir_path=str(target_image_path.parent),
            )

            return TransferResult(
                success=True,
                bytes_transferred=img_bytes + vid_bytes,
                md5_hashes={
                    bundle.image.remote_path: img_hash,
                    bundle.video.remote_path: vid_hash,
                },
            )
        except Exception as exc:
            # Atomic rollback of both assets
            img_writer.rollback()
            vid_writer.rollback()
            logger.error("Failed atomic sync of Live Photo bundle %s: %s", bundle.stem, exc)
            return TransferResult(
                success=False,
                bytes_transferred=0,
                md5_hashes={},
                error=str(exc),
            )
