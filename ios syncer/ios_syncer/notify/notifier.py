"""
Notification and trigger manager for iOS Syncer.
Dispatches native Windows Toast notifications, iOS Darwin status-bar sync animations,
and remote iPhone lockscreen push notifications (via ntfy.sh / Bark webhooks).
"""

from __future__ import annotations

import json
import logging
import subprocess
import urllib.request
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from pymobiledevice3.lockdown import LockdownClient

logger = logging.getLogger("ios_syncer.notify")

# Darwin notifications for native iOS sync indicators
DARWIN_SYNC_WILL_START = "com.apple.itunes-client.syncWillStart"
DARWIN_SYNC_DID_FINISH = "com.apple.itunes-client.syncDidFinish"


class NotificationManager:
    """Orchestrates desktop toast notifications and iPhone on-device notifications."""

    def __init__(
        self,
        ntfy_topic: Optional[str] = None,
        webhook_url: Optional[str] = None,
        enable_windows_toasts: bool = True,
    ) -> None:
        self.ntfy_topic = ntfy_topic
        self.webhook_url = webhook_url
        self.enable_windows_toasts = enable_windows_toasts

    def notify_windows(self, title: str, message: str) -> None:
        """Sends a native Windows Toast notification via PowerShell WinRT."""
        if not self.enable_windows_toasts:
            return

        ps_script = f"""
        [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
        $template = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
        $textNodes = $template.GetElementsByTagName("text")
        $textNodes.Item(0).AppendChild($template.CreateTextNode('{title}')) > $null
        $textNodes.Item(1).AppendChild($template.CreateTextNode('{message}')) > $null
        $toast = [Windows.UI.Notifications.ToastNotification]::new($template)
        [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("iOS Syncer").Show($toast)
        """
        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
                check=False,
                timeout=3,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception as exc:
            logger.debug("Windows toast error: %s", exc)

    def notify_iphone(
        self, title: str, message: str, tags: Optional[list[str]] = None
    ) -> bool:
        """
        Pushes a lockscreen banner notification directly to the iPhone via ntfy.sh or webhook.
        Works with the free ntfy iOS app on the App Store.
        """
        if self.ntfy_topic:
            url = f"https://ntfy.sh/{self.ntfy_topic}"
            headers = {
                "Title": title,
                "Priority": "default",
                "Tags": ",".join(tags or ["camera", "arrow_down"]),
            }
            try:
                req = urllib.request.Request(
                    url, data=message.encode("utf-8"), headers=headers, method="POST"
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    return resp.status == 200
            except Exception as exc:
                logger.debug("Failed sending iPhone push via ntfy: %s", exc)

        if self.webhook_url:
            try:
                payload = json.dumps({"title": title, "message": message}).encode("utf-8")
                req = urllib.request.Request(
                    self.webhook_url,
                    data=payload,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    return resp.status in {200, 201, 204}
            except Exception as exc:
                logger.debug("Failed webhook trigger: %s", exc)

        return False

    async def trigger_ios_sync_indicator_start(self, lockdown: LockdownClient) -> None:
        """Triggers the native spinning sync arrows in the iOS status bar."""
        try:
            from pymobiledevice3.services.notification_proxy import NotificationProxyService

            async with NotificationProxyService(lockdown) as proxy:
                await proxy.notify_post(DARWIN_SYNC_WILL_START)
                logger.debug("Posted Darwin syncWillStart to iOS status bar.")
        except Exception as exc:
            logger.debug("Could not set iOS status bar sync indicator: %s", exc)

    async def trigger_ios_sync_indicator_finish(self, lockdown: LockdownClient) -> None:
        """Dismisses the spinning sync arrows in the iOS status bar."""
        try:
            from pymobiledevice3.services.notification_proxy import NotificationProxyService

            async with NotificationProxyService(lockdown) as proxy:
                await proxy.notify_post(DARWIN_SYNC_DID_FINISH)
                logger.debug("Posted Darwin syncDidFinish to iOS status bar.")
        except Exception as exc:
            logger.debug("Could not dismiss iOS status bar sync indicator: %s", exc)
