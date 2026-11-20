"""
Background sync daemon: Periodically monitors for connected iOS devices and runs delta syncs.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Optional

from ios_syncer.engine import SyncCoordinator
from ios_syncer.transport.device import LockState

logger = logging.getLogger("ios_syncer.daemon")


class SyncDaemon:
    """Monitors device connections and automatically synchronizes on a periodic schedule."""

    def __init__(
        self,
        coordinator: SyncCoordinator,
        interval_seconds: Optional[int] = None,
    ) -> None:
        self.coordinator = coordinator
        self.interval = interval_seconds or coordinator.config.daemon_interval_seconds
        self._running = False

    async def run(self) -> None:
        """Main daemon loop."""
        self._running = True
        logger.info("iOS Syncer daemon started. Monitoring every %d seconds...", self.interval)

        try:
            while self._running:
                try:
                    devices = await self.coordinator.device_mgr.list_devices()
                    for dev in devices:
                        if dev.lock_state == LockState.UNLOCKED:
                            logger.info("Detected accessible device: %s (%s). Starting sync...", dev.name, dev.udid)
                            summary = await self.coordinator.sync(preferred_udid=dev.udid)
                            logger.info(
                                "Sync completed for %s: %d units transferred (%s MB), %d failed.",
                                dev.name,
                                summary.completed_units,
                                round(summary.bytes_transferred / (1024 * 1024), 2),
                                summary.failed_units,
                            )
                        elif dev.lock_state == LockState.PASSCODE_LOCKED:
                            logger.info("Device %s is connected but locked. Waiting for user unlock...", dev.name)
                        elif dev.lock_state == LockState.UNPAIRED:
                            logger.warning("Device %s is untrusted. Please accept trust prompt.", dev.name)
                except Exception as exc:
                    logger.error("Daemon cycle error: %s", exc)

                await asyncio.sleep(self.interval)
        except asyncio.CancelledError:
            logger.info("iOS Syncer daemon stopped gracefully.")
        finally:
            self._running = False

    def stop(self) -> None:
        """Flags daemon to stop."""
        self._running = False
