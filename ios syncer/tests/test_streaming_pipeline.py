"""
Unit tests for AtomicFileWriter and TransferPipeline.
"""

import hashlib
import sys
from pathlib import Path
import pytest
from unittest.mock import MagicMock

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from ios_syncer.crawler.afc_client import RemoteMediaItem
from ios_syncer.delta.db import SyncDatabase
from ios_syncer.livephoto.bundle import LivePhotoBundle
from ios_syncer.pipeline.stream import TransferPipeline
from ios_syncer.pipeline.writer import AtomicFileWriter


def make_item(path: str, size: int) -> RemoteMediaItem:
    p = Path(path)
    return RemoteMediaItem(
        remote_path=path,
        folder=str(p.parent).replace("\\", "/"),
        filename=p.name,
        stem=p.stem,
        extension=p.suffix.lower(),
        size_bytes=size,
        mtime=1700000000,
    )


def test_atomic_file_writer_success(tmp_path):
    target = tmp_path / "subfolder" / "photo.jpg"
    content = b"Binary JPEG payload bytes 12345"
    expected_md5 = hashlib.md5(content).hexdigest()

    writer = AtomicFileWriter(target)
    writer.open()
    writer.write(content)
    md5 = writer.commit(expected_size=len(content))

    assert md5 == expected_md5
    assert target.exists()
    assert not writer.part_path.exists()
    assert target.read_bytes() == content


def test_atomic_file_writer_size_mismatch_rollback(tmp_path):
    target = tmp_path / "corrupted.jpg"
    writer = AtomicFileWriter(target)
    writer.open()
    writer.write(b"only 7b")

    with pytest.raises(IOError):
        writer.commit(expected_size=100)

    assert not target.exists()
    assert not writer.part_path.exists()


def test_atomic_file_writer_explicit_rollback(tmp_path):
    target = tmp_path / "cancelled.jpg"
    writer = AtomicFileWriter(target)
    writer.open()
    writer.write(b"data")
    assert writer.part_path.exists()

    writer.rollback()
    assert not writer.part_path.exists()
    assert not target.exists()


@pytest.mark.asyncio
async def test_transfer_single_item(tmp_path):
    db = SyncDatabase(":memory:")
    mock_afc = MagicMock()

    content = b"Synthetic HEIC Data Stream" * 100
    expected_size = len(content)

    async def mock_stream_chunks(path, chunk_size=524288):
        yield content[:100]
        yield content[100:]

    mock_afc.stream_chunks = mock_stream_chunks

    pipeline = TransferPipeline(mock_afc, db)
    item = make_item("/DCIM/100APPLE/IMG_0001.HEIC", expected_size)
    target_path = tmp_path / "2024" / "07" / "IMG_0001.HEIC"

    progress_log = []

    def on_progress(bytes_read, total, filename):
        progress_log.append((bytes_read, total, filename))

    result = await pipeline.transfer_item("UDID_TEST", item, target_path, on_progress=on_progress)

    assert result.success is True
    assert result.bytes_transferred == expected_size
    assert target_path.exists()
    assert target_path.read_bytes() == content
    assert len(progress_log) == 2
    assert db.is_file_synced("UDID_TEST", item.remote_path, expected_size) is True


@pytest.mark.asyncio
async def test_transfer_live_photo_atomic_rollback_on_video_failure(tmp_path):
    """
    If the video fails to stream or errors midway, BOTH the image and video
    must be rolled back without leaving orphan files on disk or in the database.
    """
    db = SyncDatabase(":memory:")
    mock_afc = MagicMock()

    img_content = b"Image Bytes"
    img_item = make_item("/DCIM/100APPLE/IMG_0002.HEIC", len(img_content))
    vid_item = make_item("/DCIM/100APPLE/IMG_0002.MOV", 500)

    bundle = LivePhotoBundle(image=img_item, video=vid_item, uuid="UUID_ATOMIC_FAIL")

    async def mock_stream_chunks(path, chunk_size=524288):
        if path.endswith(".HEIC"):
            yield img_content
        else:
            # Simulate sudden network drop or AFC protocol interruption during video stream
            raise ConnectionResetError("Simulated USB disconnect")

    mock_afc.stream_chunks = mock_stream_chunks

    pipeline = TransferPipeline(mock_afc, db)
    target_img = tmp_path / "2024" / "07" / "IMG_0002.HEIC"
    target_vid = tmp_path / "2024" / "07" / "IMG_0002.MOV"

    result = await pipeline.transfer_live_photo_bundle(
        "UDID_TEST", bundle, target_img, target_vid
    )

    assert result.success is False
    # Crucial assertion: NEITHER the target file nor the staging .part file exists!
    assert not target_img.exists()
    assert not target_vid.exists()
    assert not (tmp_path / "2024" / "07" / "IMG_0002.HEIC.part").exists()
    assert not (tmp_path / "2024" / "07" / "IMG_0002.MOV.part").exists()

    # And neither is marked as synced in the database!
    assert db.is_file_synced("UDID_TEST", img_item.remote_path, len(img_content)) is False
    assert db.is_file_synced("UDID_TEST", vid_item.remote_path, 500) is False
