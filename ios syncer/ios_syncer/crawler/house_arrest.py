"""
HouseArrest Crawler for Apple Files App.
Provides access to sandboxed documents under 'On My iPhone' using Apple's HouseArrest protocol.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import PurePosixPath
from typing import Optional, TYPE_CHECKING

from .afc_client import ReadOnlyAfcClient, RemoteMediaItem

if TYPE_CHECKING:
    from pymobiledevice3.lockdown import LockdownClient

logger = logging.getLogger("ios_syncer.crawler.house_arrest")

# Ignored extensions and file patterns (internal app caches, database journals)
IGNORED_PATTERNS = {
    ".trash",
    ".appice",
    ".ds_store",
    "thumbs.db",
}
IGNORED_EXTENSIONS = {
    ".sqlite-shm",
    ".sqlite-wal",
}


class HouseArrestCrawler:
    """Crawls documents within file-sharing apps shown in the Apple Files app."""

    def __init__(self, lockdown: LockdownClient) -> None:
        self._lockdown = lockdown

    async def discover_apps(self) -> list[tuple[str, str]]:
        """
        Dynamically queries the device via InstallationProxy to discover all apps
        with file sharing enabled (UIFileSharingEnabled or LSSupportsOpeningDocumentsInPlace).
        """
        from pymobiledevice3.services.installation_proxy import InstallationProxyService

        try:
            inst = InstallationProxyService(self._lockdown)
            apps = await inst.get_apps(application_type="User")
        except Exception as exc:
            logger.warning("Failed to query InstallationProxy: %s", exc)
            return []

        sharing_apps: list[tuple[str, str]] = []
        for bundle_id, info in apps.items():
            sharing = info.get("UIFileSharingEnabled", False)
            docs_in_place = info.get("LSSupportsOpeningDocumentsInPlace", False)
            if sharing or docs_in_place:
                name = (
                    info.get("CFBundleDisplayName")
                    or info.get("CFBundleName")
                    or bundle_id
                )
                sharing_apps.append((bundle_id, str(name)))

        logger.info("Discovered %d file-sharing apps on device", len(sharing_apps))
        return sharing_apps

    async def crawl_app_documents(
        self,
        bundle_id: str,
        app_display_name: str,
        include_internal_dbs: bool = False,
    ) -> list[RemoteMediaItem]:
        """
        Mounts an application's Documents container via HouseArrest (VendDocuments)
        and recursively enumerates all user files.
        """
        from pymobiledevice3.services.house_arrest import HouseArrestService

        items: list[RemoteMediaItem] = []
        try:
            async with await HouseArrestService.create(
                self._lockdown, bundle_id, documents_only=True
            ) as ha:
                client = ReadOnlyAfcClient(ha)

                # Recursive traversal rooted at /Documents
                folders_to_visit = ["/Documents"]
                visited = set()

                while folders_to_visit:
                    curr = folders_to_visit.pop()
                    if curr in visited:
                        continue
                    visited.add(curr)

                    try:
                        entries = await client.listdir(curr)
                    except Exception as err:
                        logger.debug("Cannot list %s: %s", curr, err)
                        continue

                    for entry in entries:
                        if entry in {".", ".."} or entry.startswith("."):
                            continue

                        # Check ignored patterns
                        entry_lower = entry.lower()
                        if any(pat in entry_lower for pat in IGNORED_PATTERNS):
                            continue

                        full_path = f"{curr}/{entry}".replace("//", "/")
                        try:
                            st = await client.stat(full_path)
                        except Exception:
                            continue

                        if not st:
                            continue

                        if st.get("st_ifmt") == "S_IFDIR":
                            folders_to_visit.append(full_path)
                        else:
                            ext = PurePosixPath(entry).suffix.lower()
                            if not include_internal_dbs and ext in IGNORED_EXTENSIONS:
                                continue

                            st_size = int(st.get("st_size", 0))
                            mtime_raw = st.get("st_mtime")
                            if hasattr(mtime_raw, "timestamp"):
                                mtime_sec = int(mtime_raw.timestamp())
                            elif isinstance(mtime_raw, (int, float)):
                                mtime_sec = int(
                                    mtime_raw // 1_000_000_000
                                    if mtime_raw > 10_000_000_000
                                    else mtime_raw
                                )
                            else:
                                mtime_sec = 0

                            stem = PurePosixPath(entry).stem

                            # Calculate subfolder relative to /Documents
                            rel_folder = curr.replace("/Documents", "").strip("/")
                            folder_label = (
                                f"Files/{app_display_name}/{rel_folder}".rstrip("/")
                                if rel_folder
                                else f"Files/{app_display_name}"
                            )

                            items.append(
                                RemoteMediaItem(
                                    remote_path=full_path,
                                    folder=folder_label,
                                    filename=entry,
                                    stem=stem,
                                    extension=ext,
                                    size_bytes=st_size,
                                    mtime=mtime_sec,
                                )
                            )

            logger.info("Found %d documents in %s (%s)", len(items), app_display_name, bundle_id)
        except Exception as exc:
            logger.debug("Could not mount %s (%s): %s", app_display_name, bundle_id, exc)

        return items

    async def crawl_all_apps(
        self, include_internal_dbs: bool = False
    ) -> list[tuple[str, str, list[RemoteMediaItem]]]:
        """
        Discovers all file-sharing applications on the device and crawls documents in each.
        Returns a list of (bundle_id, display_name, items).
        """
        apps = await self.discover_apps()
        results: list[tuple[str, str, list[RemoteMediaItem]]] = []

        for bundle_id, display_name in apps:
            items = await self.crawl_app_documents(
                bundle_id, display_name, include_internal_dbs=include_internal_dbs
            )
            if items:
                results.append((bundle_id, display_name, items))

        return results
