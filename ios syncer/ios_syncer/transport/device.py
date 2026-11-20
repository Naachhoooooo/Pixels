"""
Device discovery and lockdown session management.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from enum import Enum
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from pymobiledevice3.lockdown import LockdownClient

logger = logging.getLogger("ios_syncer.transport.device")


class LockState(Enum):
    UNLOCKED = "unlocked"
    PASSCODE_LOCKED = "passcode_locked"
    UNPAIRED = "unpaired"
    UNKNOWN = "unknown"


class TransportType(Enum):
    USB = "usb"
    WIFI = "wifi"


@dataclass(frozen=True)
class DeviceInfo:
    udid: str
    name: str
    product_type: str
    product_version: str
    transport: TransportType
    lock_state: LockState

    def is_accessible(self) -> bool:
        """Returns True if the device is paired and unlocked for media access."""
        return self.lock_state == LockState.UNLOCKED


class DeviceManager:
    """Discovers iOS devices via usbmuxd (USB) or Wi-Fi tunnels and manages Lockdown sessions."""

    def __init__(self) -> None:
        pass

    async def list_devices(
        self, preferred_transport: Optional[TransportType] = None
    ) -> list[DeviceInfo]:
        """
        Scans usbmuxd for attached iOS devices, optionally filtering by USB or Wi-Fi.
        Sorts USB devices first when in auto mode for maximum transfer throughput.
        """
        from pymobiledevice3.exceptions import (
            PasswordRequiredError,
            NotPairedError,
        )
        from pymobiledevice3.usbmux import list_devices as usbmux_list_devices
        from pymobiledevice3.lockdown import create_using_usbmux

        discovered: list[DeviceInfo] = []

        try:
            connected_mux_devices = await usbmux_list_devices()
        except Exception as exc:
            logger.error("Failed to query usbmuxd: %s", exc)
            return []

        for mux_dev in connected_mux_devices:
            udid = mux_dev.serial
            conn_type_raw = getattr(mux_dev, "connection_type", "").upper()
            transport = (
                TransportType.USB
                if conn_type_raw == "USB"
                else TransportType.WIFI
            )

            # Apply transport mode filter if requested
            if preferred_transport and transport != preferred_transport:
                logger.debug("Skipping device %s: transport %s does not match %s", udid, transport, preferred_transport)
                continue

            # Probe lockdown state
            name = "iOS Device"
            prod_type = "Unknown"
            prod_ver = "Unknown"
            lock_state = LockState.UNKNOWN

            try:
                client = await create_using_usbmux(serial=udid, autopair=True)
                name = getattr(client, "display_name", None) or getattr(client, "device_name", None) or name
                prod_type = getattr(client, "product_type", None) or prod_type
                prod_ver = getattr(client, "product_version", None) or prod_ver
                lock_state = LockState.UNLOCKED

            except PasswordRequiredError:
                lock_state = LockState.PASSCODE_LOCKED
                logger.warning("Device %s is locked with passcode. Please unlock your phone.", udid)
            except NotPairedError:
                lock_state = LockState.UNPAIRED
                logger.warning("Device %s is not paired. Please trust this computer on your device.", udid)
            except Exception as exc:
                logger.warning("Could not establish full lockdown on %s: %s", udid, exc)

            discovered.append(
                DeviceInfo(
                    udid=udid,
                    name=name,
                    product_type=prod_type,
                    product_version=prod_ver,
                    transport=transport,
                    lock_state=lock_state,
                )
            )

        # Prioritize USB connections over Wi-Fi for higher bandwidth
        discovered.sort(key=lambda d: 0 if d.transport == TransportType.USB else 1)
        return discovered

    async def get_lockdown_client(self, udid: Optional[str] = None):
        """Returns an authenticated LockdownClient for the given or default device."""
        from pymobiledevice3.lockdown import create_using_usbmux

        return await create_using_usbmux(serial=udid, autopair=True)
