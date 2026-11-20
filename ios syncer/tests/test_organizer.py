"""
Unit tests for MetadataResolver and VirtualAlbumRouter.
"""

import datetime
import struct
import sys
from pathlib import Path
import pytest

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from ios_syncer.crawler.afc_client import RemoteMediaItem
from ios_syncer.livephoto.bundle import LivePhotoBundle
from ios_syncer.organizer.metadata import MetadataResolver, QUICKTIME_EPOCH_OFFSET
from ios_syncer.organizer.router import VirtualAlbumRouter


def make_item(path: str, mtime: int = 1721044800) -> RemoteMediaItem:
    p = Path(path)
    return RemoteMediaItem(
        remote_path=path,
        folder=str(p.parent).replace("\\", "/"),
        filename=p.name,
        stem=p.stem,
        extension=p.suffix.lower(),
        size_bytes=1000,
        mtime=mtime,
    )


def test_quicktime_mvhd_date_extraction(tmp_path):
    # Target date: 2024-05-10 14:30:00 UTC
    target_dt = datetime.datetime(2024, 5, 10, 14, 30, 0, tzinfo=datetime.timezone.utc)
    unix_ts = int(target_dt.timestamp())
    qt_seconds = unix_ts + QUICKTIME_EPOCH_OFFSET

    # Construct synthetic mvhd atom:
    # 4 bytes size, 4 bytes 'mvhd', 1 byte version (0), 3 bytes flags, 4 bytes creation time
    mvhd_atom = struct.pack(">I4sB3sI", 108, b"mvhd", 0, b"\x00\x00\x00", qt_seconds)
    moov_data = b"\x00\x00\x00\x00" + b"moov" + mvhd_atom + b"\x00" * 50

    video_file = tmp_path / "test.mov"
    video_file.write_bytes(moov_data)

    extracted = MetadataResolver.extract_capture_date(video_file)
    assert extracted.year == 2024
    assert extracted.month == 5
    assert extracted.day == 10


def test_fallback_to_remote_mtime(tmp_path):
    empty_file = tmp_path / "corrupted.jpg"
    empty_file.write_bytes(b"not an exif image")

    # Fallback to 2023-11-20
    fallback_ts = int(datetime.datetime(2023, 11, 20, 10, 0, 0, tzinfo=datetime.timezone.utc).timestamp())
    extracted = MetadataResolver.extract_capture_date(empty_file, fallback_timestamp=fallback_ts)

    assert extracted.year == 2023
    assert extracted.month == 11
    assert extracted.day == 20


def test_virtual_album_router_single_collision(tmp_path):
    router = VirtualAlbumRouter(tmp_path)
    # 2024-07-15 timestamp
    item = make_item("/DCIM/100APPLE/IMG_0001.JPG", mtime=1721044800)

    # Initial path: /YYYY/MM/IMG_0001.JPG
    dest1 = router.resolve_single_path(item)
    assert dest1 == tmp_path / "2024" / "07" / "IMG_0001.JPG"

    # Simulate existing file
    dest1.write_bytes(b"existing content")

    # Second path must avoid collision: /YYYY/MM/IMG_0001_1.JPG
    dest2 = router.resolve_single_path(item)
    assert dest2 == tmp_path / "2024" / "07" / "IMG_0001_1.JPG"
    assert not dest2.exists()


def test_virtual_album_router_bundle_synchronized_collision(tmp_path):
    router = VirtualAlbumRouter(tmp_path)
    # 2024-07-15 timestamp
    img = make_item("/DCIM/100APPLE/IMG_0002.HEIC", mtime=1721044800)
    vid = make_item("/DCIM/100APPLE/IMG_0002.MOV", mtime=1721044800)
    bundle = LivePhotoBundle(image=img, video=vid)

    # Initial bundle paths
    img_dest1, vid_dest1 = router.resolve_bundle_paths(bundle)
    assert img_dest1 == tmp_path / "2024" / "07" / "IMG_0002.HEIC"
    assert vid_dest1 == tmp_path / "2024" / "07" / "IMG_0002.MOV"

    # Simulate that an unrelated IMG_0002.HEIC already exists
    img_dest1.write_bytes(b"existing image")

    # Next bundle path must increment BOTH files synchronously to preserve pair integrity!
    img_dest2, vid_dest2 = router.resolve_bundle_paths(bundle)
    assert img_dest2 == tmp_path / "2024" / "07" / "IMG_0002_1.HEIC"
    assert vid_dest2 == tmp_path / "2024" / "07" / "IMG_0002_1.MOV"
