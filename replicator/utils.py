import json
import logging
import logging.handlers
import queue
import secrets
import socket
import string
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Tuple
import time

from rich.console import Console
from rich.table import Table

console = Console()
_log_listener = None

def format_bytes(size_bytes: float) -> str:
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size_bytes < 1024.0:
            return f"{size_bytes:.2f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.2f} PB"

class JSONFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        time_str = datetime.fromtimestamp(record.created).astimezone().strftime("%Y-%m-%d %H:%M:%S")
        
        if hasattr(record, "file_action"):
            fa = record.file_action
            log_obj = {
                "t": time_str,
                "action": fa["action"],
            }
            if fa["action"] in ("MOVE", "S-MOVE", "RENAME"):
                log_obj["src"] = fa["src_path"]
                log_obj["dst"] = fa["dst_path"]
            else:
                log_obj["path"] = fa["dst_path"]
            
            if fa.get("size"):
                log_obj["size"] = fa["size"]

        elif hasattr(record, "session_overview"):
            so = record.session_overview
            log_obj = {"t": time_str, **so}
                
        elif hasattr(record, "run_summary"):
            rs = record.run_summary
            log_obj = {
                "t": time_str,
                "summary": rs["summary"],
                "files": rs["files"],
                "bytes": rs["bytes"],
                "duration_s": rs["duration_s"],
                "errors": rs["errors"]
            }
        else:
            log_obj = {
                "t": time_str,
                "level": record.levelname,
                "message": record.getMessage()
            }
            if record.exc_info:
                log_obj["exception"] = self.formatException(record.exc_info)

        return json.dumps(log_obj, separators=(",", ":"))

class StepTracker:
    def __init__(self, total_steps: int):
        self.current = 1
        self.total = total_steps
        
    def next(self) -> Tuple[int, int]:
        info = (self.current, self.total)
        self.current += 1
        return info

_global_start_time = time.time()

def get_time_tag() -> str:
    elapsed = int(time.time() - _global_start_time)
    hours, remainder = divmod(elapsed, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"

def print_step_success(message: str, step_info: Optional[Tuple[int, int]] = None):
    grid = Table.grid(expand=True)
    grid.add_column(justify="left", ratio=1)
    grid.add_column(justify="right")
    
    right_text = f"[bold white]{get_time_tag()}"
    if step_info:
        right_text += f"  {step_info[0]}/{step_info[1]}"
    right_text += "[/]"
    
    if message.startswith("\n"):
        grid.add_row("", "")
        grid.add_row(message[1:], right_text)
    else:
        grid.add_row(message, right_text)
        
    console.print(grid)

def setup_logging(log_file: Optional[Path] = None) -> logging.Logger:
    global _log_listener
    if not log_file:
        log_dir = Path(__file__).parent / "logs"
        log_dir.mkdir(exist_ok=True)
        log_file = log_dir / "replicator.log"

    file_handler = logging.handlers.RotatingFileHandler(
        log_file, encoding="utf-8", maxBytes=1 * 1024 * 1024, backupCount=5
    )
    file_handler.setFormatter(JSONFormatter())

    logger = logging.getLogger("pixels")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    if not logger.handlers:
        log_queue = queue.Queue(-1)
        queue_handler = logging.handlers.QueueHandler(log_queue)
        _log_listener = logging.handlers.QueueListener(log_queue, file_handler)
        _log_listener.start()
        logger.addHandler(queue_handler)
        
    return logger


def stop_logging() -> None:
    global _log_listener
    if _log_listener is not None:
        try:
            _log_listener.stop()
        except Exception:
            pass
        _log_listener = None

logger = logging.getLogger("pixels")

def generate_rc_credential(length: int = 24) -> str:
    alphabet = string.ascii_letters + string.digits
    return ''.join(secrets.choice(alphabet) for _ in range(length))

def get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('', 0))
        return s.getsockname()[1]
