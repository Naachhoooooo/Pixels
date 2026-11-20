"""
Live Photo bundle and sync unit representations.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Union

from ios_syncer.crawler.afc_client import RemoteMediaItem


@dataclass(frozen=True)
class LivePhotoBundle:
    """Represents a unified Apple Live Photo consisting of an image and a motion video."""
    image: RemoteMediaItem
    video: RemoteMediaItem
    uuid: Optional[str] = None
    still_image_time: Optional[str] = None

    @property
    def stem(self) -> str:
        """Returns the primary stem name for this Live Photo."""
        return self.image.stem

    @property
    def folder(self) -> str:
        """Returns the parent folder."""
        return self.image.folder

    @property
    def total_size_bytes(self) -> int:
        """Total size of both image and motion video."""
        return self.image.size_bytes + self.video.size_bytes

    def __repr__(self) -> str:
        uuid_str = f" [UUID: {self.uuid}]" if self.uuid else ""
        return f"<LivePhotoBundle: {self.image.filename} + {self.video.filename}{uuid_str}>"


@dataclass(frozen=True)
class SingleMediaUnit:
    """Represents a standalone media item (static photo, standalone video, etc.)."""
    item: RemoteMediaItem

    @property
    def stem(self) -> str:
        return self.item.stem

    @property
    def folder(self) -> str:
        return self.item.folder

    @property
    def size_bytes(self) -> int:
        return self.item.size_bytes

    @property
    def total_size_bytes(self) -> int:
        return self.item.size_bytes

    def __repr__(self) -> str:
        return f"<SingleMediaUnit: {self.item.filename}>"


SyncUnit = Union[LivePhotoBundle, SingleMediaUnit]
