"""
Sync Coordinator: Ties together Transport, AFC Crawler, HouseArrest Files Crawler,
Two-Tier Pairing, Motion Photo Binder, Delta Evaluation, Streaming Pipeline, and Virtual Album Routing.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from ios_syncer.config import SyncConfig, DEFAULT_CONFIG
from ios_syncer.crawler.afc_client import ReadOnlyAfcClient, RemoteMediaItem
from ios_syncer.crawler.atom_seeker import RemoteAtomSeeker
from ios_syncer.crawler.house_arrest import HouseArrestCrawler
from ios_syncer.delta.db import SyncDatabase
from ios_syncer.delta.engine import DeltaEngine, DeltaResult
from ios_syncer.livephoto.bundle import LivePhotoBundle, SingleMediaUnit, SyncUnit
from ios_syncer.livephoto.detector import LivePhotoDetector
from ios_syncer.notify.notifier import NotificationManager
from ios_syncer.organizer.router import VirtualAlbumRouter
from ios_syncer.pipeline.stream import TransferPipeline, ProgressCallback
from ios_syncer.transport.device import DeviceInfo, DeviceManager, LockState

logger = logging.getLogger("ios_syncer.engine")


@dataclass(frozen=True)
class ScanReport:
    """Pre-sync scan summary."""
    device: DeviceInfo
    total_remote_items: int
    live_photo_bundles: int
    standalone_units: int
    pending_units: int
    skipped_units: int
    pending_bytes: int
    skipped_bytes: int
    units: list[SyncUnit]
    delta: DeltaResult


@dataclass(frozen=True)
class SyncSummary:
    """Final sync outcome."""
    device: DeviceInfo
    completed_units: int
    failed_units: int
    bytes_transferred: int
    errors: list[str]


class SyncCoordinator:
    """High-level orchestrator for iOS Syncer operations."""

    def __init__(
        self,
        config: Optional[SyncConfig] = None,
        db: Optional[SyncDatabase] = None,
        device_manager: Optional[DeviceManager] = None,
    ) -> None:
        self.config = config or DEFAULT_CONFIG
        self.config.ensure_directories()
        self.db = db or SyncDatabase(self.config.catalog_db_path)
        self.device_mgr = device_manager or DeviceManager()
        self.delta_engine = DeltaEngine(self.db)
        self.router = VirtualAlbumRouter(
            destination_root=self.config.destination_dir,
            template=self.config.folder_template,
        )
        self.notifier = NotificationManager(
            ntfy_topic=self.config.ntfy_topic,
            webhook_url=self.config.webhook_url,
        )

    async def get_active_device(self, preferred_udid: Optional[str] = None) -> DeviceInfo:
        """Finds and validates an unlocked connected iOS device."""
        from ios_syncer.transport.device import TransportType

        pref_trans = None
        if self.config.transport_mode == "usb":
            pref_trans = TransportType.USB
        elif self.config.transport_mode == "wifi":
            pref_trans = TransportType.WIFI

        devices = await self.device_mgr.list_devices(preferred_transport=pref_trans)
        if not devices:
            mode_str = f" via {self.config.transport_mode.upper()}" if self.config.transport_mode != "auto" else ""
            raise ConnectionError(f"No iOS devices detected{mode_str}. Connect via cable or ensure Wi-Fi pairing.")

        target_dev = None
        if preferred_udid:
            target_dev = next((d for d in devices if d.udid == preferred_udid), None)
            if not target_dev:
                raise ValueError(f"Requested device UDID {preferred_udid} is not connected.")
        else:
            target_dev = devices[0]

        if target_dev.lock_state == LockState.PASSCODE_LOCKED:
            raise PermissionError(f"Device {target_dev.name} ({target_dev.udid}) is passcode locked. Please unlock.")
        elif target_dev.lock_state == LockState.UNPAIRED:
            raise PermissionError(f"Device {target_dev.name} ({target_dev.udid}) is not paired. Please trust this PC.")

        return target_dev

    async def scan(
        self, preferred_udid: Optional[str] = None, afc_client: Optional[ReadOnlyAfcClient] = None
    ) -> ScanReport:
        """Crawls /DCIM, runs Two-Tier Live Photo detection, and performs delta check."""
        device = await self.get_active_device(preferred_udid)
        self.db.register_device(device.udid, device.name)

        if not afc_client:
            from pymobiledevice3.services.afc import AfcService
            lockdown = await self.device_mgr.get_lockdown_client(device.udid)
            afc_service = AfcService(lockdown)
            afc_client = ReadOnlyAfcClient(afc_service)

        atom_seeker = RemoteAtomSeeker(afc_client)
        detector = LivePhotoDetector(atom_seeker=atom_seeker)

        # 1. Crawl /DCIM
        raw_items = await afc_client.crawl_dcim("/DCIM")

        # 2. Cluster Live Photos
        sync_units = await detector.detect_sync_units(
            raw_items, strict_uuid_mode=self.config.strict_uuid_mode
        )

        # 3. Delta evaluation
        delta = self.delta_engine.evaluate(device.udid, sync_units)

        lp_count = sum(1 for u in sync_units if isinstance(u, LivePhotoBundle))
        single_count = sum(1 for u in sync_units if isinstance(u, SingleMediaUnit))

        return ScanReport(
            device=device,
            total_remote_items=len(raw_items),
            live_photo_bundles=lp_count,
            standalone_units=single_count,
            pending_units=len(delta.pending_units),
            skipped_units=delta.skipped_units_count,
            pending_bytes=delta.pending_bytes,
            skipped_bytes=delta.skipped_bytes,
            units=sync_units,
            delta=delta,
        )

    async def sync(
        self,
        preferred_udid: Optional[str] = None,
        afc_client: Optional[ReadOnlyAfcClient] = None,
        on_progress: Optional[ProgressCallback] = None,
        on_unit_start: Optional[Callable[[SyncUnit, int, int], None]] = None,
        limit: Optional[int] = None,
    ) -> SyncSummary:
        """Executes full synchronization for all pending units."""
        scan_report = await self.scan(preferred_udid, afc_client=afc_client)
        device = scan_report.device
        pending_units = scan_report.delta.pending_units
        if limit and limit > 0:
            pending_units = pending_units[:limit]
        total_pending = len(pending_units)

        # Pre-flight Disk Space Safety Check
        import shutil
        total_required_bytes = sum(u.total_size_bytes for u in pending_units)
        free_bytes = shutil.disk_usage(self.config.destination_dir).free
        safety_margin_bytes = int(total_required_bytes * 1.05)
        if free_bytes < safety_margin_bytes:
            req_mb = round(total_required_bytes / (1024 * 1024), 2)
            avail_mb = round(free_bytes / (1024 * 1024), 2)
            raise IOError(
                f"Insufficient disk space on {self.config.destination_dir}: "
                f"requires {req_mb} MB (+5% safety buffer), but only {avail_mb} MB is available."
            )

        lockdown_for_indicator = None
        if not afc_client:
            from pymobiledevice3.services.afc import AfcService
            lockdown = await self.device_mgr.get_lockdown_client(device.udid)
            lockdown_for_indicator = lockdown
            afc_service = AfcService(lockdown)
            afc_client = ReadOnlyAfcClient(afc_service)

        if lockdown_for_indicator:
            await self.notifier.trigger_ios_sync_indicator_start(lockdown_for_indicator)
        self.notifier.notify_windows(
            "iOS Syncer", f"Starting sync for {device.name} ({total_pending} items pending)..."
        )

        pipeline = TransferPipeline(
            afc_client=afc_client,
            db=self.db,
            chunk_size=self.config.chunk_size_bytes,
        )

        completed_count = 0
        failed_count = 0
        total_bytes = 0
        errors: list[str] = []

        for idx, unit in enumerate(pending_units, start=1):
            if on_unit_start:
                on_unit_start(unit, idx, total_pending)

            if isinstance(unit, SingleMediaUnit):
                target_path = self.router.resolve_single_path(unit.item)
                result = await pipeline.transfer_item(
                    device_udid=device.udid,
                    item=unit.item,
                    target_path=target_path,
                    on_progress=on_progress,
                )
                if result.success:
                    completed_count += 1
                    total_bytes += result.bytes_transferred
                else:
                    failed_count += 1
                    if result.error:
                        errors.append(f"{unit.item.filename}: {result.error}")

            elif isinstance(unit, LivePhotoBundle):
                target_img, target_vid = self.router.resolve_bundle_paths(unit)
                result = await pipeline.transfer_live_photo_bundle(
                    device_udid=device.udid,
                    bundle=unit,
                    target_image_path=target_img,
                    target_video_path=target_vid,
                    on_progress=on_progress,
                )
                if result.success:
                    # If motion photo mode is active, bind into a single file
                    if self.config.motion_photo_mode:
                        try:
                            from ios_syncer.livephoto.binder import MotionPhotoBinder
                            MotionPhotoBinder.bind_to_motion_photo(
                                image_path=target_img,
                                video_path=target_vid,
                                output_path=target_img,
                            )
                            # Remove standalone video after binding
                            target_vid.unlink(missing_ok=True)
                            logger.info("Bound Live Photo %s into single Android Motion Photo file.", unit.stem)
                        except Exception as bind_exc:
                            logger.warning("Failed Motion Photo binding for %s: %s", unit.stem, bind_exc)

                    completed_count += 1
                    total_bytes += result.bytes_transferred
                else:
                    failed_count += 1
                    if result.error:
                        errors.append(f"{unit.stem}: {result.error}")

        if lockdown_for_indicator:
            await self.notifier.trigger_ios_sync_indicator_finish(lockdown_for_indicator)

        summary_msg = f"Synced {completed_count} units ({round(total_bytes / (1024 * 1024), 2)} MB) to PC."
        self.notifier.notify_windows("iOS Syncer Complete", summary_msg)
        self.notifier.notify_iphone("iOS Syncer Complete", summary_msg)

        return SyncSummary(
            device=device,
            completed_units=completed_count,
            failed_units=failed_count,
            bytes_transferred=total_bytes,
            errors=errors,
        )

    async def list_files_app(
        self,
        preferred_udid: Optional[str] = None,
        app_filter: Optional[str] = None,
    ) -> tuple[DeviceInfo, list[tuple[str, str, list[RemoteMediaItem]]]]:
        """
        Discovers file-sharing applications and lists their document contents.
        Returns (device, list_of_(bundle_id, display_name, items)).
        """
        device = await self.get_active_device(preferred_udid)
        lockdown = await self.device_mgr.get_lockdown_client(device.udid)
        crawler = HouseArrestCrawler(lockdown)

        all_apps = await crawler.discover_apps()
        results: list[tuple[str, str, list[RemoteMediaItem]]] = []

        for bundle_id, display_name in all_apps:
            if app_filter:
                filter_lower = app_filter.lower()
                if filter_lower not in bundle_id.lower() and filter_lower not in display_name.lower():
                    continue

            items = await crawler.crawl_app_documents(bundle_id, display_name)
            if items or app_filter:
                results.append((bundle_id, display_name, items))

        return device, results

    async def sync_files_app(
        self,
        preferred_udid: Optional[str] = None,
        app_filter: Optional[str] = None,
        dest_dir: Optional[Path] = None,
        on_progress: Optional[ProgressCallback] = None,
        on_file_start: Optional[Callable[[str, int, int], None]] = None,
        limit: Optional[int] = None,
    ) -> SyncSummary:
        """
        Synchronizes documents from the Apple Files app (On My iPhone app containers) to Windows.
        """
        from pymobiledevice3.services.house_arrest import HouseArrestService

        device = await self.get_active_device(preferred_udid)
        self.db.register_device(device.udid, device.name)
        lockdown = await self.device_mgr.get_lockdown_client(device.udid)
        crawler = HouseArrestCrawler(lockdown)

        target_base = dest_dir or (self.config.destination_dir / "Files")

        all_apps = await crawler.discover_apps()
        apps_to_sync: list[tuple[str, str]] = []
        for b_id, name in all_apps:
            if app_filter:
                fl = app_filter.lower()
                if fl not in b_id.lower() and fl not in name.lower():
                    continue
            apps_to_sync.append((b_id, name))

        completed = 0
        failed = 0
        total_bytes = 0
        errors: list[str] = []

        # Collect items across matched apps
        app_item_map: list[tuple[str, str, list[RemoteMediaItem]]] = []
        total_files = 0
        for b_id, name in apps_to_sync:
            items = await crawler.crawl_app_documents(b_id, name)
            if items:
                app_item_map.append((b_id, name, items))
                total_files += len(items)

        # Pre-flight Disk Space Safety Check
        import shutil
        total_req_bytes = sum(i.size_bytes for _, _, items in app_item_map for i in items)
        free_b = shutil.disk_usage(target_base).free
        if free_b < int(total_req_bytes * 1.05):
            req_mb = round(total_req_bytes / (1024 * 1024), 2)
            avail_mb = round(free_b / (1024 * 1024), 2)
            raise IOError(
                f"Insufficient disk space on {target_base}: "
                f"requires {req_mb} MB (+5% buffer), but only {avail_mb} MB is available."
            )

        current_file_idx = 0
        for b_id, name, items in app_item_map:
            try:
                async with await HouseArrestService.create(lockdown, b_id, documents_only=True) as ha:
                    afc_client = ReadOnlyAfcClient(ha)
                    pipeline = TransferPipeline(
                        afc_client=afc_client,
                        db=self.db,
                        chunk_size=self.config.chunk_size_bytes,
                    )

                    for item in items:
                        if limit and completed >= limit:
                            break

                        current_file_idx += 1
                        if on_file_start:
                            on_file_start(f"[{name}] {item.filename}", current_file_idx, total_files)

                        # Unique remote path including bundle_id
                        scoped_remote_path = f"{b_id}:{item.remote_path}"
                        if self.db.is_file_synced(device.udid, scoped_remote_path, item.size_bytes):
                            continue

                        # Resolve relative path inside Documents
                        rel_path = item.remote_path.replace("/Documents", "").lstrip("/")
                        target_file_path = target_base / name / Path(rel_path)

                        # Create synthetic item with scoped path for database recording
                        scoped_item = RemoteMediaItem(
                            remote_path=scoped_remote_path,
                            folder=item.folder,
                            filename=item.filename,
                            stem=item.stem,
                            extension=item.extension,
                            size_bytes=item.size_bytes,
                            mtime=item.mtime,
                        )

                        # Transfer directly reading item.remote_path from app AFC
                        from ios_syncer.pipeline.writer import AtomicFileWriter
                        writer = AtomicFileWriter(target_file_path)
                        writer.open()

                        try:
                            total_read = 0
                            async for chunk in afc_client.stream_chunks(item.remote_path, chunk_size=pipeline.chunk_size):
                                writer.write(chunk)
                                total_read += len(chunk)
                                if on_progress:
                                    on_progress(total_read, item.size_bytes, item.filename)

                            md5_h = writer.commit(expected_size=item.size_bytes, mtime=item.mtime)
                            self.db.record_file_sync(
                                device_udid=device.udid,
                                remote_path=scoped_remote_path,
                                filename=item.filename,
                                stem=item.stem,
                                extension=item.extension,
                                file_size_bytes=item.size_bytes,
                                remote_mtime=item.mtime,
                                local_rel_path=str(target_file_path),
                                md5_hash=md5_h,
                                sync_status="completed",
                            )
                            completed += 1
                            total_bytes += total_read
                        except Exception as exc:
                            writer.rollback()
                            failed += 1
                            errors.append(f"{name}/{item.filename}: {exc}")
                            logger.error("Failed transfer of %s/%s: %s", name, item.filename, exc)

            except Exception as app_exc:
                logger.warning("Failed mounting container for %s (%s): %s", name, b_id, app_exc)
                errors.append(f"App {name}: {app_exc}")

        summary_msg = f"Synced {completed} Files documents ({round(total_bytes / (1024 * 1024), 2)} MB) to PC."
        self.notifier.notify_windows("iOS Files Synced", summary_msg)

        return SyncSummary(
            device=device,
            completed_units=completed,
            failed_units=failed,
            bytes_transferred=total_bytes,
            errors=errors,
        )
