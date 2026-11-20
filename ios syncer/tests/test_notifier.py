"""
Unit tests for NotificationManager.
"""

import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from ios_syncer.notify.notifier import (
    NotificationManager,
    DARWIN_SYNC_WILL_START,
    DARWIN_SYNC_DID_FINISH,
)


def test_windows_notification():
    notifier = NotificationManager(enable_windows_toasts=True)
    with patch("subprocess.run") as mock_run:
        notifier.notify_windows("Test Title", "Test Message")
        assert mock_run.called


def test_iphone_ntfy_push():
    notifier = NotificationManager(ntfy_topic="test-topic-123")
    with patch("urllib.request.urlopen") as mock_urlopen:
        mock_resp = MagicMock()
        mock_resp.status = 200
        mock_resp.__enter__.return_value = mock_resp
        mock_urlopen.return_value = mock_resp

        success = notifier.notify_iphone("Sync Complete", "42 photos synced successfully.")
        assert success is True
        assert mock_urlopen.called


@pytest.mark.asyncio
async def test_darwin_sync_status_indicators():
    mock_lockdown = MagicMock()
    mock_proxy = MagicMock()
    mock_proxy.notify_post = AsyncMock()

    class MockContextManager:
        async def __aenter__(self):
            return mock_proxy

        async def __aexit__(self, exc_type, exc_val, exc_tb):
            pass

    with patch(
        "pymobiledevice3.services.notification_proxy.NotificationProxyService",
        return_value=MockContextManager(),
    ):
        notifier = NotificationManager()
        await notifier.trigger_ios_sync_indicator_start(mock_lockdown)
        mock_proxy.notify_post.assert_called_with(DARWIN_SYNC_WILL_START)

        await notifier.trigger_ios_sync_indicator_finish(mock_lockdown)
        mock_proxy.notify_post.assert_called_with(DARWIN_SYNC_DID_FINISH)
