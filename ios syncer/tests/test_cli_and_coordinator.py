"""
Integration tests for SyncCoordinator and CLI.
"""

import sys
from pathlib import Path
import pytest
from unittest.mock import AsyncMock, MagicMock
from typer.testing import CliRunner

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from ios_syncer.cli import app
from ios_syncer.config import SyncConfig
from ios_syncer.crawler.afc_client import RemoteMediaItem
from ios_syncer.delta.db import SyncDatabase
from ios_syncer.engine import SyncCoordinator
from ios_syncer.transport.device import DeviceInfo, LockState, TransportType

runner = CliRunner()


def make_item(path: str, size: int = 500, mtime: int = 1721044800) -> RemoteMediaItem:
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


@pytest.fixture
def test_coordinator(tmp_path):
    dest_dir = tmp_path / "Pictures"
    db_path = tmp_path / "test_catalog.db"
    config = SyncConfig(destination_dir=dest_dir, catalog_db_path=db_path)
    db = SyncDatabase(db_path)

    # Mock DeviceManager
    mock_dev_mgr = MagicMock()
    dev = DeviceInfo(
        udid="TEST_UDID_999",
        name="Nachoo's iPhone",
        product_type="iPhone15,2",
        product_version="17.5.1",
        transport=TransportType.USB,
        lock_state=LockState.UNLOCKED,
    )
    mock_dev_mgr.list_devices = AsyncMock(return_value=[dev])

    coordinator = SyncCoordinator(config=config, db=db, device_manager=mock_dev_mgr)
    return coordinator, dev, dest_dir


@pytest.mark.asyncio
async def test_coordinator_end_to_end_sync(test_coordinator):
    coordinator, dev, dest_dir = test_coordinator

    img_data = b"HEIC Still Photo Payload"
    vid_data = b"MOV Motion Video Payload"

    jpg_data = b"JPG Content 12345"
    # Mock AfcClient with 1 Live Photo pair and 1 standalone JPG
    mock_afc = MagicMock()
    mock_afc.crawl_dcim = AsyncMock(
        return_value=[
            make_item("/DCIM/100APPLE/IMG_0001.HEIC", len(img_data)),
            make_item("/DCIM/100APPLE/IMG_0001.MOV", len(vid_data)),
            make_item("/DCIM/100APPLE/IMG_0002.JPG", len(jpg_data)),
        ]
    )

    async def mock_stream_chunks(path, chunk_size=524288):
        if path.endswith(".HEIC"):
            yield img_data
        elif path.endswith(".MOV"):
            yield vid_data
        else:
            yield jpg_data

    mock_afc.stream_chunks = mock_stream_chunks

    # 1. First Pass: Scan
    report = await coordinator.scan(afc_client=mock_afc)
    assert report.total_remote_items == 3
    assert report.live_photo_bundles == 1
    assert report.standalone_units == 1
    assert report.pending_units == 2  # 1 bundle + 1 single = 2 units
    assert report.skipped_units == 0

    # 2. Execute Sync
    summary = await coordinator.sync(afc_client=mock_afc)
    assert summary.completed_units == 2
    assert summary.failed_units == 0
    assert summary.bytes_transferred == len(img_data) + len(vid_data) + len(jpg_data)

    # 3. Verify Files on Windows Disk
    expected_img_dest = dest_dir / "2024" / "07" / "IMG_0001.HEIC"
    expected_vid_dest = dest_dir / "2024" / "07" / "IMG_0001.MOV"
    expected_jpg_dest = dest_dir / "2024" / "07" / "IMG_0002.JPG"

    assert expected_img_dest.exists()
    assert expected_vid_dest.exists()
    assert expected_jpg_dest.exists()
    assert expected_img_dest.read_bytes() == img_data
    assert expected_vid_dest.read_bytes() == vid_data

    # 4. Second Pass: Re-scan must skip 100% of items!
    rescan_report = await coordinator.scan(afc_client=mock_afc)
    assert rescan_report.pending_units == 0
    assert rescan_report.skipped_units == 2


def test_cli_help():
    res = runner.invoke(app, ["--help"])
    assert res.exit_code == 0
    assert "Secure, read-only iOS-to-Windows media sync engine" in res.output


def test_cli_devices_command():
    res = runner.invoke(app, ["devices"])
    assert res.exit_code == 0


def test_cli_files_help():
    res = runner.invoke(app, ["files", "--help"])
    assert res.exit_code == 0
    assert "Access and sync documents from the Apple Files app" in res.output
    assert "list" in res.output
    assert "sync" in res.output
