"""
Two-Tier Live Photo Detection Engine.
Combines high-speed in-memory stem pairing (Tier 1) with remote byte-seeking UUID resolution (Tier 2).
"""

from __future__ import annotations

import collections
import logging
import re
from typing import Optional, TYPE_CHECKING

from ios_syncer.crawler.afc_client import RemoteMediaItem
from .bundle import LivePhotoBundle, SingleMediaUnit, SyncUnit

if TYPE_CHECKING:
    from ios_syncer.crawler.atom_seeker import RemoteAtomSeeker

logger = logging.getLogger("ios_syncer.livephoto.detector")

IMAGE_EXTENSIONS = {".heic", ".jpg", ".jpeg"}
VIDEO_EXTENSIONS = {".mov"}

# Apple edit prefix pattern: IMG_E1234 -> base stem IMG_1234
EDIT_STEM_PATTERN = re.compile(r"^(IMG_)E(\d+)$", re.IGNORECASE)


class LivePhotoDetector:
    """Detects and clusters Live Photo pairs from discovered media files."""

    def __init__(self, atom_seeker: Optional[RemoteAtomSeeker] = None) -> None:
        self._seeker = atom_seeker

    async def detect_sync_units(
        self, media_items: list[RemoteMediaItem], strict_uuid_mode: bool = False
    ) -> list[SyncUnit]:
        """
        Processes discovered media items into unified LivePhotoBundle and SingleMediaUnit objects.
        
        Args:
            media_items: List of all files discovered by the AFC crawler.
            strict_uuid_mode: If True, forces UUID extraction across all candidates.
        """
        sync_units: list[SyncUnit] = []
        assigned_paths: set[str] = set()

        # Group items by folder first (DCIM/100APPLE, etc.)
        by_folder: dict[str, list[RemoteMediaItem]] = collections.defaultdict(list)
        for item in media_items:
            by_folder[item.folder].append(item)

        for folder, items in by_folder.items():
            folder_images: dict[str, RemoteMediaItem] = {}
            folder_videos: dict[str, RemoteMediaItem] = {}
            other_items: list[RemoteMediaItem] = []

            for item in items:
                ext = item.extension.lower()
                if ext in IMAGE_EXTENSIONS:
                    folder_images[item.filename] = item
                elif ext in VIDEO_EXTENSIONS:
                    folder_videos[item.filename] = item
                else:
                    other_items.append(item)

            # --- Tier 1: Fast-Path Symmetrical Stem Matching ---
            # Group by stem within this folder
            stems_to_images: dict[str, list[RemoteMediaItem]] = collections.defaultdict(list)
            stems_to_videos: dict[str, list[RemoteMediaItem]] = collections.defaultdict(list)

            for img in folder_images.values():
                stems_to_images[img.stem.upper()].append(img)
            for vid in folder_videos.values():
                stems_to_videos[vid.stem.upper()].append(vid)

            # Check for direct 1:1 symmetrical matches
            all_stems = set(stems_to_images.keys()) | set(stems_to_videos.keys())
            unresolved_images: list[RemoteMediaItem] = []
            unresolved_videos: list[RemoteMediaItem] = []

            for stem in all_stems:
                imgs = stems_to_images.get(stem, [])
                vids = stems_to_videos.get(stem, [])

                # Clean symmetrical pair
                if len(imgs) == 1 and len(vids) == 1 and not strict_uuid_mode:
                    img_item = imgs[0]
                    vid_item = vids[0]
                    bundle = LivePhotoBundle(image=img_item, video=vid_item)
                    sync_units.append(bundle)
                    assigned_paths.add(img_item.remote_path)
                    assigned_paths.add(vid_item.remote_path)
                else:
                    unresolved_images.extend(imgs)
                    unresolved_videos.extend(vids)

            # --- Tier 2: Forensic UUID Resolution (Edited IMG_E*, Asymmetric Pairs) ---
            if unresolved_images and unresolved_videos and self._seeker:
                logger.info(
                    "Resolving %d candidate images and %d candidate videos via Tier 2 UUID seeker in %s",
                    len(unresolved_images),
                    len(unresolved_videos),
                    folder,
                )

                # Extract UUIDs for candidate videos
                video_uuid_map: dict[str, RemoteMediaItem] = {}
                for vid in unresolved_videos:
                    if vid.remote_path in assigned_paths:
                        continue
                    uuid = await self._seeker.extract_uuid(vid.remote_path, vid.extension)
                    if uuid:
                        video_uuid_map[uuid] = vid

                # Match candidate images against discovered video UUIDs
                for img in unresolved_images:
                    if img.remote_path in assigned_paths:
                        continue
                    img_uuid = await self._seeker.extract_uuid(img.remote_path, img.extension)
                    if img_uuid and img_uuid in video_uuid_map:
                        matching_vid = video_uuid_map[img_uuid]
                        bundle = LivePhotoBundle(
                            image=img, video=matching_vid, uuid=img_uuid
                        )
                        sync_units.append(bundle)
                        assigned_paths.add(img.remote_path)
                        assigned_paths.add(matching_vid.remote_path)
                        del video_uuid_map[img_uuid]

            # Fallback for edited stems when no seeker is present (heuristic matching)
            elif unresolved_images and unresolved_videos and not self._seeker:
                for img in list(unresolved_images):
                    if img.remote_path in assigned_paths:
                        continue
                    m = EDIT_STEM_PATTERN.match(img.stem)
                    if m:
                        base_prefix, num = m.groups()
                        expected_vid_stem = f"{base_prefix}{num}".upper()
                        # Look for matching video
                        for vid in unresolved_videos:
                            if (
                                vid.remote_path not in assigned_paths
                                and vid.stem.upper() == expected_vid_stem
                            ):
                                bundle = LivePhotoBundle(image=img, video=vid)
                                sync_units.append(bundle)
                                assigned_paths.add(img.remote_path)
                                assigned_paths.add(vid.remote_path)
                                break

            # All remaining unassigned items become SingleMediaUnits
            for img in unresolved_images:
                if img.remote_path not in assigned_paths:
                    sync_units.append(SingleMediaUnit(item=img))
                    assigned_paths.add(img.remote_path)

            for vid in unresolved_videos:
                if vid.remote_path not in assigned_paths:
                    sync_units.append(SingleMediaUnit(item=vid))
                    assigned_paths.add(vid.remote_path)

            for item in other_items:
                if item.remote_path not in assigned_paths:
                    sync_units.append(SingleMediaUnit(item=item))
                    assigned_paths.add(item.remote_path)

        logger.info(
            "Detection complete: %d Live Photo bundles, %d standalone media units.",
            sum(1 for u in sync_units if isinstance(u, LivePhotoBundle)),
            sum(1 for u in sync_units if isinstance(u, SingleMediaUnit)),
        )
        return sync_units
