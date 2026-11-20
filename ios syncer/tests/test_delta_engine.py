"""
Unit tests for SyncDatabase and DeltaEngine.
"""

import sys
from pathlib import Path
import pytest

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from ios_syncer.crawler.afc_client import RemoteMediaItem
from ios_syncer.delta.db import SyncDatabase
from ios_syncer.delta.engine import DeltaEngine
from ios_syncer.livephoto.bundle import LivePhotoBundle, SingleMediaUnit


def make_item(path: str, size: int = 1000) -> RemoteMediaItem:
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


@pytest.fixture
def memory_db():
    db = SyncDatabase(":memory:")
    yield db
    db.close()


def test_database_initialization_and_registration(memory_db):
    memory_db.register_device("00008110-001234567890", "Test iPhone 15")
    stats = memory_db.get_sync_stats("00008110-001234567890")
    assert stats["total_files"] == 0


def test_delta_engine_single_unit_filtering(memory_db):
    udid = "UDID_1234"
    engine = DeltaEngine(memory_db)

    item1 = make_item("/DCIM/100APPLE/IMG_0001.JPG", 2500000)
    item2 = make_item("/DCIM/100APPLE/IMG_0002.JPG", 3000000)

    units = [SingleMediaUnit(item=item1), SingleMediaUnit(item=item2)]

    # Initial evaluation: both should be pending
    res1 = engine.evaluate(udid, units)
    assert len(res1.pending_units) == 2
    assert res1.skipped_units_count == 0

    # Record item1 as successfully synced
    memory_db.record_file_sync(
        device_udid=udid,
        remote_path=item1.remote_path,
        filename=item1.filename,
        stem=item1.stem,
        extension=item1.extension,
        file_size_bytes=item1.size_bytes,
        remote_mtime=1700000000,
        local_rel_path="2024/07/IMG_0001.JPG",
        md5_hash="d41d8cd98f00b204e9800998ecf8427e",
        sync_status="completed",
    )

    # Re-evaluate: item1 must be skipped, item2 must remain pending
    res2 = engine.evaluate(udid, units)
    assert len(res2.pending_units) == 1
    assert res2.skipped_units_count == 1
    assert res2.pending_units[0].item.filename == "IMG_0002.JPG"


def test_delta_engine_atomic_live_photo_bundle(memory_db):
    udid = "UDID_1234"
    engine = DeltaEngine(memory_db)

    img = make_item("/DCIM/100APPLE/IMG_0010.HEIC", 2000000)
    vid = make_item("/DCIM/100APPLE/IMG_0010.MOV", 15000000)
    bundle = LivePhotoBundle(image=img, video=vid, uuid="UUID_TEST_1234")

    # Only sync the image (simulate previous run crashed before video finished)
    img_id = memory_db.record_file_sync(
        device_udid=udid,
        remote_path=img.remote_path,
        filename=img.filename,
        stem=img.stem,
        extension=img.extension,
        file_size_bytes=img.size_bytes,
        remote_mtime=1700000000,
        local_rel_path="2024/07/IMG_0010.HEIC",
        md5_hash="hash_image",
        sync_status="completed",
    )

    # Since video is not yet synced, the ENTIRE bundle must be reported as pending!
    res = engine.evaluate(udid, [bundle])
    assert len(res.pending_units) == 1
    assert res.skipped_units_count == 0

    # Now sync the video
    vid_id = memory_db.record_file_sync(
        device_udid=udid,
        remote_path=vid.remote_path,
        filename=vid.filename,
        stem=vid.stem,
        extension=vid.extension,
        file_size_bytes=vid.size_bytes,
        remote_mtime=1700000000,
        local_rel_path="2024/07/IMG_0010.MOV",
        md5_hash="hash_video",
        sync_status="completed",
    )
    memory_db.record_bundle_sync("UUID_TEST_1234", udid, "IMG_0010", img_id, vid_id)

    # Re-evaluate: Now that both are synced, the bundle must be skipped
    res_after = engine.evaluate(udid, [bundle])
    assert len(res_after.pending_units) == 0
    assert res_after.skipped_units_count == 1
