"""
Unit tests for ReadOnlyAfcClient and RemoteAtomSeeker.
Validates zero-payload seeking and UUID extraction without full media download.
"""

import io
import struct
import sys
from pathlib import Path
import pytest
from unittest.mock import MagicMock, AsyncMock

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from ios_syncer.crawler.afc_client import ReadOnlyAfcClient, RemoteMediaItem
from ios_syncer.crawler.atom_seeker import RemoteAtomSeeker


class MockAfcStream:
    """Simulates an AFC file handle backed by an in-memory byte buffer with seek/read."""

    def __init__(self, data: bytes):
        self._bio = io.BytesIO(data)
        self.seek_history: list[tuple[int, int]] = []

    def read(self, size: int) -> bytes:
        return self._bio.read(size)

    def seek(self, offset: int, whence: int = 0):
        self.seek_history.append((offset, whence))
        self._bio.seek(offset, whence)


@pytest.fixture
def sample_uuid():
    return "E2C5B722-1D5B-4C10-938F-637989523D5B"


@pytest.fixture
def mock_quicktime_bytes(sample_uuid):
    """
    Constructs a synthetic QuickTime byte sequence:
    1. ftyp atom (16 bytes)
    2. massive mdat atom (500 MB simulated size, header 8 bytes)
    3. moov atom containing 'com.apple.quicktime.content.identifier' + sample_uuid
    """
    # 1. ftyp atom: size 16, 'ftyp'
    ftyp = struct.pack(">I4s", 16, b"ftyp") + b"qt  \x00\x00\x00\x00"

    # 2. mdat atom: simulate 500 MB (524288000 bytes)
    mdat_simulated_size = 524288000
    mdat_header = struct.pack(">I4s", mdat_simulated_size, b"mdat")

    # 3. moov atom payload
    moov_payload = (
        b"moov_test_header\x00\x00"
        + b"com.apple.quicktime.content.identifier\x00\x00\x00"
        + sample_uuid.encode("ascii")
        + b"\x00trailing_bytes"
    )
    moov_atom = struct.pack(">I4s", len(moov_payload) + 8, b"moov") + moov_payload

    # For testing in-memory, we place moov right after mdat_header to test that the seeker
    # seeks to offset = len(ftyp) + mdat_simulated_size.
    # We construct a virtual buffer where seeking to the calculated offset yields moov_atom.
    return ftyp, mdat_header, mdat_simulated_size, moov_atom


@pytest.mark.asyncio
async def test_quicktime_zero_payload_seeking(sample_uuid, mock_quicktime_bytes):
    ftyp, mdat_header, mdat_size, moov_atom = mock_quicktime_bytes

    # Create a stream dictionary mapping offsets
    buffer = io.BytesIO()
    # Write ftyp (16 bytes)
    buffer.write(ftyp)
    # Write mdat header (8 bytes)
    buffer.write(mdat_header)
    
    # In real files, the 500MB mdat payload sits between offset 24 and offset 24 + mdat_size.
    # In our mock stream, we position moov_atom at offset: 16 + mdat_size
    target_moov_offset = 16 + mdat_size
    buffer.seek(target_moov_offset)
    buffer.write(moov_atom)
    buffer.seek(0)

    # Wrap in mock AfcClient
    mock_afc = MagicMock()
    mock_afc.fopen.return_value = 1
    mock_afc.fclose.return_value = None

    async def mock_fread(handle, size):
        return buffer.read(size)

    async def mock_fseek(handle, offset, whence=0):
        buffer.seek(offset, whence)

    mock_afc.fread = AsyncMock(side_effect=mock_fread)
    mock_afc.fseek = AsyncMock(side_effect=mock_fseek)

    seeker = RemoteAtomSeeker(mock_afc)
    extracted_uuid = await seeker.extract_quicktime_uuid("/DCIM/100APPLE/IMG_0001.MOV")

    assert extracted_uuid == sample_uuid
    # Verify that fseek was actually called to skip past the mdat payload!
    mock_afc.fseek.assert_called_with(1, target_moov_offset, 0)


@pytest.mark.asyncio
async def test_image_header_uuid_extraction(sample_uuid):
    # Construct synthetic HEIC header (first 64KB) containing Apple MakerNote
    header = (
        b"\x00\x00\x00\x20ftypheic"
        + b"\x00" * 100
        + b"Apple iOS MakerNote ContentIdentifier="
        + sample_uuid.encode("ascii")
        + b"\x00" * 2000
    )

    mock_afc = MagicMock()
    mock_afc.fopen.return_value = 2
    mock_afc.fread = AsyncMock(return_value=header)
    mock_afc.fclose.return_value = None

    seeker = RemoteAtomSeeker(mock_afc)
    extracted_uuid = await seeker.extract_image_uuid("/DCIM/100APPLE/IMG_0001.HEIC")

    assert extracted_uuid == sample_uuid


@pytest.mark.asyncio
async def test_afc_crawler_traversal():
    mock_afc = MagicMock()
    mock_afc.listdir.side_effect = lambda path: {
        "/DCIM": ["100APPLE", "101APPLE", ".DS_Store"],
        "/DCIM/100APPLE": ["IMG_0001.HEIC", "IMG_0001.MOV", "info.txt"],
        "/DCIM/101APPLE": ["IMG_0002.JPG"],
    }.get(path, [])

    mock_afc.stat.side_effect = lambda path: {
        "/DCIM/100APPLE": {"st_ifmt": "S_IFDIR"},
        "/DCIM/101APPLE": {"st_ifmt": "S_IFDIR"},
        "/DCIM/.DS_Store": {"st_ifmt": "S_IFREG", "st_size": "6000"},
        "/DCIM/100APPLE/IMG_0001.HEIC": {"st_ifmt": "S_IFREG", "st_size": "2400000", "st_mtime": "1720000000"},
        "/DCIM/100APPLE/IMG_0001.MOV": {"st_ifmt": "S_IFREG", "st_size": "15000000", "st_mtime": "1720000000"},
        "/DCIM/100APPLE/info.txt": {"st_ifmt": "S_IFREG", "st_size": "50"},
        "/DCIM/101APPLE/IMG_0002.JPG": {"st_ifmt": "S_IFREG", "st_size": "3100000", "st_mtime": "1720500000"},
    }.get(path, None)

    client = ReadOnlyAfcClient(mock_afc)
    media_items = await client.crawl_dcim("/DCIM")

    assert len(media_items) == 3
    filenames = {item.filename for item in media_items}
    assert filenames == {"IMG_0001.HEIC", "IMG_0001.MOV", "IMG_0002.JPG"}
    assert "info.txt" not in filenames
    assert ".DS_Store" not in filenames
