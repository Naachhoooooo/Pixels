"""
Configuration and defaults for iOS Syncer.
Supports persistent JSON settings in ~/.ios_syncer/config.json.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("ios_syncer.config")

CONFIG_FILE_PATH = Path(os.path.expanduser("~/.ios_syncer/config.json"))


@dataclass
class SyncConfig:
    """Runtime configuration settings."""
    destination_dir: Path = Path(os.path.expanduser("~/Pictures/iOS Syncer"))
    catalog_db_path: Path = Path(os.path.expanduser("~/.ios_syncer/sync_catalog.db"))
    folder_template: str = "{YYYY}/{MM}"
    chunk_size_bytes: int = 524288  # 512 KB
    daemon_interval_seconds: int = 300  # 5 minutes
    strict_uuid_mode: bool = False
    motion_photo_mode: bool = False  # If True, binds Live Photos into single Android Motion Photo file
    transport_mode: str = "auto"  # 'auto', 'usb', or 'wifi'
    ntfy_topic: Optional[str] = None  # Free iPhone lockscreen push alerts via ntfy.sh
    webhook_url: Optional[str] = None  # Custom webhook URL for iOS Shortcuts triggers

    def ensure_directories(self) -> None:
        """Creates target destination and database parent directories."""
        self.destination_dir.mkdir(parents=True, exist_ok=True)
        self.catalog_db_path.parent.mkdir(parents=True, exist_ok=True)

    @classmethod
    def load(cls, config_path: Optional[Path] = None) -> SyncConfig:
        """Loads configuration from persistent JSON file if present, falling back to defaults."""
        target = config_path or CONFIG_FILE_PATH
        cfg = cls()
        if target.exists():
            try:
                data = json.loads(target.read_text(encoding="utf-8"))
                if "destination_dir" in data:
                    cfg.destination_dir = Path(os.path.expanduser(data["destination_dir"]))
                if "catalog_db_path" in data:
                    cfg.catalog_db_path = Path(os.path.expanduser(data["catalog_db_path"]))
                if "folder_template" in data:
                    cfg.folder_template = str(data["folder_template"])
                if "chunk_size_bytes" in data:
                    cfg.chunk_size_bytes = int(data["chunk_size_bytes"])
                if "daemon_interval_seconds" in data:
                    cfg.daemon_interval_seconds = int(data["daemon_interval_seconds"])
                if "strict_uuid_mode" in data:
                    cfg.strict_uuid_mode = bool(data["strict_uuid_mode"])
                if "motion_photo_mode" in data:
                    cfg.motion_photo_mode = bool(data["motion_photo_mode"])
                if "transport_mode" in data:
                    cfg.transport_mode = str(data["transport_mode"]).lower()
                if "ntfy_topic" in data:
                    cfg.ntfy_topic = data["ntfy_topic"]
                if "webhook_url" in data:
                    cfg.webhook_url = data["webhook_url"]
                logger.debug("Loaded configuration from %s", target)
            except Exception as exc:
                logger.warning("Failed parsing config file %s: %s; using defaults.", target, exc)
        return cfg

    def save(self, config_path: Optional[Path] = None) -> None:
        """Saves current configuration to persistent JSON file."""
        target = config_path or CONFIG_FILE_PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        data: dict[str, Any] = {
            "destination_dir": str(self.destination_dir),
            "catalog_db_path": str(self.catalog_db_path),
            "folder_template": self.folder_template,
            "chunk_size_bytes": self.chunk_size_bytes,
            "daemon_interval_seconds": self.daemon_interval_seconds,
            "strict_uuid_mode": self.strict_uuid_mode,
            "motion_photo_mode": self.motion_photo_mode,
            "transport_mode": self.transport_mode,
            "ntfy_topic": self.ntfy_topic,
            "webhook_url": self.webhook_url,
        }
        target.write_text(json.dumps(data, indent=2), encoding="utf-8")
        logger.info("Saved configuration to %s", target)


DEFAULT_CONFIG = SyncConfig()
