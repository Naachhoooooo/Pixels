"""
Unit tests for Android-style Motion Photo Binder.
"""

import sys
from pathlib import Path
import pytest

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from ios_syncer.livephoto.binder import MotionPhotoBinder


def test_motion_photo_binding_and_extraction(tmp_path):
    # Construct a minimal synthetic JPEG
    # SOI (0xFFD8) + APP0 (JFIF) + DQT + SOF + SOS + Image Data + EOI (0xFFD9)
    sample_jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xdb\x00\x43\x00" + b"\x01" * 64 + b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00raw_pixel_data\xff\xd9"
    sample_video = b"ftypqt  moov_header_with_sample_video_payload_1234567890_mdat"

    img_file = tmp_path / "IMG_0001.JPG"
    vid_file = tmp_path / "IMG_0001.MOV"
    motion_photo_out = tmp_path / "IMG_0001_MOTION.JPG"
    extracted_video_out = tmp_path / "extracted_video.mov"

    img_file.write_bytes(sample_jpeg)
    vid_file.write_bytes(sample_video)

    # 1. Bind into single Motion Photo
    result_path = MotionPhotoBinder.bind_to_motion_photo(
        image_path=img_file,
        video_path=vid_file,
        output_path=motion_photo_out,
        presentation_timestamp_us=1500000,
    )

    assert result_path.exists()
    assert MotionPhotoBinder.is_motion_photo(result_path) is True

    # 2. Verify JPEG integrity: must still start with standard JPEG SOI marker (0xFF 0xD8)
    bound_bytes = result_path.read_bytes()
    assert bound_bytes.startswith(b"\xff\xd8")
    assert b"GCamera:MicroVideo" in bound_bytes
    assert b"GCamera:MicroVideoOffset" in bound_bytes

    # 3. Extract embedded video from the single Motion Photo
    success = MotionPhotoBinder.extract_embedded_video(
        motion_photo_path=result_path,
        output_video_path=extracted_video_out,
    )

    assert success is True
    assert extracted_video_out.exists()
    assert extracted_video_out.read_bytes() == sample_video
