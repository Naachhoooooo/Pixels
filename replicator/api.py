from typing import List, Optional, Tuple

from pydantic import ValidationError
from rich.progress import Progress, SpinnerColumn, TextColumn

from config import RcloneListResponse, RcloneSizeResponse, SyncError
from daemon import AsyncRcloneDaemon
from utils import console, logger, print_step_success

class AsyncRcloneAPI:
    """Interacts with the Rclone Engine asynchronously"""

    def __init__(self, daemon: AsyncRcloneDaemon):
        self.d = daemon

    async def get_dynamic_folder(self, remote: str, prefix: str) -> str:
        logger.debug(f"Locating dynamic target folder on {remote} with prefix '{prefix}'")
        with Progress(
            SpinnerColumn(),
            TextColumn(f"[yellow]Locating target folder on {remote.strip(':')}...[/]"),
            console=console, transient=True
        ) as p:
            p.add_task("locating", total=None)

            try:
                resp_data = await self.d.post(
                    "operations/list",
                    json={"fs": remote, "remote": "", "opt": {"dirsOnly": True}}
                )
                model = RcloneListResponse(**resp_data)
                
                matches = [item.Name for item in model.list if item.IsDir and item.Name.startswith(prefix)]
                if len(matches) == 1:
                    folder_name = matches[0]
                    logger.debug(f"Target folder identified: {folder_name}")
                    return folder_name
                elif len(matches) > 1:
                    raise SyncError(f"Ambiguous folder resolution: {len(matches)} folders match prefix '{prefix}' on {remote}. Manual intervention required to delete old duplicates.")

                raise SyncError(f"No folder starting with '{prefix}' found on {remote}")
            except ValidationError as e:
                logger.error(f"Pydantic Validation Error in get_dynamic_folder: {e}")
                raise SyncError(f"API Contract Validation failed: {e}")
            except Exception as e:
                logger.critical(f"Failed dynamic folder locator: {e}", exc_info=True)
                raise SyncError(f"Failed to list directories on {remote}: {e}")

    async def get_folder_stats(
        self, remote: str, folder_name: str, quiet: bool = False, step_info: Optional[Tuple[int, int]] = None
    ) -> Tuple[str, str, int, int]:
        """Returns (remote, folder, raw_bytes, item_count). Designed for asyncio.gather."""
        path = f"{remote}{folder_name}" if remote.endswith(":") else f"{remote}/{folder_name}"
        logger.debug(f"Querying size for {path}")

        progress: Optional[Progress] = None
        if not quiet:
            progress = Progress(
                SpinnerColumn(),
                TextColumn(f"[magenta]Calculating statistics for {path}...[/]"),
                console=console, transient=True
            )
            progress.start()

        try:
            resp_data = await self.d.post("operations/size", json={"fs": path})
            model = RcloneSizeResponse(**resp_data)

            if not quiet:
                gb_display = model.bytes / (1024 ** 3)
                console.print(f"[bold green]\\[SUCCESS][/] Remote statistics verified: {gb_display:.3f} GB | {model.count:,} Items")

            return remote, folder_name, model.bytes, model.count
        except Exception as e:
            logger.error(f"Size calc failed for {path}: {e}")
            if quiet:
                return remote, folder_name, 0, 0
            raise SyncError(f"Failed to get folder stats for {path}: {e}")
        finally:
            if progress is not None:
                progress.stop()

    async def get_all_folders(self, remote: str) -> List[str]:
        try:
            resp_data = await self.d.post(
                "operations/list",
                json={"fs": remote, "remote": "", "opt": {"dirsOnly": True}},
            )
            model = RcloneListResponse(**resp_data)
            return [item.Name for item in model.list if item.IsDir]
        except Exception as e:
            logger.error(f"Failed to list all folders on {remote}: {e}")
            return []

    async def rename_folder(
        self, remote: str, old_name: str, prefix: str,
        raw_bytes: int, count: int, dry_run: bool = False, step_info: Optional[Tuple[int, int]] = None
    ) -> None:
        gb_size = raw_bytes / (1024 ** 3)
        new_folder = f"{prefix} - {gb_size:.3f} GB - {count} Items"

        if old_name == new_folder:
            console.print(f"  [dim]↳ Target name matches: {new_folder}[/dim]")
            print_step_success("[bold green]\\[INFO][/] Renaming skipped (up to date)", step_info)
            return

        if dry_run:
            console.print(f"  [dim]↳ Target name would be: {new_folder}[/dim]")
            print_step_success("[bold yellow]\\[DRY RUN][/] Renaming skipped", step_info)
            return

        with Progress(
            SpinnerColumn(),
            TextColumn("[yellow]Applying nomenclature update...[/]"),
            console=console, transient=True
        ) as p:
            p.add_task("rename", total=None)
            try:
                payload = {
                    "srcFs": f"{remote}{old_name}",
                    "dstFs": f"{remote}{new_folder}",
                    "deleteEmptySrcDirs": True
                }
                resp = await self.d.post("sync/move", json=payload)
                if "error" in resp:
                    raise SyncError(resp["error"])
                
                console.print(f"  [dim]↳ Target name applied: {new_folder}[/dim]")
                print_step_success("[bold green]\\[SUCCESS][/] Folder successfully renamed", step_info)
            except Exception as e:
                raise SyncError(f"Nomenclature update failed: {e}")

    async def get_next_checkpoint_number(self, remote: str, checkpoint_prefix: str) -> int:
        """Scans remote for existing Checkpoint N folders and returns the next number to use."""
        import re
        folders = await self.get_all_folders(remote)
        # Match "RClone - Checkpoint N - ..." patterns
        pattern = re.compile(
            r"^" + re.escape(checkpoint_prefix) + r"\s+(\d+)",
            re.IGNORECASE
        )
        numbers = []
        for f in folders:
            m = pattern.match(f)
            if m:
                numbers.append(int(m.group(1)))
        return (max(numbers) + 1) if numbers else 1
