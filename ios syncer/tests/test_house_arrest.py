"""
Unit tests for HouseArrestCrawler.
"""

import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from ios_syncer.crawler.house_arrest import HouseArrestCrawler


class AsyncContextManagerMock:
    def __init__(self, target):
        self.target = target

    async def __aenter__(self):
        return self.target

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        pass


@pytest.mark.asyncio
async def test_house_arrest_crawling():
    mock_lockdown = MagicMock()

    mock_service = MagicMock()
    mock_service.listdir.side_effect = lambda path: {
        "/Documents": ["report.pdf", "presentation.pptx", ".DS_Store", "SubDir"],
        "/Documents/SubDir": ["nested_notes.docx"],
    }.get(path, [])

    mock_service.stat.side_effect = lambda path: {
        "/Documents": {"st_ifmt": "S_IFDIR"},
        "/Documents/SubDir": {"st_ifmt": "S_IFDIR"},
        "/Documents/report.pdf": {"st_ifmt": "S_IFREG", "st_size": 1048576, "st_mtime": 1720000000},
        "/Documents/presentation.pptx": {"st_ifmt": "S_IFREG", "st_size": 5242880, "st_mtime": 1720000000},
        "/Documents/SubDir/nested_notes.docx": {"st_ifmt": "S_IFREG", "st_size": 2048, "st_mtime": 1720000000},
    }.get(path, None)

    with patch("pymobiledevice3.services.house_arrest.HouseArrestService.create", new_callable=AsyncMock) as mock_create:
        mock_create.return_value = AsyncContextManagerMock(mock_service)

        crawler = HouseArrestCrawler(mock_lockdown)
        items = await crawler.crawl_app_documents("org.videolan.vlc-ios", "VLC")

        assert len(items) == 3
        # Ensure .DS_Store was ignored
        filenames = {i.filename for i in items}
        assert "report.pdf" in filenames
        assert "presentation.pptx" in filenames
        assert "nested_notes.docx" in filenames
        assert ".DS_Store" not in filenames

        # Verify folder label preservation
        nested_item = next(i for i in items if i.filename == "nested_notes.docx")
        assert nested_item.folder == "Files/VLC/SubDir"


@pytest.mark.asyncio
async def test_house_arrest_discover_apps():
    mock_lockdown = MagicMock()

    mock_inst = MagicMock()
    mock_inst.get_apps = AsyncMock(return_value={
        "org.videolan.vlc-ios": {"CFBundleDisplayName": "VLC", "UIFileSharingEnabled": True},
        "com.microsoft.officelens": {"CFBundleName": "Lens", "LSSupportsOpeningDocumentsInPlace": True},
        "com.random.unshared": {"CFBundleDisplayName": "Game", "UIFileSharingEnabled": False},
    })

    with patch("pymobiledevice3.services.installation_proxy.InstallationProxyService", return_value=mock_inst):
        crawler = HouseArrestCrawler(mock_lockdown)
        apps = await crawler.discover_apps()

        assert len(apps) == 2
        bundle_ids = {b for b, _ in apps}
        assert "org.videolan.vlc-ios" in bundle_ids
        assert "com.microsoft.officelens" in bundle_ids
        assert "com.random.unshared" not in bundle_ids
