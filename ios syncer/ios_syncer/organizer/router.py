"""
Virtual Album Router: Organizes files into chronological directories (/YYYY/MM/)
and handles name collisions non-destructively.
"""

from __future__ import annotations

import datetime
import logging
from pathlib import Path
from typing import Optional

from .metadata import MetadataResolver
from ios_syncer.crawler.afc_client import RemoteMediaItem
from ios_syncer.livephoto.bundle import LivePhotoBundle

logger = logging.getLogger("ios_syncer.organizer.router")


class VirtualAlbumRouter:
    """Routes media items to /YYYY/MM/ directories with synchronized pair naming."""

    def __init__(self, destination_root: str | Path, template: str = "{YYYY}/{MM}") -> None:
        self.destination_root = Path(destination_root)
        self.template = template

    def get_destination_folder(self, dt: datetime.datetime) -> Path:
        """Evaluates folder template against capture date."""
        rel_dir = self.template.format(
            YYYY=f"{dt.year:04d}",
            MM=f"{dt.month:02d}",
            DD=f"{dt.day:02d}",
        )
        return self.destination_root / rel_dir

    def resolve_single_path(
        self, item: RemoteMediaItem, staged_file: Optional[Path] = None
    ) -> Path:
        """
        Determines the target path for a standalone file.
        Resolves collisions by appending an incrementing suffix (_1, _2).
        """
        if staged_file and staged_file.exists():
            dt = MetadataResolver.extract_capture_date(staged_file, fallback_timestamp=item.mtime)
        else:
            # Fallback to remote mtime if file is not yet staged
            dt = datetime.datetime.fromtimestamp(item.mtime, tz=datetime.timezone.utc)

        dest_folder = self.get_destination_folder(dt)
        dest_folder.mkdir(parents=True, exist_ok=True)

        target = dest_folder / item.filename
        if not target.exists():
            return target

        # Collision avoidance: append index suffix
        stem = Path(item.filename).stem
        ext = Path(item.filename).suffix
        counter = 1
        while True:
            candidate = dest_folder / f"{stem}_{counter}{ext}"
            if not candidate.exists():
                logger.info("Resolved collision: %s -> %s", item.filename, candidate.name)
                return candidate
            counter += 1

    def resolve_bundle_paths(
        self, bundle: LivePhotoBundle, staged_img: Optional[Path] = None
    ) -> tuple[Path, Path]:
        """
        Determines target paths for a Live Photo bundle.
        Guarantees that both image and video share the exact same directory and base stem.
        """
        if staged_img and staged_img.exists():
            dt = MetadataResolver.extract_capture_date(staged_img, fallback_timestamp=bundle.image.mtime)
        else:
            dt = datetime.datetime.fromtimestamp(bundle.image.mtime, tz=datetime.timezone.utc)

        dest_folder = self.get_destination_folder(dt)
        dest_folder.mkdir(parents=True, exist_ok=True)

        img_ext = bundle.image.extension
        vid_ext = bundle.video.extension
        base_stem = bundle.image.stem

        target_img = dest_folder / f"{base_stem}{img_ext}"
        target_vid = dest_folder / f"{base_stem}{vid_ext}"

        # If neither exists, clean assignment
        if not target_img.exists() and not target_vid.exists():
            return target_img, target_vid

        # Collision avoidance: increment both together to keep pair synchronized
        counter = 1
        while True:
            cand_stem = f"{base_stem}_{counter}"
            cand_img = dest_folder / f"{cand_stem}{img_ext}"
            cand_vid = dest_folder / f"{cand_stem}{vid_ext}"
            if not cand_img.exists() and not cand_vid.exists():
                logger.info(
                    "Resolved bundle collision: %s -> %s & %s",
                    base_stem,
                    cand_img.name,
                    cand_vid.name,
                )
                return cand_img, cand_vid
            counter += 1
