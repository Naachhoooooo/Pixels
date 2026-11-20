#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "Pillow>=10.3.0",
#     "pillow-heif>=0.16.0",
#     "typer>=0.12.0",
#     "typing-extensions>=4.10.0",
# ]
# ///
r"""
Motion Photo Binder v4.1.0 (Production Release)

Generate unified Google & Samsung Motion Photos from Apple Live Photos
(.HEIC/.JPG + .MOV), compatible with Google Photos, Samsung Gallery,
Immich, Android, and Windows.

USAGE
-----
  uv run motion_binder.py [OPTIONS] <source_folder> --dest <dest_folder>
  python motion_binder.py [OPTIONS] <source_folder> --dest <dest_folder>

EXAMPLES
--------
  uv run motion_binder.py "C:\Users\Nachoo\Pictures\iOS Syncer" -d "D:\Backup\Photos"
  uv run motion_binder.py "C:\Users\Nachoo\Pictures\iOS Syncer" -d "D:\Backup\Photos" -f heic
  uv run motion_binder.py "C:\Users\Nachoo\Pictures\iOS Syncer" -d "D:\Backup\Photos" --include-standalone
  uv run motion_binder.py "C:\Users\Nachoo\Pictures\iOS Syncer" -d "D:\Backup\Photos" --prefer-edited
  uv run motion_binder.py IMG_1234.HEIC --video IMG_1234.MOV -o IMG_1234_motion.jpg
  uv run motion_binder.py IMG_1234_motion.jpg --extract -o video.mp4

OPTIONS
-------
  --dest, -d DIR         Destination backup directory (created if missing)
  --format, -f FMT       Target container format: jpeg or heic (default: jpeg)
  --include-standalone   Also copy/convert standalone non-Live media (default: False)
  --prefer-edited        Only bind edited IMG_E1234 and skip original (default: False)
  --workers, -w N        Number of concurrent worker threads (default: CPU cores or 8)
  --strict-uuid          Require both files to have matching ContentIdentifier UUIDs
  --max-duration SEC     Maximum allowed companion video duration in seconds (default: 10.0)
  --samsung-sef          Append legacy Samsung SEF ('SEFT') binary trailer at EOF
  --skip-existing        Skip files that already exist in destination (default: True)
  --overwrite            Overwrite existing destination files
  --dry-run              Display planned changes table and exit without modifying disk
  --yes, -y              Auto-confirm planned changes without waiting for [Enter]
  --report FILE          Save cryptographic SHA-256 JSON audit report to FILE
  --video FILE           Companion video path (when binding a single pair)
  --output, -o FILE      Output path (for single photo bind or --extract)
  --extract              Extract embedded MP4 companion video from Motion Photo
  --help                 Show this help message
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import logging
import os
import plistlib
import queue
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import zlib
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Optional
from typing_extensions import Annotated
import typer

# ─────────────────────────────────────────────
#  ANSI Colors & Console Setup
# ─────────────────────────────────────────────
RED    = "\033[91m"
GREEN  = "\033[92m"
YELLOW = "\033[93m"
BLUE   = "\033[94m"
RST    = "\033[0m"

STREAM_CHUNK_SIZE = 1024 * 1024  # 1 MB streaming buffer

if sys.platform == "win32":
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")

logging.basicConfig(
    level=logging.WARNING,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("motion_binder")

OFFSET_REGEX = re.compile(rb'GCamera:MicroVideoOffset[=>\x22\s]+(\d+)')
CONTAINER_LEN_REGEX = re.compile(
    rb'Item:Semantic[=>\x22\s]+MotionPhoto[\s\S]{1,256}?Item:Length[=>\x22\s]+(\d+)'
)

IMAGE_EXTS = {".heic", ".jpg", ".jpeg", ".png", ".webp", ".dng", ".tif", ".tiff"}
VIDEO_EXTS = {".mov", ".mp4", ".m4v"}
HEVC_FOURCCS = {"hvc1", "hev1"}

try:
    import pillow_heif
    from PIL import Image, ImageOps

    pillow_heif.register_heif_opener()
    HEIF_AVAILABLE = True
except ImportError:
    HEIF_AVAILABLE = False


class DependencyError(RuntimeError):
    """Raised when required external CLI binaries or Python libraries are missing."""


@dataclass
class LivePhotoPair:
    """Represents a resolved Live Photo pair ready for binding."""
    image_path: Path
    video_path: Path
    aae_path: Optional[Path] = None
    is_edited_variant: bool = False
    match_method: str = "filename"


@dataclass
class StandaloneAsset:
    """Represents a non-Live standalone photo or video in the same folder."""
    source_path: Path
    asset_type: str  # 'image' or 'video'
    is_edited_variant: bool = False


@dataclass
class DiscoveryPlan:
    """Complete inventory of a source directory."""
    live_pairs: list[LivePhotoPair]
    standalone_assets: list[StandaloneAsset]


@dataclass
class PlannedChange:
    """Represents a single verified operation to be displayed in pre-flight confirmation."""
    index: int
    action: str  # 'BIND_LIVE', 'SKIP_EXISTS', 'COPY_STANDALONE', 'CONVERT_STANDALONE'
    source_desc: str
    dest_path: Path
    variant_tag: str  # 'ORIGINAL', 'EDITED', or 'SINGLE'
    total_src_bytes: int
    pair: Optional[LivePhotoPair] = None
    standalone: Optional[StandaloneAsset] = None


@dataclass
class BindingResult:
    """Outcome of a single Live Photo binding or standalone sync operation."""
    success: bool
    item_type: str
    stem: str
    output_path: Path
    original_image_size: int
    original_video_size: int
    final_size: int
    video_sha256: str = ""
    presentation_timestamp_us: int = 0
    keyframe_source: str = "n/a"
    extracted_video_sha256: Optional[str] = None
    verification_passed: bool = False
    image_content_id: Optional[str] = None
    video_content_id: Optional[str] = None
    uuid_matched: bool = False
    video_codec: str = "unknown"
    color_profile_preserved: bool = False
    is_edited_variant: bool = False
    duration_ms: float = 0.0
    error: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["output_path"] = str(self.output_path)
        return d


def verify_dependencies(require_heif: bool = False) -> tuple[str, str]:
    """Ensures exiftool, ffmpeg, and optional pillow-heif are available prior to execution."""
    exiftool_bin = shutil.which("exiftool")
    ffmpeg_bin = shutil.which("ffmpeg")

    missing: list[str] = []
    if not exiftool_bin:
        missing.append("exiftool (Install via: winget install OliverBetz.ExifTool)")
    if not ffmpeg_bin:
        missing.append("ffmpeg (Install via: winget install Gyan.FFmpeg)")
    if require_heif and not HEIF_AVAILABLE:
        missing.append("pillow-heif & Pillow (Install via: pip install pillow-heif Pillow)")

    if missing:
        raise DependencyError(
            "Missing required production dependencies:\n  - " + "\n  - ".join(missing)
        )
    return exiftool_bin, ffmpeg_bin


class ExifToolDaemon:
    """
    Persistent ExifTool background process using -stay_open to avoid Perl startup overhead.
    Configured with '-charset filename=utf8' so Unicode paths on Windows/Linux work reliably.
    """

    def __init__(self, exiftool_path: str = "exiftool") -> None:
        self.exiftool_path = exiftool_path
        self._proc: Optional[subprocess.Popen[bytes]] = None
        self._cmd_num = 0
        self._start()

    def _start(self) -> None:
        creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        self._proc = subprocess.Popen(
            [
                self.exiftool_path,
                "-charset",
                "filename=utf8",
                "-stay_open",
                "True",
                "-@",
                "-",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=creationflags,
        )

    def execute(self, args: list[str]) -> str:
        if not self._proc or self._proc.poll() is not None:
            self._start()
        assert self._proc and self._proc.stdin and self._proc.stdout

        self._cmd_num += 1
        sentinel = f"{{ready{self._cmd_num}}}".encode("utf-8")
        payload = "\n".join(args + [f"-execute{self._cmd_num}", ""])
        try:
            self._proc.stdin.write(payload.encode("utf-8"))
            self._proc.stdin.flush()
        except OSError:
            # Daemon died mid-pipe; restart once and retry
            self._start()
            assert self._proc and self._proc.stdin and self._proc.stdout
            self._proc.stdin.write(payload.encode("utf-8"))
            self._proc.stdin.flush()

        output_chunks: list[bytes] = []
        while True:
            line = self._proc.stdout.readline()
            if not line:
                break
            if sentinel in line:
                output_chunks.append(line.replace(sentinel, b""))
                break
            output_chunks.append(line)

        return b"".join(output_chunks).decode("utf-8", errors="replace").strip()

    def close(self) -> None:
        if self._proc and self._proc.poll() is None:
            try:
                if self._proc.stdin:
                    self._proc.stdin.write(b"-stay_open\nFalse\n")
                    self._proc.stdin.flush()
                self._proc.wait(timeout=3)
            except Exception:
                self._proc.kill()


class ExifToolPool:
    """Thread-safe pool of persistent ExifTool daemons."""

    def __init__(self, size: int, exiftool_path: str = "exiftool") -> None:
        self._queue: queue.Queue[ExifToolDaemon] = queue.Queue()
        self._daemons: list[ExifToolDaemon] = []
        for _ in range(max(1, size)):
            d = ExifToolDaemon(exiftool_path)
            self._daemons.append(d)
            self._queue.put(d)

    def acquire(self) -> ExifToolDaemon:
        return self._queue.get()

    def release(self, daemon: ExifToolDaemon) -> None:
        self._queue.put(daemon)

    def close_all(self) -> None:
        for d in self._daemons:
            d.close()


def build_samsung_sef_trailer(video_bytes_len: int) -> bytes:
    """
    Builds a Samsung Extended Format (SEF) binary trailer ('SEFH' ... 'SEFT')
    for legacy Samsung Gallery parsers.
    """
    key_name = b"MotionPhoto_Data"
    key_len = len(key_name)
    sef_block = (
        b"SEFH"
        + struct.pack("<I", 1)          # Version / count
        + struct.pack("<H", 0x0A30)     # Data type tag (MotionPhoto_Data = 0x0A30)
        + struct.pack("<I", key_len)
        + key_name
        + struct.pack("<I", video_bytes_len)
        + b"SEFT"
    )
    return sef_block


def strip_samsung_sef_if_present(data: bytes) -> bytes:
    """Removes a trailing Samsung SEF block if present at the end of an extracted stream."""
    if len(data) >= 34 and data.endswith(b"SEFT"):
        idx = data.rfind(b"SEFH", len(data) - 64)
        if idx != -1:
            return data[:idx]
    return data


def _extract_timestamp_from_dict(d: dict[str, Any]) -> Optional[int]:
    """Recursively searches a plist dictionary for known Apple Live Photo keyframe keys."""
    for key in ("stillImageTime", "keyPhotoTime", "adjustmentTimestamp"):
        val = d.get(key)
        if isinstance(val, (int, float)) and val >= 0:
            return int(float(val) * 1_000_000)
        if isinstance(val, dict):
            # CMTime dictionary structure: {'value': ..., 'timescale': ...}
            cm_val = val.get("value")
            cm_scale = val.get("timescale")
            if isinstance(cm_val, (int, float)) and isinstance(cm_scale, (int, float)) and cm_scale > 0:
                return int((float(cm_val) / float(cm_scale)) * 1_000_000)
    return None


def parse_aae_keyframe_us(aae_path: Optional[Path]) -> Optional[int]:
    """
    Attempts to parse an Apple .AAE sidecar plist (including nested or zlib-compressed
    adjustmentData blobs) for custom Live Photo keyframe timestamps.
    """
    if not aae_path or not aae_path.exists():
        return None
    try:
        with open(aae_path, "rb") as f:
            plist_data = plistlib.load(f)
        if not isinstance(plist_data, dict):
            return None

        direct = _extract_timestamp_from_dict(plist_data)
        if direct is not None:
            return direct

        adj_blob = plist_data.get("adjustmentData")
        if isinstance(adj_blob, bytes):
            for candidate_bytes in (adj_blob,):
                try:
                    decompressed = zlib.decompress(candidate_bytes)
                    nested = plistlib.loads(decompressed)
                    if isinstance(nested, dict):
                        res = _extract_timestamp_from_dict(nested)
                        if res is not None:
                            return res
                except Exception:
                    pass
                try:
                    nested = plistlib.loads(candidate_bytes)
                    if isinstance(nested, dict):
                        res = _extract_timestamp_from_dict(nested)
                        if res is not None:
                            return res
                except Exception:
                    pass
    except Exception:
        pass
    return None


def compute_file_sha256(path: Path) -> tuple[int, str]:
    """Streams a file in 1MB chunks and returns (byte_length, sha256_hex)."""
    h = hashlib.sha256()
    total = 0
    with open(path, "rb") as f:
        while chunk := f.read(STREAM_CHUNK_SIZE):
            total += len(chunk)
            h.update(chunk)
    return total, h.hexdigest()


class MotionPhotoBinder:
    """Production-grade engine for binding Apple Live Photos into Universal Motion Photos."""

    def __init__(
        self,
        exiftool_path: str,
        ffmpeg_path: str,
        pool_size: int = 1,
    ) -> None:
        self.exiftool_path = exiftool_path
        self.ffmpeg_path = ffmpeg_path
        self._pool = ExifToolPool(pool_size, exiftool_path)

    def close(self) -> None:
        self._pool.close_all()

    def _exec_exiftool(self, args: list[str]) -> str:
        daemon = self._pool.acquire()
        try:
            return daemon.execute(args)
        finally:
            self._pool.release(daemon)

    def get_pair_metadata(self, image_path: Path, video_path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
        """Reads metadata for BOTH image and video in a single ExifTool invocation."""
        try:
            out = self._exec_exiftool([
                "-j",
                "-n",
                "-ee",
                "-ContentIdentifier",
                "-MediaGroupUUID",
                "-CompressorID",
                "-Duration",
                "-StillImageTime",
                "-LivePhotoAuto",
                "-MediaDuration",
                "-TrackDuration",
                "-MicroVideoOffset",
                str(image_path),
                str(video_path),
            ])
            parsed = json.loads(out)
            if isinstance(parsed, list) and len(parsed) == 2:
                return parsed[0], parsed[1]
        except Exception as exc:
            logger.debug("Failed reading batch metadata for %s: %s", image_path.name, exc)
        return {}, {}

    @staticmethod
    def resolve_presentation_timestamp_us(
        vid_meta: dict[str, Any],
        aae_path: Optional[Path] = None,
    ) -> tuple[int, str]:
        aae_ts = parse_aae_keyframe_us(aae_path)
        if aae_ts is not None and aae_ts >= 0:
            return aae_ts, "aae_sidecar"

        still_time = vid_meta.get("StillImageTime")
        if still_time is not None:
            try:
                val = float(still_time)
                if val >= 0:
                    return int(val * 1_000_000), "still_image_time"
            except (ValueError, TypeError):
                pass

        dur_sec = float(
            vid_meta.get("Duration")
            or vid_meta.get("MediaDuration")
            or vid_meta.get("TrackDuration")
            or 3.0
        )
        return int((dur_sec / 2.0) * 1_000_000), "midpoint"

    @staticmethod
    def _build_xmp(mime_type: str, video_offset: int, presentation_us: int, padding: int = 0) -> str:
        return (
            '<x:xmpmeta xmlns:x="adobe:ns:meta/">\n'
            ' <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n'
            '  <rdf:Description rdf:about=""\n'
            '    xmlns:GCamera="http://ns.google.com/photos/1.0/camera/"\n'
            '    GCamera:MotionPhoto="1"\n'
            '    GCamera:MotionPhotoVersion="1"\n'
            f'    GCamera:MotionPhotoPresentationTimestampUs="{presentation_us}"\n'
            '    GCamera:MicroVideo="1"\n'
            '    GCamera:MicroVideoVersion="1"\n'
            f'    GCamera:MicroVideoOffset="{video_offset}"\n'
            f'    GCamera:MicroVideoPresentationTimestampUs="{presentation_us}"/>\n'
            '  <rdf:Description rdf:about=""\n'
            '    xmlns:Container="http://ns.google.com/photos/1.0/container/"\n'
            '    xmlns:Item="http://ns.google.com/photos/1.0/container/item/">\n'
            '   <Container:Directory>\n'
            '    <rdf:Seq>\n'
            '     <rdf:li rdf:parseType="Resource">\n'
            f'      <Item:Mime>{mime_type}</Item:Mime>\n'
            '      <Item:Semantic>Primary</Item:Semantic>\n'
            '      <Item:Length>0</Item:Length>\n'
            f'      <Item:Padding>{padding}</Item:Padding>\n'
            '     </rdf:li>\n'
            '     <rdf:li rdf:parseType="Resource">\n'
            '      <Item:Mime>video/mp4</Item:Mime>\n'
            '      <Item:Semantic>MotionPhoto</Item:Semantic>\n'
            f'      <Item:Length>{video_offset}</Item:Length>\n'
            '      <Item:Padding>0</Item:Padding>\n'
            '     </rdf:li>\n'
            '    </rdf:Seq>\n'
            '   </Container:Directory>\n'
            '  </rdf:Description>\n'
            ' </rdf:RDF>\n'
            '</x:xmpmeta>'
        )

    def process_standalone(
        self,
        asset: StandaloneAsset,
        output_path: Path,
        convert_heic_to_jpeg: bool = True,
        preserve_timestamps: bool = True,
    ) -> BindingResult:
        """Copies or converts a standalone photo or video to the backup destination."""
        start_time = time.perf_counter()
        src = asset.source_path
        stem = src.stem
        item_type = f"standalone_{asset.asset_type}"

        if not src.exists():
            return BindingResult(
                success=False,
                item_type=item_type,
                stem=stem,
                output_path=output_path,
                original_image_size=0,
                original_video_size=0,
                final_size=0,
                error=f"Standalone source does not exist: {src}",
            )

        src_stat = src.stat()
        src_size = src_stat.st_size
        output_path.parent.mkdir(parents=True, exist_ok=True)
        tid = threading.get_ident()
        staging_path = output_path.with_name(f".{output_path.stem}.{tid}.part{output_path.suffix}")
        color_preserved = False

        try:
            if (
                asset.asset_type == "image"
                and src.suffix.lower() == ".heic"
                and output_path.suffix.lower() in {".jpg", ".jpeg"}
                and convert_heic_to_jpeg
            ):
                if not HEIF_AVAILABLE:
                    raise DependencyError("pillow-heif is required to convert standalone .HEIC to .JPG.")
                with Image.open(src) as img_obj:
                    transposed = ImageOps.exif_transpose(img_obj)
                    save_kwargs: dict[str, Any] = {"format": "JPEG", "quality": 95, "subsampling": 0}
                    icc_profile = img_obj.info.get("icc_profile")
                    if icc_profile:
                        save_kwargs["icc_profile"] = icc_profile
                        color_preserved = True
                    transposed.save(staging_path, **save_kwargs)

                self._exec_exiftool([
                    "-overwrite_original",
                    "-TagsFromFile", str(src),
                    "-all:all>all:all",
                    "-Orientation#=1",
                    str(staging_path),
                ])
            else:
                shutil.copy2(src, staging_path)

            final_size = staging_path.stat().st_size
            os.replace(staging_path, output_path)

            if preserve_timestamps:
                try:
                    os.utime(output_path, (src_stat.st_atime, src_stat.st_mtime))
                except OSError:
                    pass

            elapsed_ms = (time.perf_counter() - start_time) * 1000.0
            return BindingResult(
                success=True,
                item_type=item_type,
                stem=stem,
                output_path=output_path,
                original_image_size=src_size if asset.asset_type == "image" else 0,
                original_video_size=src_size if asset.asset_type == "video" else 0,
                final_size=final_size,
                verification_passed=True,
                color_profile_preserved=color_preserved,
                is_edited_variant=asset.is_edited_variant,
                duration_ms=elapsed_ms,
            )
        except Exception as exc:
            staging_path.unlink(missing_ok=True)
            elapsed_ms = (time.perf_counter() - start_time) * 1000.0
            return BindingResult(
                success=False,
                item_type=item_type,
                stem=stem,
                output_path=output_path,
                original_image_size=src_size if asset.asset_type == "image" else 0,
                original_video_size=src_size if asset.asset_type == "video" else 0,
                final_size=0,
                is_edited_variant=asset.is_edited_variant,
                duration_ms=elapsed_ms,
                error=str(exc),
            )

    def bind(
        self,
        pair: LivePhotoPair,
        output_path: Path,
        verify: bool = True,
        strict_uuid: bool = False,
        max_duration_sec: float = 10.0,
        append_samsung_sef: bool = False,
        preserve_timestamps: bool = True,
    ) -> BindingResult:
        start_time = time.perf_counter()
        image_path = pair.image_path
        video_path = pair.video_path
        stem = image_path.stem

        if not image_path.exists() or not video_path.exists():
            return BindingResult(
                success=False,
                item_type="motion_photo",
                stem=stem,
                output_path=output_path,
                original_image_size=image_path.stat().st_size if image_path.exists() else 0,
                original_video_size=0,
                final_size=0,
                error="Source image or companion video file does not exist.",
            )

        img_stat = image_path.stat()
        img_size = img_stat.st_size

        img_meta, vid_meta = self.get_pair_metadata(image_path, video_path)
        img_uuid = (
            str(img_meta.get("ContentIdentifier") or img_meta.get("MediaGroupUUID") or "").strip()
            or None
        )
        vid_uuid = (
            str(vid_meta.get("ContentIdentifier") or vid_meta.get("MediaGroupUUID") or "").strip()
            or None
        )
        compressor_id = str(vid_meta.get("CompressorID") or "").strip().lower() or "unknown"

        dur_sec = float(
            vid_meta.get("Duration")
            or vid_meta.get("MediaDuration")
            or vid_meta.get("TrackDuration")
            or 0.0
        )

        # 1. Explicit UUID Mismatch Guard: If both files have UUIDs and they differ, NEVER bind them.
        if img_uuid and vid_uuid:
            uuid_matched = img_uuid.lower() == vid_uuid.lower()
            if not uuid_matched:
                return BindingResult(
                    success=False,
                    item_type="motion_photo",
                    stem=stem,
                    output_path=output_path,
                    original_image_size=img_size,
                    original_video_size=0,
                    final_size=0,
                    image_content_id=img_uuid,
                    video_content_id=vid_uuid,
                    uuid_matched=False,
                    video_codec=compressor_id,
                    error=f"Rejected pair: ContentIdentifier UUID mismatch ({img_uuid} vs {vid_uuid}).",
                )
        else:
            uuid_matched = False
            if strict_uuid:
                return BindingResult(
                    success=False,
                    item_type="motion_photo",
                    stem=stem,
                    output_path=output_path,
                    original_image_size=img_size,
                    original_video_size=0,
                    final_size=0,
                    image_content_id=img_uuid,
                    video_content_id=vid_uuid,
                    uuid_matched=False,
                    video_codec=compressor_id,
                    error=f"Rejected pair (--strict-uuid): Missing ContentIdentifier (img={img_uuid}, vid={vid_uuid}).",
                )

        # 2. Unconditional Duration Sanity Guard: Prevent fusing full-length videos into still photos.
        if dur_sec > max_duration_sec:
            return BindingResult(
                success=False,
                item_type="motion_photo",
                stem=stem,
                output_path=output_path,
                original_image_size=img_size,
                original_video_size=0,
                final_size=0,
                image_content_id=img_uuid,
                video_content_id=vid_uuid,
                uuid_matched=uuid_matched,
                video_codec=compressor_id,
                error=f"Rejected pair: Video duration ({dur_sec:.1f}s) exceeds max Live Photo limit ({max_duration_sec:.1f}s).",
            )

        presentation_us, kf_source = self.resolve_presentation_timestamp_us(vid_meta, pair.aae_path)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        ext = image_path.suffix.lower()
        out_ext = output_path.suffix.lower()
        is_heic_out = out_ext == ".heic"
        mime_type = "image/heic" if is_heic_out else "image/jpeg"

        tid = threading.get_ident()
        staging_path = output_path.with_name(f".{output_path.stem}.{tid}.part{out_ext}")
        temp_mp4: Optional[Path] = None
        temp_xmp: Optional[Path] = None
        color_preserved = False

        try:
            # Remux QuickTime MOV to clean ISO FastStart MP4 with codec-aware FourCC tagging
            active_video_path = video_path
            if video_path.suffix.lower() == ".mov":
                temp_mp4 = output_path.with_name(f".{output_path.stem}.{tid}.temp.mp4")
                cmd_ffmpeg = [
                    self.ffmpeg_path,
                    "-nostdin",
                    "-y",
                    "-v", "error",
                    "-i", str(video_path),
                    "-map", "0:v:0",
                    "-map", "0:a:0?",
                    "-c:v", "copy",
                    "-c:a", "aac",
                ]
                # Only stamp -tag:v hvc1 if the stream is actually HEVC (hvc1/hev1)
                if compressor_id in HEVC_FOURCCS:
                    cmd_ffmpeg += ["-tag:v", "hvc1"]
                elif compressor_id == "avc1":
                    cmd_ffmpeg += ["-tag:v", "avc1"]

                cmd_ffmpeg += ["-movflags", "+faststart", str(temp_mp4)]

                creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
                r_ff = subprocess.run(
                    cmd_ffmpeg,
                    capture_output=True,
                    text=True,
                    check=False,
                    creationflags=creationflags,
                )
                if r_ff.returncode == 0 and temp_mp4.exists() and temp_mp4.stat().st_size > 0:
                    active_video_path = temp_mp4
                else:
                    raise RuntimeError(f"FFmpeg MP4 remux failed: {r_ff.stderr.strip()}")

            # Stream-compute SHA-256 and exact byte length without loading entire video into RAM
            video_len, video_hash = compute_file_sha256(active_video_path)
            sef_trailer = build_samsung_sef_trailer(video_len) if append_samsung_sef else b""
            total_tail_offset = video_len + len(sef_trailer)

            # Native HEIC output wraps the video payload inside a top-level ISO-BMFF 'mpvd' box
            padding_bytes = 8 if is_heic_out else 0

            temp_xmp = output_path.with_name(f".{output_path.stem}.{tid}.temp.xmp")
            temp_xmp.write_text(
                self._build_xmp(mime_type, total_tail_offset, presentation_us, padding=padding_bytes),
                encoding="utf-8",
            )

            if ext == ".heic" and not is_heic_out:
                if not HEIF_AVAILABLE:
                    raise DependencyError("pillow-heif is required to convert .HEIC to .JPG.")

                with Image.open(image_path) as img_obj:
                    transposed = ImageOps.exif_transpose(img_obj)
                    save_kwargs: dict[str, Any] = {"format": "JPEG", "quality": 95, "subsampling": 0}
                    icc_profile = img_obj.info.get("icc_profile")
                    if icc_profile:
                        save_kwargs["icc_profile"] = icc_profile
                        color_preserved = True
                    transposed.save(staging_path, **save_kwargs)

                self._exec_exiftool([
                    "-overwrite_original",
                    "-TagsFromFile", str(image_path),
                    "-all:all>all:all",
                    "-Orientation#=1",
                    f"-xmp<={temp_xmp}",
                    str(staging_path),
                ])
            else:
                shutil.copy2(image_path, staging_path)
                self._exec_exiftool([
                    "-overwrite_original",
                    f"-xmp<={temp_xmp}",
                    str(staging_path),
                ])

            # Stream-append optional mpvd header + MP4 video + optional Samsung SEF trailer
            with open(staging_path, "ab") as fout, open(active_video_path, "rb") as fin:
                if is_heic_out:
                    fout.write(struct.pack(">I4s", 8 + total_tail_offset, b"mpvd"))
                shutil.copyfileobj(fin, fout, length=STREAM_CHUNK_SIZE)
                if sef_trailer:
                    fout.write(sef_trailer)

            final_size = staging_path.stat().st_size

            # Stream-verify embedded video SHA-256 directly from disk
            verification_ok = False
            extracted_hash = None
            if verify:
                h_verify = hashlib.sha256()
                remaining = video_len
                with open(staging_path, "rb") as f:
                    f.seek(-total_tail_offset, os.SEEK_END)
                    while remaining > 0:
                        chunk = f.read(min(STREAM_CHUNK_SIZE, remaining))
                        if not chunk:
                            break
                        h_verify.update(chunk)
                        remaining -= len(chunk)
                extracted_hash = h_verify.hexdigest()
                if extracted_hash != video_hash:
                    raise ValueError(f"SHA-256 mismatch! Source: {video_hash}, Tail: {extracted_hash}")
                verification_ok = True

            os.replace(staging_path, output_path)
            if preserve_timestamps:
                try:
                    os.utime(output_path, (img_stat.st_atime, img_stat.st_mtime))
                except OSError:
                    pass

            elapsed_ms = (time.perf_counter() - start_time) * 1000.0
            return BindingResult(
                success=True,
                item_type="motion_photo",
                stem=stem,
                output_path=output_path,
                original_image_size=img_size,
                original_video_size=video_len,
                final_size=final_size,
                video_sha256=video_hash,
                presentation_timestamp_us=presentation_us,
                keyframe_source=kf_source,
                extracted_video_sha256=extracted_hash,
                verification_passed=verification_ok,
                image_content_id=img_uuid,
                video_content_id=vid_uuid,
                uuid_matched=uuid_matched,
                video_codec=compressor_id,
                color_profile_preserved=color_preserved,
                is_edited_variant=pair.is_edited_variant,
                duration_ms=elapsed_ms,
            )

        except Exception as exc:
            elapsed_ms = (time.perf_counter() - start_time) * 1000.0
            return BindingResult(
                success=False,
                item_type="motion_photo",
                stem=stem,
                output_path=output_path,
                original_image_size=img_size,
                original_video_size=0,
                final_size=0,
                image_content_id=img_uuid,
                video_content_id=vid_uuid,
                uuid_matched=uuid_matched,
                video_codec=compressor_id,
                is_edited_variant=pair.is_edited_variant,
                duration_ms=elapsed_ms,
                error=str(exc),
            )
        finally:
            for tmp in (staging_path, temp_mp4, temp_xmp):
                if tmp:
                    tmp.unlink(missing_ok=True)

    def extract(self, motion_photo_path: Path, output_video_path: Path) -> bool:
        """Extracts the embedded MP4 video from a bound Motion Photo."""
        if not motion_photo_path.exists():
            sys.stderr.write(f"\n  {RED}✖{RST}  [ERROR] File does not exist: {motion_photo_path}\n\n")
            return False

        offset: Optional[int] = None
        out = self._exec_exiftool(["-s3", "-MicroVideoOffset", str(motion_photo_path)])
        if out.strip().isdigit():
            offset = int(out.strip())

        if not offset:
            with open(motion_photo_path, "rb") as f:
                header = f.read(524288)  # Scan first 512 KB for XMP metadata
                match = OFFSET_REGEX.search(header) or CONTAINER_LEN_REGEX.search(header)
                if match:
                    offset = int(match.group(1).decode("ascii"))

        file_size = motion_photo_path.stat().st_size
        if not offset or offset <= 0 or offset >= file_size:
            sys.stderr.write(
                f"\n  {RED}✖{RST}  [ERROR] Invalid or missing MicroVideoOffset ({offset}) in {motion_photo_path.name}\n\n"
            )
            return False

        output_video_path.parent.mkdir(parents=True, exist_ok=True)
        staging_vid = output_video_path.with_name(f".{output_video_path.name}.part")

        try:
            # Check if a 34..64 byte Samsung SEF trailer sits at the very end of the file
            sef_len = 0
            with open(motion_photo_path, "rb") as f:
                tail_check_len = min(64, offset)
                f.seek(-tail_check_len, os.SEEK_END)
                tail_bytes = f.read(tail_check_len)
                if tail_bytes.endswith(b"SEFT") and b"SEFH" in tail_bytes:
                    sef_idx = tail_bytes.rfind(b"SEFH")
                    sef_len = len(tail_bytes) - sef_idx

            video_bytes_to_copy = offset - sef_len
            remaining = video_bytes_to_copy

            with open(motion_photo_path, "rb") as fin, open(staging_vid, "wb") as fout:
                fin.seek(-offset, os.SEEK_END)
                while remaining > 0:
                    chunk = fin.read(min(STREAM_CHUNK_SIZE, remaining))
                    if not chunk:
                        break
                    fout.write(chunk)
                    remaining -= len(chunk)

            os.replace(staging_vid, output_video_path)
            sys.stderr.write(
                f"\n  {GREEN}✔{RST}  Extracted {round(video_bytes_to_copy / 1024, 1)} KB video -> {output_video_path}\n\n"
            )
            return True
        except Exception as exc:
            staging_vid.unlink(missing_ok=True)
            sys.stderr.write(f"\n  {RED}✖{RST}  [ERROR] Extraction failed: {exc}\n\n")
            return False


def discover_directory_inventory(root_dir: Path, keep_both_versions: bool = True) -> DiscoveryPlan:
    """
    Scans a directory for Live Photo pairs and standalone media.
    - When `keep_both_versions=True` (default): Keeps BOTH the original Live Photo (IMG_1234)
      AND the edited Live Photo (IMG_E1234) as separate bound files.
      If IMG_E1234.HEIC was exported without its own IMG_E1234.MOV, it shares IMG_1234.MOV
      so both your original and edited Live Photos remain playable Live Photos.
    - When `keep_both_versions=False` (--prefer-edited): Only binds IMG_E1234 and skips IMG_1234.
    """
    dir_groups: dict[Path, dict[str, dict[str, Path]]] = {}

    for f in root_dir.rglob("*"):
        if f.is_file() and not f.name.startswith("."):
            dir_groups.setdefault(f.parent, {}).setdefault(f.stem.upper(), {})[f.suffix.lower()] = f

    live_pairs: list[LivePhotoPair] = []
    standalone_assets: list[StandaloneAsset] = []
    edit_re = re.compile(r"^([A-Z]{3}_)E(\d{4}.*)$")

    for folder in sorted(dir_groups.keys(), key=str):
        stems = dir_groups[folder]
        consumed_stems: set[str] = set()

        # Pass 1: Inspect edited variants (IMG_E1234)
        for stem_upper, exts in sorted(stems.items()):
            m = edit_re.match(stem_upper)
            if not m:
                continue
            base_stem = f"{m.group(1)}{m.group(2)}"
            base_exts = stems.get(base_stem, {})

            img = exts.get(".heic") or exts.get(".jpg") or exts.get(".jpeg")
            vid = (
                exts.get(".mov")
                or exts.get(".mp4")
                or base_exts.get(".mov")
                or base_exts.get(".mp4")
            )
            aae = exts.get(".aae") or base_exts.get(".aae")

            if img and vid:
                live_pairs.append(
                    LivePhotoPair(
                        image_path=img,
                        video_path=vid,
                        aae_path=aae,
                        is_edited_variant=True,
                    )
                )
                consumed_stems.add(stem_upper)
                if not keep_both_versions:
                    consumed_stems.add(base_stem)
            else:
                for ext, path in exts.items():
                    if ext in IMAGE_EXTS:
                        standalone_assets.append(StandaloneAsset(path, "image", is_edited_variant=True))
                    elif ext in VIDEO_EXTS:
                        standalone_assets.append(StandaloneAsset(path, "video", is_edited_variant=True))
                consumed_stems.add(stem_upper)
                if not keep_both_versions:
                    consumed_stems.add(base_stem)

        # Pass 2: Standard original pairs (IMG_1234) & standalone files
        for stem_upper, exts in sorted(stems.items()):
            if stem_upper in consumed_stems:
                continue

            img = exts.get(".heic") or exts.get(".jpg") or exts.get(".jpeg")
            vid = exts.get(".mov") or exts.get(".mp4")
            aae = exts.get(".aae") if not keep_both_versions else None

            if img and vid:
                live_pairs.append(
                    LivePhotoPair(
                        image_path=img,
                        video_path=vid,
                        aae_path=aae,
                        is_edited_variant=False,
                    )
                )
                for ext, path in exts.items():
                    if path not in (img, vid, exts.get(".aae")) and ext in IMAGE_EXTS:
                        standalone_assets.append(StandaloneAsset(path, "image", is_edited_variant=False))
            else:
                for ext, path in exts.items():
                    if ext in IMAGE_EXTS:
                        standalone_assets.append(StandaloneAsset(path, "image", is_edited_variant=False))
                    elif ext in VIDEO_EXTS:
                        standalone_assets.append(StandaloneAsset(path, "video", is_edited_variant=False))

    live_pairs.sort(key=lambda p: str(p.image_path))
    standalone_assets.sort(key=lambda a: str(a.source_path))
    return DiscoveryPlan(live_pairs=live_pairs, standalone_assets=standalone_assets)


def build_execution_plan(
    plan: DiscoveryPlan,
    source_dir: Path,
    dest_dir: Path,
    target_format: str,
    include_standalone: bool,
    skip_existing: bool,
    overwrite: bool,
) -> list[PlannedChange]:
    """Generates the exact list of file operations to display before asking for confirmation."""
    target_ext = ".jpg" if target_format == "jpeg" else ".heic"
    changes: list[PlannedChange] = []
    idx = 0

    for pair in plan.live_pairs:
        idx += 1
        img, vid = pair.image_path, pair.video_path
        rel_folder = img.parent.relative_to(source_dir) if source_dir in img.parents else Path(".")
        out_target = dest_dir / rel_folder / f"{img.stem}{target_ext}"
        src_bytes = img.stat().st_size + vid.stat().st_size
        variant = "EDITED" if pair.is_edited_variant else "ORIGINAL"

        if out_target.exists() and skip_existing and not overwrite:
            action = "SKIP_EXISTS"
        else:
            action = "BIND_LIVE"

        changes.append(
            PlannedChange(
                index=idx,
                action=action,
                source_desc=f"{img.name} + {vid.name}",
                dest_path=out_target,
                variant_tag=variant,
                total_src_bytes=src_bytes,
                pair=pair,
            )
        )

    if include_standalone:
        for asset in plan.standalone_assets:
            idx += 1
            src = asset.source_path
            rel_folder = src.parent.relative_to(source_dir) if source_dir in src.parents else Path(".")
            is_heic_conv = asset.asset_type == "image" and src.suffix.lower() == ".heic" and target_format == "jpeg"
            out_ext = ".jpg" if is_heic_conv else src.suffix.lower()
            out_target = dest_dir / rel_folder / f"{src.stem}{out_ext}"
            src_bytes = src.stat().st_size
            variant = "EDITED" if asset.is_edited_variant else "ORIGINAL"

            if out_target.exists() and skip_existing and not overwrite:
                action = "SKIP_EXISTS"
            elif is_heic_conv:
                action = "CONVERT_STANDALONE"
            else:
                action = "COPY_STANDALONE"

            changes.append(
                PlannedChange(
                    index=idx,
                    action=action,
                    source_desc=src.name,
                    dest_path=out_target,
                    variant_tag=variant,
                    total_src_bytes=src_bytes,
                    standalone=asset,
                )
            )

    return changes


def print_planned_changes_and_confirm(
    changes: list[PlannedChange],
    source_dir: Path,
    dest_dir: Path,
    ignored_standalone_count: int,
    auto_yes: bool = False,
    dry_run: bool = False,
) -> bool:
    """Prints a clean table of planned changes and waits for Enter confirmation."""
    bind_list = [c for c in changes if c.action == "BIND_LIVE"]
    standalone_list = [c for c in changes if c.action in ("COPY_STANDALONE", "CONVERT_STANDALONE")]
    skip_list = [c for c in changes if c.action == "SKIP_EXISTS"]
    active_bytes = sum(c.total_src_bytes for c in changes if c.action != "SKIP_EXISTS")

    print("\n" + "=" * 95)
    print("  PRE-FLIGHT EXECUTION PLAN")
    print("=" * 95)
    print(f"  Source Directory      : {source_dir.resolve()}")
    print(f"  Destination Directory : {dest_dir.resolve()}")
    print(f"  Planned Actions       : {len(bind_list)} Bind Live | {len(standalone_list)} Standalone | {len(skip_list)} Skip Existing")
    if ignored_standalone_count > 0:
        print(f"  Ignored Non-Live Files: {ignored_standalone_count} (Live-Only mode is active by default; use --include-standalone to sync)")
    print(f"  Active Payload Size   : {round(active_bytes / (1024 * 1024), 2)} MB")
    print("-" * 95)
    print(f"  {'#':<4} {'ACTION':<18} {'VERSION':<10} {'SOURCE FILES':<32} -> {'DESTINATION FILE'}")
    print("-" * 95)

    for c in changes:
        rel_dest = c.dest_path.relative_to(dest_dir) if dest_dir in c.dest_path.parents else c.dest_path.name
        size_mb = f"{c.total_src_bytes / (1024 * 1024):.1f}MB"
        print(
            f"  {c.index:<4d} {c.action:<18} {c.variant_tag:<10} "
            f"{c.source_desc:<32} -> {rel_dest} ({size_mb})"
        )

    print("=" * 95)

    if dry_run:
        print("[DRY-RUN] Simulation complete. Zero files were modified.")
        return False

    if not bind_list and not standalone_list:
        print("[INFO] Nothing new to process (all target files already exist).")
        return False

    if auto_yes:
        return True

    try:
        ans = input(
            f"\nPress [ENTER] to execute these {len(bind_list) + len(standalone_list)} changes, "
            "or type 'n' / 'q' to cancel: "
        ).strip().lower()
        if ans in ("", "y", "yes"):
            return True
        print("[CANCELLED] Operation aborted by user. No files were changed.")
        return False
    except (KeyboardInterrupt, EOFError):
        print("\n[CANCELLED] Interrupted by user. No files were changed.")
        return False


def execute_planned_changes(
    binder: MotionPhotoBinder,
    changes: list[PlannedChange],
    target_format: str,
    workers: int,
    strict_uuid: bool,
    max_duration_sec: float,
    append_samsung_sef: bool,
) -> list[BindingResult]:
    """Executes the confirmed plan with clean, live real-time logs."""
    active_changes = [c for c in changes if c.action != "SKIP_EXISTS"]
    total_active = len(active_changes)
    results: list[BindingResult] = []
    print_lock = threading.Lock()

    print(f"\n[START] Processing {total_active} items across {workers} worker threads...")
    print("-" * 95)

    completed = 0
    bound_count = 0
    standalone_count = 0
    failed_count = 0
    batch_start = time.perf_counter()

    def _worker(change: PlannedChange) -> BindingResult:
        if change.pair is not None:
            return binder.bind(
                pair=change.pair,
                output_path=change.dest_path,
                strict_uuid=strict_uuid,
                max_duration_sec=max_duration_sec,
                append_samsung_sef=append_samsung_sef,
                preserve_timestamps=True,
            )
        assert change.standalone is not None
        return binder.process_standalone(
            asset=change.standalone,
            output_path=change.dest_path,
            convert_heic_to_jpeg=(target_format == "jpeg"),
            preserve_timestamps=True,
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        future_map = {executor.submit(_worker, c): c for c in active_changes}
        for future in concurrent.futures.as_completed(future_map):
            change = future_map[future]
            res = future.result()
            results.append(res)

            with print_lock:
                completed += 1
                pct = int((completed / total_active) * 100)
                ts = time.strftime("%H:%M:%S")
                if res.success:
                    if res.item_type == "motion_photo":
                        bound_count += 1
                        kf_sec = f"{res.presentation_timestamp_us / 1_000_000:.2f}s"
                        p3 = " P3" if res.color_profile_preserved else ""
                        print(
                            f"{ts} [{completed:03d}/{total_active:03d} | {pct:3d}%] OK   | "
                            f"{change.variant_tag:<8} | {change.source_desc:<30} -> {res.output_path.name} "
                            f"({res.final_size // 1024} KB, KF:{kf_sec}{p3}, {int(res.duration_ms)}ms)"
                        )
                    else:
                        standalone_count += 1
                        print(
                            f"{ts} [{completed:03d}/{total_active:03d} | {pct:3d}%] SYNC | "
                            f"{change.variant_tag:<8} | {change.source_desc:<30} -> {res.output_path.name} "
                            f"({res.final_size // 1024} KB, {int(res.duration_ms)}ms)"
                        )
                else:
                    failed_count += 1
                    print(
                        f"{ts} [{completed:03d}/{total_active:03d} | {pct:3d}%] FAIL | "
                        f"{change.variant_tag:<8} | {change.source_desc:<30} -> ERROR: {res.error}"
                    )

    total_sec = time.perf_counter() - batch_start
    skipped_total = sum(1 for c in changes if c.action == "SKIP_EXISTS")
    print("-" * 95)
    print(
        f"[DONE] Completed in {total_sec:.2f}s | Bound Live: {bound_count} | "
        f"Standalone: {standalone_count} | Skipped: {skipped_total} | Failed: {failed_count}"
    )
    print("=" * 95)
    return results


# ─────────────────────────────────────────────
#  Typer CLI Interface
# ─────────────────────────────────────────────

app = typer.Typer(
    rich_markup_mode="rich",
    help="[bold cyan]Motion Photo Binder[/bold cyan]  —  v4.1.0\n\nGenerate unified Google & Samsung Motion Photos from Apple Live Photos.",
)


@app.command()
def main(
    source: Annotated[
        Path,
        typer.Argument(
            help="Source directory containing exported iOS media (or single still photo / motion photo)",
            exists=True,
        ),
    ],
    dest: Annotated[
        Optional[Path],
        typer.Option(
            "--dest",
            "-d",
            metavar="DIR",
            help="Destination backup directory [dim](required for directory batch; created if missing)[/dim]",
            file_okay=False,
            dir_okay=True,
        ),
    ] = None,
    format: Annotated[
        str,
        typer.Option(
            "--format",
            "-f",
            metavar="FMT",
            help="Target container format: [bold green]jpeg[/bold green] (universal) or [bold green]heic[/bold green] (preserves HDR Gain Map + mpvd box) [dim](default: jpeg)[/dim]",
        ),
    ] = "jpeg",
    include_standalone: Annotated[
        bool,
        typer.Option(
            "--include-standalone",
            help="Also copy/convert standalone non-Live photos & videos [dim](default: False / Live-Only)[/dim]",
        ),
    ] = False,
    prefer_edited: Annotated[
        bool,
        typer.Option(
            "--prefer-edited",
            help="If both IMG_1234 and IMG_E1234 exist, only bind IMG_E1234 [dim](default: False, keeps both)[/dim]",
        ),
    ] = False,
    workers: Annotated[
        int,
        typer.Option(
            "--workers",
            "-w",
            metavar="N",
            help="Number of concurrent worker threads",
        ),
    ] = min(8, os.cpu_count() or 4),
    strict_uuid: Annotated[
        bool,
        typer.Option(
            "--strict-uuid",
            help="Require both still and video to carry matching ContentIdentifier UUIDs",
        ),
    ] = False,
    max_duration: Annotated[
        float,
        typer.Option(
            "--max-duration",
            metavar="SEC",
            help="Maximum allowed companion video duration in seconds [dim](default: 10.0)[/dim]",
        ),
    ] = 10.0,
    samsung_sef: Annotated[
        bool,
        typer.Option(
            "--samsung-sef",
            help="Append legacy Samsung SEF ('SEFT') binary trailer at EOF [dim](default: False)[/dim]",
        ),
    ] = False,
    skip_existing: Annotated[
        bool,
        typer.Option(
            "--skip-existing/--no-skip-existing",
            help="Skip files that already exist in destination [dim](default: True)[/dim]",
        ),
    ] = True,
    overwrite: Annotated[
        bool,
        typer.Option(
            "--overwrite",
            help="Overwrite existing destination files",
        ),
    ] = False,
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run",
            help="Display planned changes table and exit without modifying disk",
        ),
    ] = False,
    yes: Annotated[
        bool,
        typer.Option(
            "--yes",
            "-y",
            help="Auto-confirm planned changes without waiting for [Enter]",
        ),
    ] = False,
    report: Annotated[
        Optional[Path],
        typer.Option(
            "--report",
            metavar="FILE",
            help="Path to save cryptographic SHA-256 JSON audit report",
        ),
    ] = None,
    video: Annotated[
        Optional[Path],
        typer.Option(
            "--video",
            metavar="FILE",
            help="Companion video path (when binding a single pair instead of directory)",
        ),
    ] = None,
    output: Annotated[
        Optional[Path],
        typer.Option(
            "--output",
            "-o",
            metavar="FILE",
            help="Output path (for single photo bind or --extract)",
        ),
    ] = None,
    extract: Annotated[
        bool,
        typer.Option(
            "--extract",
            help="Extract embedded MP4 companion video from the specified Motion Photo",
        ),
    ] = False,
    aae: Annotated[
        Optional[Path],
        typer.Option(
            "--aae",
            metavar="FILE",
            help="Optional path to Apple .AAE adjustment sidecar plist",
        ),
    ] = None,
) -> None:
    """
    [bold cyan]Motion Photo Binder[/bold cyan]  —  v4.1.0

    Convert Apple Live Photos (.HEIC/.JPG + .MOV) into unified Google & Samsung
    Motion Photos with Display P3 color and embedded MP4 video.
    """
    fmt_clean = format.strip().lower()
    if fmt_clean not in ("jpeg", "jpg", "heic"):
        sys.stderr.write(f"\n  {RED}✖{RST}  [ERROR] Unsupported --format '{format}'. Choose 'jpeg' or 'heic'.\n\n")
        raise typer.Exit(code=1)
    if fmt_clean == "jpg":
        fmt_clean = "jpeg"

    # ── Mode 1: Video Extraction (--extract) ──
    if extract:
        if not source.is_file():
            sys.stderr.write(f"\n  {RED}✖{RST}  [ERROR] --extract requires a Motion Photo file, not a directory: {source}\n\n")
            raise typer.Exit(code=1)

        try:
            exiftool_bin, ffmpeg_bin = verify_dependencies(require_heif=False)
        except DependencyError as dep_err:
            sys.stderr.write(f"\n  {RED}✖{RST}  [CRITICAL ERROR] {dep_err}\n\n")
            raise typer.Exit(code=2)

        target_out = output or source.with_suffix(".mp4")
        binder = MotionPhotoBinder(exiftool_path=exiftool_bin, ffmpeg_path=ffmpeg_bin, pool_size=1)
        try:
            if not binder.extract(source, target_out):
                raise typer.Exit(code=1)
        finally:
            binder.close()
        return

    # ── Mode 2: Single Live Photo Pair Bind ──
    if source.is_file():
        require_heif = (fmt_clean == "jpeg" and source.suffix.lower() == ".heic")
        try:
            exiftool_bin, ffmpeg_bin = verify_dependencies(require_heif=require_heif)
        except DependencyError as dep_err:
            sys.stderr.write(f"\n  {RED}✖{RST}  [CRITICAL ERROR] {dep_err}\n\n")
            raise typer.Exit(code=2)

        active_video = video
        if not active_video:
            for cand_ext in (".mov", ".mp4", ".MOV", ".MP4"):
                cand_path = source.with_suffix(cand_ext)
                if cand_path.exists():
                    active_video = cand_path
                    break

        if not active_video or not active_video.exists():
            sys.stderr.write(f"\n  {RED}✖{RST}  [ERROR] Companion video for {source.name} not found. Please specify with --video <path>.\n\n")
            raise typer.Exit(code=1)

        out_ext = ".jpg" if fmt_clean == "jpeg" else ".heic"
        if output:
            target_out = output
        elif dest:
            dest.mkdir(parents=True, exist_ok=True)
            target_out = dest / f"{source.stem}{out_ext}"
        else:
            target_out = source.with_name(f"{source.stem}_motion{out_ext}")

        if target_out.exists() and not overwrite:
            sys.stderr.write(f"\n  {RED}✖{RST}  [ERROR] Output file already exists: {target_out}. Use --overwrite to replace.\n\n")
            raise typer.Exit(code=1)

        pair = LivePhotoPair(image_path=source, video_path=active_video, aae_path=aae)
        change = PlannedChange(
            index=1,
            action="BIND_LIVE",
            source_desc=f"{source.name} + {active_video.name}",
            dest_path=target_out,
            variant_tag="SINGLE",
            total_src_bytes=source.stat().st_size + active_video.stat().st_size,
            pair=pair,
        )
        if not print_planned_changes_and_confirm(
            [change], source.parent, target_out.parent, ignored_standalone_count=0, auto_yes=yes, dry_run=dry_run
        ):
            raise typer.Exit(code=0)

        binder = MotionPhotoBinder(exiftool_path=exiftool_bin, ffmpeg_path=ffmpeg_bin, pool_size=1)
        try:
            res = binder.bind(
                pair=pair,
                output_path=target_out,
                strict_uuid=strict_uuid,
                max_duration_sec=max_duration,
                append_samsung_sef=samsung_sef,
            )
            if res.success:
                kf_sec = round(res.presentation_timestamp_us / 1_000_000, 2)
                sys.stderr.write(
                    f"\n  {GREEN}✔{RST}  Bound {source.name} + {active_video.name} -> {target_out.name} "
                    f"({res.final_size // 1024} KB | Codec: {res.video_codec} | Keyframe: {kf_sec}s [{res.keyframe_source}] | {int(res.duration_ms)} ms)\n\n"
                )
            else:
                sys.stderr.write(f"\n  {RED}✖{RST}  [FAILED] {res.error}\n\n")
                raise typer.Exit(code=1)
        finally:
            binder.close()
        return

    # ── Mode 3: Directory Batch Processing ──
    if not dest:
        sys.stderr.write(f"\n  {RED}✖{RST}  [ERROR] Missing required option '--dest' / '-d' for directory processing.\n")
        sys.stderr.write(f"  Example: uv run motion_binder.py \"{source}\" --dest \"D:\\Backup\"\n\n")
        raise typer.Exit(code=1)

    require_heif = (fmt_clean == "jpeg")
    try:
        exiftool_bin, ffmpeg_bin = verify_dependencies(require_heif=require_heif)
    except DependencyError as dep_err:
        sys.stderr.write(f"\n  {RED}✖{RST}  [CRITICAL ERROR] {dep_err}\n\n")
        raise typer.Exit(code=2)

    pool_size = workers if not dry_run else 1
    binder = MotionPhotoBinder(exiftool_path=exiftool_bin, ffmpeg_path=ffmpeg_bin, pool_size=pool_size)

    try:
        plan = discover_directory_inventory(source, keep_both_versions=not prefer_edited)
        if not plan.live_pairs and (not include_standalone or not plan.standalone_assets):
            sys.stderr.write(
                f"  {BLUE}ℹ{RST}  No Live Photo pairs found in {source} "
                f"({len(plan.standalone_assets)} standalone non-Live files ignored in Live-Only mode).\n"
            )
            raise typer.Exit(code=0)

        changes = build_execution_plan(
            plan=plan,
            source_dir=source,
            dest_dir=dest,
            target_format=fmt_clean,
            include_standalone=include_standalone,
            skip_existing=skip_existing,
            overwrite=overwrite,
        )

        ignored_count = 0 if include_standalone else len(plan.standalone_assets)
        confirmed = print_planned_changes_and_confirm(
            changes=changes,
            source_dir=source,
            dest_dir=dest,
            ignored_standalone_count=ignored_count,
            auto_yes=yes,
            dry_run=dry_run,
        )
        if not confirmed:
            raise typer.Exit(code=0)

        results = execute_planned_changes(
            binder=binder,
            changes=changes,
            target_format=fmt_clean,
            workers=workers,
            strict_uuid=strict_uuid,
            max_duration_sec=max_duration,
            append_samsung_sef=samsung_sef,
        )

        if report:
            report.parent.mkdir(parents=True, exist_ok=True)
            report_data = {
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "live_pairs_found": len(plan.live_pairs),
                "standalone_found": len(plan.standalone_assets),
                "processed_count": len(results),
                "success_count": sum(1 for r in results if r.success),
                "failed_count": sum(1 for r in results if not r.success),
                "results": [r.to_dict() for r in results],
            }
            report.write_text(json.dumps(report_data, indent=2), encoding="utf-8")
            sys.stderr.write(f"\n  {GREEN}✔{RST}  [REPORT] Audit report saved to: {report}\n\n")
    finally:
        binder.close()


if __name__ == "__main__":
    app()