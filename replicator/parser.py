# replicator/parser.py
from collections import OrderedDict, deque
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import threading
from typing import Callable, Deque, Dict, List, Optional, Set, Tuple, Union

from config import AuditRecord, config
from utils import console, format_bytes, logger

# ---------------------------------------------------------------------------
# Regex Patterns
# ---------------------------------------------------------------------------
SIZE_RE = re.compile(r'\(size ([\d\.]+)\s*([a-zA-Z]*)\)')
SIZE_REPLACE_RE = re.compile(r'\s*\(size [\d\.]+[a-zA-Z]*\)')
RENAMED_FROM_RE = re.compile(r'Renamed from "([^"]+)"')
MOVED_TO_RE = re.compile(r"(?:Moved \(server-side\) to:|Skipped move to)\s+(.+?)(?:\s+as\s+.+)?$")
TAG_STRIP_RE = re.compile(r'\[.*?\]')


class BoundedDedupSet:
    """Bounded FIFO deduplicator across 60,000+ file operations."""

    def __init__(self, maxlen: int = 60000):
        self.maxlen = maxlen
        self._store: OrderedDict[str, None] = OrderedDict()

    def add_if_new(self, key: str) -> bool:
        if key in self._store:
            return False
        self._store[key] = None
        if len(self._store) > self.maxlen:
            self._store.popitem(last=False)
        return True

    def clear(self) -> None:
        self._store.clear()


