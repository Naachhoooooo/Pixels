"""
SQLite persistence catalog with Write-Ahead Logging (WAL) mode.
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Optional

logger = logging.getLogger("ios_syncer.delta.db")

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS devices (
    udid TEXT PRIMARY KEY,
    device_name TEXT,
    last_sync_timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS sync_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_udid TEXT NOT NULL,
    remote_path TEXT NOT NULL,
    filename TEXT NOT NULL,
    stem TEXT NOT NULL,
    extension TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL,
    remote_mtime INTEGER NOT NULL,
    local_rel_path TEXT NOT NULL,
    md5_hash TEXT NOT NULL,
    live_photo_uuid TEXT,
    sync_status TEXT CHECK(sync_status IN ('pending', 'completed', 'failed')),
    synced_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(device_udid) REFERENCES devices(udid),
    UNIQUE(device_udid, remote_path, file_size_bytes)
);

CREATE TABLE IF NOT EXISTS live_photo_bundles (
    content_identifier TEXT PRIMARY KEY,
    device_udid TEXT NOT NULL,
    stem TEXT NOT NULL,
    image_file_id INTEGER NOT NULL,
    video_file_id INTEGER NOT NULL,
    bundle_status TEXT CHECK(bundle_status IN ('incomplete', 'synced')),
    local_dir_path TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(image_file_id) REFERENCES sync_files(id),
    FOREIGN KEY(video_file_id) REFERENCES sync_files(id)
);

CREATE INDEX IF NOT EXISTS idx_remote_lookup ON sync_files(device_udid, remote_path);
CREATE INDEX IF NOT EXISTS idx_lp_uuid ON sync_files(live_photo_uuid);
CREATE INDEX IF NOT EXISTS idx_sync_status ON sync_files(sync_status);
"""


class SyncDatabase:
    """Manages transactional state and sync history using SQLite in WAL mode."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_db()

    def _init_db(self) -> None:
        """Executes the DDL schema."""
        with self._conn:
            self._conn.executescript(SCHEMA_SQL)

    def close(self) -> None:
        """Closes the underlying database connection."""
        self._conn.close()

    def register_device(self, udid: str, device_name: str) -> None:
        """Upserts a device record."""
        query = """
        INSERT INTO devices (udid, device_name, last_sync_timestamp)
        VALUES (?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(udid) DO UPDATE SET
            device_name=excluded.device_name,
            last_sync_timestamp=CURRENT_TIMESTAMP;
        """
        with self._conn:
            self._conn.execute(query, (udid, device_name))

    def is_file_synced(self, device_udid: str, remote_path: str, file_size_bytes: int) -> bool:
        """
        Fast $O(1)$ signature check: checks if a file with identical path and size
        has already been successfully completed.
        """
        query = """
        SELECT id FROM sync_files
        WHERE device_udid = ? AND remote_path = ? AND file_size_bytes = ? AND sync_status = 'completed';
        """
        cursor = self._conn.execute(query, (device_udid, remote_path, file_size_bytes))
        return cursor.fetchone() is not None

    def record_file_sync(
        self,
        device_udid: str,
        remote_path: str,
        filename: str,
        stem: str,
        extension: str,
        file_size_bytes: int,
        remote_mtime: int,
        local_rel_path: str,
        md5_hash: str,
        live_photo_uuid: Optional[str] = None,
        sync_status: str = "completed",
    ) -> int:
        """Inserts or updates a file sync record."""
        # Ensure device exists to satisfy foreign key constraint
        self.register_device(device_udid, "iOS Device")

        query = """
        INSERT INTO sync_files (
            device_udid, remote_path, filename, stem, extension,
            file_size_bytes, remote_mtime, local_rel_path, md5_hash,
            live_photo_uuid, sync_status, synced_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(device_udid, remote_path, file_size_bytes) DO UPDATE SET
            local_rel_path=excluded.local_rel_path,
            md5_hash=excluded.md5_hash,
            live_photo_uuid=excluded.live_photo_uuid,
            sync_status=excluded.sync_status,
            synced_at=CURRENT_TIMESTAMP;
        """
        with self._conn:
            cursor = self._conn.execute(
                query,
                (
                    device_udid,
                    remote_path,
                    filename,
                    stem,
                    extension,
                    file_size_bytes,
                    remote_mtime,
                    local_rel_path,
                    md5_hash,
                    live_photo_uuid,
                    sync_status,
                ),
            )
            return cursor.lastrowid

    def record_bundle_sync(
        self,
        content_identifier: str,
        device_udid: str,
        stem: str,
        image_file_id: int,
        video_file_id: int,
        bundle_status: str = "synced",
        local_dir_path: Optional[str] = None,
    ) -> None:
        """Records a completed Live Photo bundle relationship."""
        query = """
        INSERT INTO live_photo_bundles (
            content_identifier, device_udid, stem, image_file_id,
            video_file_id, bundle_status, local_dir_path, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(content_identifier) DO UPDATE SET
            bundle_status=excluded.bundle_status,
            local_dir_path=excluded.local_dir_path;
        """
        with self._conn:
            self._conn.execute(
                query,
                (
                    content_identifier,
                    device_udid,
                    stem,
                    image_file_id,
                    video_file_id,
                    bundle_status,
                    local_dir_path,
                ),
            )

    def get_sync_stats(self, device_udid: str) -> dict:
        """Returns aggregate synchronization statistics for a device."""
        query = """
        SELECT
            COUNT(*) as total_files,
            COALESCE(SUM(file_size_bytes), 0) as total_bytes,
            SUM(CASE WHEN sync_status = 'completed' THEN 1 ELSE 0 END) as completed_files
        FROM sync_files
        WHERE device_udid = ?;
        """
        cursor = self._conn.execute(query, (device_udid,))
        row = cursor.fetchone()
        return dict(row) if row else {"total_files": 0, "total_bytes": 0, "completed_files": 0}
