"""
Unit tests for Two-Tier Live Photo Detection.
"""

import sys
from pathlib import Path
import pytest
from unittest.mock import AsyncMock, MagicMock

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from ios_syncer.crawler.afc_client import RemoteMediaItem
from ios_syncer.livephoto.bundle import LivePhotoBundle, SingleMediaUnit
from ios_syncer.livephoto.detector import LivePhotoDetector


def make_item(path: str, size: int = 1000, mtime: int = 1700000000) -> RemoteMediaItem:
    p = Path(path)
    return RemoteMediaItem(
        remote_path=path,
        folder=str(p.parent).replace("\\", "/"),
        filename=p.name,
        stem=p.stem,
        extension=p.suffix.lower(),
        size_bytes=size,
        mtime=mtime,
    )


@pytest.mark.asyncio
async def test_tier1_standard_symmetrical_pairing():
    items = [
        make_item("/DCIM/100APPLE/IMG_0001.HEIC", 2000000),
        make_item("/DCIM/100APPLE/IMG_0001.MOV", 15000000),
        make_item("/DCIM/100APPLE/IMG_0002.JPG", 3000000),  # Standalone photo
    ]

    detector = LivePhotoDetector()
    sync_units = await detector.detect_sync_units(items)

    assert len(sync_units) == 2
    bundles = [u for u in sync_units if isinstance(u, LivePhotoBundle)]
    singles = [u for u in sync_units if isinstance(u, SingleMediaUnit)]

    assert len(bundles) == 1
    assert len(singles) == 1

    assert bundles[0].image.filename == "IMG_0001.HEIC"
    assert bundles[0].video.filename == "IMG_0001.MOV"
    assert singles[0].item.filename == "IMG_0002.JPG"


@pytest.mark.asyncio
async def test_tier2_edited_live_photo_uuid_resolution():
    """
    Tests an edited Live Photo where iOS created IMG_E0005.HEIC
    while the video companion remained named IMG_0005.MOV.
    """
    items = [
        make_item("/DCIM/100APPLE/IMG_E0005.HEIC", 2500000),  # Edited still
        make_item("/DCIM/100APPLE/IMG_0005.MOV", 18000000),   # Original motion
        make_item("/DCIM/100APPLE/VID_0006.MOV", 50000000),   # Unrelated video
    ]

    mock_seeker = MagicMock()
    shared_uuid = "4A6E0C80-56B7-4D2F-A0C3-4BC81267EF90"

    async def mock_extract_uuid(path, ext):
        if "0005" in path:
            return shared_uuid
        return None

    mock_seeker.extract_uuid = AsyncMock(side_effect=mock_extract_uuid)

    detector = LivePhotoDetector(atom_seeker=mock_seeker)
    sync_units = await detector.detect_sync_units(items)

    assert len(sync_units) == 2
    bundles = [u for u in sync_units if isinstance(u, LivePhotoBundle)]
    singles = [u for u in sync_units if isinstance(u, SingleMediaUnit)]

    assert len(bundles) == 1
    assert len(singles) == 1

    # Bundle matched via UUID
    assert bundles[0].uuid == shared_uuid
    assert bundles[0].image.filename == "IMG_E0005.HEIC"
    assert bundles[0].video.filename == "IMG_0005.MOV"

    # Standalone video remains standalone
    assert singles[0].item.filename == "VID_0006.MOV"


@pytest.mark.asyncio
async def test_conservation_of_assets():
    """Ensures no files are lost or duplicated during clustering."""
    items = [
        make_item("/DCIM/100APPLE/IMG_0001.HEIC"),
        make_item("/DCIM/100APPLE/IMG_0001.MOV"),
        make_item("/DCIM/100APPLE/IMG_0002.HEIC"),
        make_item("/DCIM/100APPLE/IMG_0002.MOV"),
        make_item("/DCIM/100APPLE/IMG_0003.JPG"),
        make_item("/DCIM/100APPLE/IMG_0004.MOV"),
        make_item("/DCIM/100APPLE/SCREENSHOT.PNG"),
    ]

    detector = LivePhotoDetector()
    sync_units = await detector.detect_sync_units(items)

    total_accounted_items = 0
    for unit in sync_units:
        if isinstance(unit, LivePhotoBundle):
            total_accounted_items += 2
        elif isinstance(unit, SingleMediaUnit):
            total_accounted_items += 1

    assert total_accounted_items == len(items) == 7