class LogParser:
    """
    Forensic log parser that ingests Rclone --use-json-log streams, resolves exact
    source and destination paths, displays colored Rich terminal progress, and
    persists a structured JSONL forensic audit log per session.
    """

    def __init__(self, console_obj, session_tag: str = "general", enabled: bool = True):
        self.console = console_obj
        self.session_tag = session_tag
        self.enabled = enabled
        self.is_dry_run: bool = False
        self.is_local: bool = False
        self.current_src: str = ""
        self.current_dst: str = ""
        self.current_stage: str = "SYNC"
        self.current_phase: str = "SYNCING"

        # Operational counters
        self.s_copies: int = 0
        self.s_moves: int = 0
        self.warnings_count: int = 0
        self.errors_count: int = 0
        self.pacer_events_count: int = 0
        self.pacer_backoff_active: bool = False
        self.last_pacer_msg: str = ""
        self._log_counter: int = 0
        self.session_duplicates: List[Dict[str, str]] = []
        self.session_actions: Dict[str, int] = {}

        # Memory bounded deduplication & multi-stage move tracking
        self._emitted_logs = BoundedDedupSet(maxlen=60000)
        self._pending_move_origins: Dict[str, str] = {}
        self._record_seq: int = 0
        self._lock = threading.Lock()

        # Forensic Session JSONL Persistence (Only created lazily on first event during Live Apply)
        self.jsonl_path: Optional[Path] = None
        self._jsonl_file = None

    def close(self) -> None:
        """Flushes and cleanly closes the session JSONL file handle."""
        with self._lock:
            if self._jsonl_file and not self._jsonl_file.closed:
                self._jsonl_file.flush()
                self._jsonl_file.close()

    def reset_counters(self) -> None:
        """Resets stage-specific counters and clears deduplication sets."""
        with self._lock:
            self.s_copies = 0
            self.s_moves = 0
            self.warnings_count = 0
            self.errors_count = 0
            self.pacer_events_count = 0
            self.pacer_backoff_active = False
            self.last_pacer_msg = ""
            self._log_counter = 0
            self._emitted_logs.clear()
            self._pending_move_origins.clear()

    @staticmethod
    def _join_endpoint(base: str, rel: str) -> str:
        """Normalizes and safely joins base paths and remote relative paths."""
        rel_clean = rel.replace("\\", "/").lstrip("/")
        if not base:
            return rel_clean
        if base.endswith(":"):
            return f"{base}{rel_clean}"
        base_clean = base.replace("\\", "/").rstrip("/")
        return f"{base_clean}/{rel_clean}"

    def _format_path_display(self, p1: str, p2: Optional[str] = None) -> str:
        """Formats single or paired paths for clean console output."""
        p1 = p1.replace("\\", "/")
        if not p2:
            return p1
        p2 = p2.replace("\\", "/")
        if p1 == p2:
            return p1
        return f"{p1} -> {p2}"

    def _commit_record(
        self,
        action: str,
        src_path: str,
        dst_path: str,
        size_bytes: int,
        size_str: str,
        parity_status: str,
        raw_msg: str,
    ) -> None:
        """Commits a structured AuditRecord to memory and writes it to the session JSONL file."""
        now = datetime.now()
        ts = now.strftime("%d/%m/%Y %I:%M %p")
        iso_ts = now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        with self._lock:
            self._record_seq += 1
            seq = self._record_seq
            self.session_actions[action] = self.session_actions.get(action, 0) + 1

            effective_parity = (
                "SIMULATED"
                if (self.is_dry_run and parity_status in ("MD5-OK", "MD5-SERVER", "MD5-MOVED"))
                else parity_status
            )

            record = AuditRecord(
                id=seq,
                timestamp=ts,
                iso_time=iso_ts,
                stage=self.current_stage,
                action=action,
                src_path=src_path,
                dst_path=dst_path,
                size_bytes=size_bytes,
                size_str=size_str or "—",
                parity_status=effective_parity,
                raw_msg=raw_msg,
            )

            if self.enabled:
                if self._jsonl_file is None:
                    config.logs_dir.mkdir(parents=True, exist_ok=True)
                    session_stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    self.jsonl_path = config.logs_dir / f"session_{self.session_tag}_{session_stamp}.jsonl"
                    self._jsonl_file = open(self.jsonl_path, "a", encoding="utf-8", buffering=1)
                if not self._jsonl_file.closed:
                    self._jsonl_file.write(record.model_dump_json() + "\n")

    def parse_line(self, line_bytes: bytes) -> None:
        """Parses a log line from Rclone stderr, dispatching JSON records or plaintext fallbacks."""
        try:
            line = line_bytes.decode("utf-8", errors="replace").strip()
        except Exception:
            return
        if not line:
            return

        if line.startswith("{") and line.endswith("}"):
            try:
                record = json.loads(line)
                self._parse_json_record(record)
                return
            except json.JSONDecodeError:
                pass

        # Plaintext fallback (startup notices or unformatted error streams)
        self._parse_plaintext_line(line)

    def _parse_json_record(self, record: dict) -> None:
        level = str(record.get("level", "info")).lower()
        msg = str(record.get("msg", "")).strip()
        item_path = str(record.get("object", "")).strip()
        size_val = record.get("size")

        if not msg:
            return
        if "Serving remote control on" in msg or "as authenticated user" in msg:
            return

        # 1. Google Drive API Pacer / Rate Limiting Detection
        # File operations (moves, renames, copies, deletions) must NEVER be mistaken for Pacer events.
        msg_lower = msg.lower()
        is_file_op = (
            "moved" in msg_lower
            or "renamed" in msg_lower
            or "copied" in msg_lower
            or "deleted" in msg_lower
            or "updated modification time" in msg_lower
        )
        is_pacer_event = (
            not is_file_op
            and (
                "pacer:" in msg_lower
                or "rate limit" in msg_lower
                or "sleeping for" in msg_lower
                or bool(re.search(r'(?:error|http|status|code)\s*:?\s*429\b', msg_lower))
                or "user rate limit exceeded" in msg_lower
            )
        )
        if is_pacer_event:
            self.warnings_count += 1
            self.pacer_events_count += 1
            self.pacer_backoff_active = True
            self.last_pacer_msg = msg[:95]
            self._commit_record(
                action="PACER",
                src_path=self.current_src,
                dst_path=msg,
                size_bytes=0,
                size_str="BACKOFF",
                parity_status="RATE-LIMIT",
                raw_msg=msg,
            )
            console.print(f"[bold magenta][PACER][/bold magenta] [yellow]{msg}[/yellow]")
            return

        if level == "debug":
            return

        if not item_path and ": " in msg:
            parts = msg.split(": ", 1)
            item_path, msg = parts[0], parts[1]

        size_bytes = int(size_val) if isinstance(size_val, (int, float)) and size_val > 0 else 0
        size_str = format_bytes(size_bytes) if size_bytes > 0 else ""

        size_match = SIZE_RE.search(msg)
        if size_match and not size_str:
            val, unit = size_match.group(1), size_match.group(2)
            if unit:
                if unit.endswith('i'):
                    unit = unit[:-1] + "B"
                elif len(unit) == 1 and unit.lower() in ('k', 'm', 'g', 't'):
                    unit = unit.upper() + "B"
                size_str = f"{val} {unit}".strip()

        # 2. Google Drive Duplicate Object Detection (source / destination)
        if "duplicate object found in" in msg_lower:
            self.warnings_count += 1
            where = "source" if "source" in msg_lower else "destination"
            src_full = self._join_endpoint(self.current_src, item_path) if item_path else self.current_src
            dst_full = self._join_endpoint(self.current_dst, item_path) if item_path else self.current_dst
            target_side = src_full if where == "source" else dst_full

            self.session_duplicates.append({
                "item": item_path or msg,
                "where": where,
                "path": target_side,
                "stage": self.current_stage,
            })

            self._commit_record(
                action="DUPLICATE",
                src_path=src_full,
                dst_path=dst_full,
                size_bytes=size_bytes,
                size_str="DUPE",
                parity_status="DUPE-IGNORE",
                raw_msg=msg,
            )
            console.print(
                f"[bold red][DUPLICATE][/bold red] Duplicate object found in {where}: "
                f"[yellow]{self._format_path_display(item_path)}[/yellow] [dim](Rclone ignored 1 instance)[/dim]"
            )
            return

        # 3. Check-pass / Hash Mismatch / Transfer Errors
        if level in ("error", "critical", "fatal"):
            self.errors_count += 1
            parity = (
                "MISMATCH"
                if ("differ" in msg_lower or "hash" in msg_lower or self.current_phase == "VERIFYING")
                else "ERROR"
            )
            src_full = self._join_endpoint(self.current_src, item_path) if item_path else self.current_src
            dst_full = self._join_endpoint(self.current_dst, item_path) if item_path else msg
            self._commit_record(
                action="ERROR",
                src_path=src_full,
                dst_path=f"{dst_full} ({msg})",
                size_bytes=size_bytes,
                size_str=size_str or "ERR",
                parity_status=parity,
                raw_msg=msg,
            )
            if item_path:
                console.print(f"[bold red][ERROR][/] {self._format_path_display(item_path)}: {msg}")
            else:
                console.print(f"[bold red][ERROR][/] {msg}")
            return

        same_remote = (
            ":" in self.current_src
            and ":" in self.current_dst
            and self.current_src.split(":")[0] == self.current_dst.split(":")[0]
            and len(self.current_src.split(":")[0]) > 1
        )

        is_dry = self.is_dry_run or "--dry-run" in msg
        dry_tag = "[bold red][DRY][/bold red] " if is_dry else ""

        action_code = ""
        action_tag = ""
        parity_status = "MD5-OK"
        formatted_payload = ""
        is_transferred = False

        suffix = f" - {size_str}" if size_str else ""

        # 3. Server-Side Copy & Standard Copy / Upload
        if "Copied (server-side copy)" in msg or "server-side copy" in msg or "Copied (server-side)" in msg:
            action_code = "S-COPY"
            action_tag = "[bold green][Server Side - Copy][/bold green] "
            parity_status = "MD5-SERVER"
            self.s_copies += 1
            src_full = self._join_endpoint(self.current_src, item_path)
            dst_full = self._join_endpoint(self.current_dst, item_path)
            formatted_payload = f"{self._format_path_display(item_path)}{suffix}"
            is_transferred = True
        elif "Copied" in msg or "Skipped copy" in msg or "copying" in msg:
            if self.is_local:
                action_code = "UPLOAD"
                action_tag = "[bold cyan][Uploaded][/bold cyan] "
                parity_status = "MD5-OK"
            elif "Skipped copy" in msg and same_remote:
                action_code = "S-COPY"
                action_tag = "[bold green][Server Side - Copy][/bold green] "
                parity_status = "MD5-SERVER"
                self.s_copies += 1
            else:
                action_code = "COPY"
                action_tag = "[green][Copy][/green] "
                parity_status = "MD5-OK"
            src_full = self._join_endpoint(self.current_src, item_path)
            dst_full = self._join_endpoint(self.current_dst, item_path)
            formatted_payload = f"{self._format_path_display(item_path)}{suffix}"
            is_transferred = True

        # 4. Server-Side Move & Hash-Tracked Renames
        elif (
            "Moved (server-side)" in msg
            or "Renamed (server-side)" in msg
            or "Moved" in msg
            or "Skipped move" in msg
            or "Renamed" in msg
        ):
            is_server_side = (
                "server-side" in msg
                or (("Skipped move" in msg or "Renamed" in msg) and same_remote)
            )
            action_code = "S-MOVE" if is_server_side else "MOVE"
            action_tag = (
                "[bold yellow][Server Side - Move][/bold yellow] "
                if is_server_side
                else "[yellow][Move][/yellow] "
            )
            parity_status = "MD5-MOVED"
            if "Renamed from" not in msg:
                self.s_moves += 1

            renamed_match = RENAMED_FROM_RE.search(msg)
            moved_to_match = MOVED_TO_RE.search(msg)

            if renamed_match:
                old_rel = renamed_match.group(1)
                # True semantic path resolution: both old and new exist on current_dst!
                src_full = self._join_endpoint(self.current_dst, old_rel)
                dst_full = self._join_endpoint(self.current_dst, item_path)
                formatted_payload = f"{self._format_path_display(old_rel, item_path)}{suffix}"
            elif moved_to_match:
                new_rel = moved_to_match.group(1).strip()
                src_full = self._join_endpoint(self.current_dst, item_path)
                dst_full = self._join_endpoint(self.current_dst, new_rel)
                formatted_payload = f"{self._format_path_display(item_path, new_rel)}{suffix}"
            elif msg == "Moved (server-side)" and item_path:
                self._pending_move_origins[item_path] = item_path
                return
            else:
                src_full = self._join_endpoint(self.current_dst, item_path)
                dst_full = self._join_endpoint(self.current_dst, item_path)
                formatted_payload = f"{self._format_path_display(item_path)}{suffix}"

        # 5. File Deletions (Pruned from destination)
        elif (
            "Deleted" in msg
            or "Not deleting" in msg
            or "Skipped delete" in msg
            or "Skipped remove directory" in msg
        ):
            action_code = "DELETE"
            action_tag = "[bold red][Delete][/bold red] "
            src_full = self._join_endpoint(self.current_dst, item_path)
            dst_full = "—"
            parity_status = "REMOVED"
            size_str = "—"
            formatted_payload = self._format_path_display(item_path)

        # 6. Metadata / EXIF Timestamp Updates
        elif "Updated modification time" in msg or "set directory modification time" in msg:
            action_code = "MODTIME"
            action_tag = "[bold blue][Modified][/bold blue] "
            src_full = self._join_endpoint(self.current_dst, item_path)
            dst_full = "—"
            parity_status = "META-SYNC"
            size_str = "—"
            formatted_payload = self._format_path_display(item_path)

        # Deduplicate and commit
        if action_code:
            dedup_key = f"{self.current_stage}:{action_code}:{src_full}->{dst_full}"
            if not self._emitted_logs.add_if_new(dedup_key):
                return

            self._commit_record(
                action=action_code,
                src_path=src_full,
                dst_path=dst_full,
                size_bytes=size_bytes,
                size_str=size_str or "—",
                parity_status=parity_status,
                raw_msg=msg,
            )

            if is_transferred:
                self._log_counter += 1

            if formatted_payload:
                formatted_payload = f"[grey53]{formatted_payload}[/grey53]"

            console.print(f"{dry_tag}{action_tag}{formatted_payload}")

    def _parse_plaintext_line(self, line: str) -> None:
        """Fallback for plaintext notices and non-JSON stderr messages."""
        if "duplicate object found in" in line.lower():
            self.warnings_count += 1
            where = "source" if "source" in line.lower() else "destination"
            self.session_duplicates.append({
                "item": line,
                "where": where,
                "path": line,
                "stage": self.current_stage,
            })
            console.print(f"[bold red][DUPLICATE][/bold red] {line}")
            return
        elif "ERROR : " in line:
            payload = line.split("ERROR : ", 1)[1]
            if ": " in payload and "/" in payload.split(": ")[0]:
                err_path, err_msg = payload.split(": ", 1)
                console.print(f"[bold red][ERROR][/] {self._format_path_display(err_path)}: {err_msg}")
            else:
                console.print(f"[bold red][ERROR][/] {payload}")
        elif "Failed to " in line or "Fatal error" in line:
            console.print(f"[bold red][FATAL][/] {line}")
        elif "DEBUG : " not in line and line:
            if "Serving remote control on" not in line and "as authenticated user" not in line:
                console.print(f"[bold yellow][WARN][/] {line}")

    def export_csv(self, output_path: Union[Path, str]) -> int:
        """Exports the recorded audit events from the session JSONL to a clean forensic CSV."""
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        self.close()
        if not self.jsonl_path or not self.jsonl_path.is_file():
            return 0

        fieldnames = [
            "ID",
            "ISO_Timestamp",
            "Stage",
            "Action",
            "Source_Path",
            "Destination_Path",
            "Size_Bytes",
            "Size_Formatted",
            "Hash_Parity_Status",
            "Raw_Rclone_Detail",
        ]

        count = 0
        with open(self.jsonl_path, "r", encoding="utf-8") as jf, open(out, "w", newline="", encoding="utf-8") as cf:
            writer = csv.DictWriter(cf, fieldnames=fieldnames)
            writer.writeheader()
            for line in jf:
                if not line.strip():
                    continue
                record = json.loads(line)
                writer.writerow({
                    "ID": record.get("id"),
                    "ISO_Timestamp": record.get("iso_time"),
                    "Stage": record.get("stage"),
                    "Action": record.get("action"),
                    "Source_Path": record.get("src_path"),
                    "Destination_Path": record.get("dst_path"),
                    "Size_Bytes": record.get("size_bytes"),
                    "Size_Formatted": record.get("size_str"),
                    "Hash_Parity_Status": record.get("parity_status"),
                    "Raw_Rclone_Detail": record.get("raw_msg"),
                })
                count += 1
        return count
