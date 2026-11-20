from pathlib import Path
from dataclasses import dataclass, field
from typing import List, Optional
from pydantic import BaseModel, Field, ConfigDict

# ---------------------------------------------------------------------------
# Exceptions & Configuration
# ---------------------------------------------------------------------------
class SyncError(Exception):
    """Raised for recoverable sync failures that should abort the current operation."""
    pass

@dataclass
class SyncConfig:
    rclone_bin: str = "rclone"
    rclone_excludes_path: str = str(Path(__file__).resolve().parent.parent / "rclone-excludes.txt")
    local_sync_src: str = "D:\\RClone - Active"
    local_sync_dst: str = "GDrive_Ajubmx101:RClone - Active"
    sync1_src: str = "GDrive_Ajubmx101:RClone - Active"
    sync1_dst: str = "GDrive_Ajubmx101:RClone - Git Version"
    sync2_remote: str = "GDrive_Naachhoooooo:"
    sync2_src_dir: str = "RClone - Git Version"
    # "GDrive_Naachhoooooo:RClone - Git Version" is a shared folder from "GDrive_Ajubmx101:"
    sync2_dst_prefix: str = "RClone - Live Version"
    # Checkpoint config — source is the current Live Version on the same remote
    checkpoint_remote: str = "GDrive_Naachhoooooo:"
    checkpoint_prefix: str = "RClone - Checkpoint"
    logs_dir: Path = field(default_factory=lambda: Path(__file__).resolve().parent / "logs")
    remotes_to_scan: List[str] = field(default_factory=lambda: [
        "GDrive_Ajubmx101:",
        "GDrive_Naachhoooooo:"
    ])

config = SyncConfig()
RCLONE_BIN = config.rclone_bin

# ---------------------------------------------------------------------------
# Forensic Audit Record Model
# ---------------------------------------------------------------------------
class AuditRecord(BaseModel):
    """Granular per-file forensic record for live terminal & JSONL persistence."""
    id: int
    timestamp: str
    iso_time: str
    stage: str
    action: str          # UPLOAD, S-MOVE, MOVE, S-COPY, COPY, DELETE, MODTIME, PACER, ERROR, VERIFY
    src_path: str
    dst_path: str
    size_bytes: int = 0
    size_str: str = "—"
    parity_status: str = "MD5-OK"   # MD5-OK, MD5-SERVER, MD5-MOVED, SIMULATED, MISMATCH, RATE-LIMIT, REMOVED, META-SYNC
    raw_msg: str = ""

    model_config = ConfigDict(extra='ignore')

# ---------------------------------------------------------------------------
# Pydantic Models for Rclone API
# ---------------------------------------------------------------------------
class RcloneItem(BaseModel):
    Name: str = ""
    IsDir: bool = False
    Size: int = 0

class RcloneListResponse(BaseModel):
    list: List[RcloneItem] = Field(default_factory=list)

class RcloneSizeResponse(BaseModel):
    bytes: int = 0
    count: int = 0

class RcloneTransferItem(BaseModel):
    name: str = "Unknown"
    size: int = 0
    percentage: int = 0
    speed: float = 0.0

class RcloneStatsResponse(BaseModel):
    bytes: int = 0
    totalBytes: int = 0
    speed: float = 0.0
    eta: Optional[int] = None
    checks: int = 0
    totalChecks: int = 0
    listed: int = 0
    transfers: int = 0
    totalTransfers: int = 0
    renames: int = 0
    deletes: int = 0
    errors: int = 0
    transferring: List[RcloneTransferItem] = Field(default_factory=list)
    checking: List[str] = Field(default_factory=list)
    
    model_config = ConfigDict(extra='ignore')

class RcloneJobStatusResponse(BaseModel):
    finished: bool = False
    success: bool = False
    error: str = ""
    output: Optional[dict] = None
    
    model_config = ConfigDict(extra='ignore')

class RcloneCommandResponse(BaseModel):
    jobid: int = 0
    
    model_config = ConfigDict(extra='ignore')
