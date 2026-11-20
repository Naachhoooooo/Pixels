"""
Transport layer for iOS Syncer.
Handles device discovery over USB (usbmuxd) and Wi-Fi, pairing records, and lock-state interrogation.
"""

from .device import DeviceInfo, DeviceManager, LockState

__all__ = ["DeviceInfo", "DeviceManager", "LockState"]
