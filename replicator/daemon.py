import asyncio
import os
import subprocess
from typing import Optional

import httpx
from rich.progress import Progress, SpinnerColumn, TextColumn
from tenacity import retry, wait_exponential, stop_after_attempt, retry_if_exception_type

from config import RCLONE_BIN, SyncError
from parser import LogParser
from utils import console, generate_rc_credential, get_free_port, logger

class AsyncRcloneDaemon:
    """Manages the background Rclone HTTP Server as an Asyncio task"""

    def __init__(self, session_tag: str = "general", enabled: bool = True):
        self.port = get_free_port()
        self.process: Optional[asyncio.subprocess.Process] = None
        self.base_url = f"http://127.0.0.1:{self.port}"
        self._rc_user = generate_rc_credential(16)
        self._rc_pass = generate_rc_credential(24)
        
        self.parser = LogParser(console, session_tag=session_tag, enabled=enabled)
        
        transport = httpx.AsyncHTTPTransport(retries=3)
        self.client = httpx.AsyncClient(
            transport=transport,
            auth=(self._rc_user, self._rc_pass),
            timeout=None
        )

    async def start(self):
        logger.debug(f"Starting Rclone Engine on port {self.port}...")
        cmd = [
            RCLONE_BIN, "rcd",
            f"--rc-addr=127.0.0.1:{self.port}",
            "--use-json-log",
            "-v",
        ]

        env = os.environ.copy()
        env["RCLONE_RC_USER"] = self._rc_user
        env["RCLONE_RC_PASS"] = self._rc_pass

        self.process = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE, env=env
        )
        
        self.log_task = asyncio.create_task(self._log_reader())

        @retry(
            retry=retry_if_exception_type((httpx.RequestError, httpx.HTTPStatusError)),
            wait=wait_exponential(multiplier=0.5, min=0.5, max=2),
            stop=stop_after_attempt(10)
        )
        async def _check_ready():
            resp = await self.client.post(f"{self.base_url}/rc/noop")
            resp.raise_for_status()

        with Progress(
            SpinnerColumn(),
            TextColumn("[cyan]Booting Rclone Engine..."),
            console=console, transient=True
        ) as p:
            p.add_task("booting", total=None)
            try:
                await _check_ready()
                logger.debug("Rclone Engine connected and ready.")
            except Exception as e:
                logger.critical("Failed to connect to Rclone Engine within timeout.")
                self.stop_sync()
                raise SyncError(f"Rclone Engine failed to start: {e}")

    async def _log_reader(self):
        if not self.process or not self.process.stderr:
            return
            
        while True:
            line_bytes = await self.process.stderr.readline()
            if not line_bytes:
                break
            self.parser.parse_line(line_bytes)

    async def stop(self):
        if hasattr(self, 'parser') and hasattr(self.parser, 'close'):
            self.parser.close()

        if hasattr(self, 'log_task') and self.log_task:
            self.log_task.cancel()
            
        if self.process:
            logger.debug("Shutting down Rclone Engine...")
            try:
                await self.client.post(f"{self.base_url}/core/quit")
            except Exception as e:
                logger.debug(f"Ignored error in stop (core/quit): {e}")
            
            try:
                self.process.terminate()
                await asyncio.wait_for(self.process.wait(), timeout=3.0)
            except asyncio.TimeoutError:
                self.process.kill()
            self.process = None
            await self.client.aclose()

    def stop_sync(self):
        if self.process:
            try:
                import psutil
                parent = psutil.Process(self.process.pid)
                for child in parent.children(recursive=True):
                    child.kill()
            except Exception as e:
                logger.debug(f"psutil cleanup failed: {e}")
            finally:
                try:
                    self.process.kill()
                except Exception as e:
                    logger.debug(f"Ignored error in stop (process.kill): {e}")
            self.process = None

    @retry(
        retry=retry_if_exception_type((httpx.RequestError, httpx.HTTPStatusError)),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        stop=stop_after_attempt(5)
    )
    async def post(self, endpoint: str, **kwargs) -> dict:
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        try:
            resp = await self.client.post(url, **kwargs)
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPStatusError as e:
            logger.error(f"HTTP Status Error [{endpoint}]: {e}")
            raise
        except httpx.RequestError as e:
            logger.error(f"HTTP Request Error [{endpoint}]: {e}")
            raise
