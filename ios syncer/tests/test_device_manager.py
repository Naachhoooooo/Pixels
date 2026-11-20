"""
Unit test verifying DeviceManager instantiation and usbmux probing.
"""

import pytest
import asyncio
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from ios_syncer.transport.device import DeviceManager, LockState


@pytest.mark.asyncio
async def test_device_manager_scan():
    manager = DeviceManager()
    devices = await manager.list_devices()
    assert isinstance(devices, list)
    # Even if no devices are physically plugged in, it must return an empty list without crashing
    for dev in devices:
        assert isinstance(dev.udid, str)
        assert isinstance(dev.lock_state, LockState)
