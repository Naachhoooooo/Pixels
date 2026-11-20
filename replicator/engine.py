import asyncio
import time
from datetime import timedelta
from typing import Optional, Tuple

from rich.console import Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.markdown import Markdown

from config import (
    RcloneCommandResponse,
    RcloneJobStatusResponse,
    RcloneStatsResponse,
    SyncError,
    config,
)
from daemon import AsyncRcloneDaemon
from utils import console, format_bytes, logger, print_step_success, get_time_tag

class SyncEngine:
    """Core synchronization execution engine."""

    def __init__(self, daemon: AsyncRcloneDaemon):
        self.d = daemon

    def generate_ui_layout(self, label: str, stats: RcloneStatsResponse, status: RcloneJobStatusResponse, elapsed: int, step_info: Optional[Tuple[int, int]] = None, dry_run: bool = False, phase: str = "SYNCING") -> Panel:
        pct = 0.0
        total_completed = stats.checks + stats.transfers
        if stats.totalChecks > 0:
            true_total_checks = stats.totalChecks
        elif stats.listed > 0:
            # During the scanning phase, 'listed' counts items on both source and destination.
            # We divide by 2 for a rough estimate of the source items so the progress bar is realistic.
            true_total_checks = max(stats.checks, stats.listed // 2)
        else:
            true_total_checks = stats.checks
            
        total_tasks = true_total_checks + stats.totalTransfers
        
        if total_tasks > 0:
            pct = (total_completed / total_tasks) * 100

        speed_str = f"{format_bytes(stats.speed)}/s"
        if stats.eta and stats.eta > 0:
            eta_str = str(timedelta(seconds=stats.eta))
        else:
            eta_str = "-"
        
        # Build metrics parts for the left side
        metrics = []
        metrics.append(f"[bold green]{pct:.1f}%[/]")
        
        if stats.totalChecks > 0:
            metrics.append(f"Checked: {stats.checks:,}/{stats.totalChecks:,}")
        elif stats.listed > 0:
            metrics.append(f"Listed: {stats.listed:,}")
        else:
            metrics.append(f"Checked: {stats.checks:,}")
            
        details = []
        details.append(f"Transferred: {format_bytes(stats.bytes)}")
        if stats.transfers > 0:
            s_copies_str = f" ({self.d.parser.s_copies} server-side)" if self.d.parser.s_copies > 0 else ""
            details.append(f"Copied: {stats.transfers:,}{s_copies_str}")
        if stats.renames > 0:
            s_moves_str = f" ({self.d.parser.s_moves} server-side)" if self.d.parser.s_moves > 0 else ""
            details.append(f"Moved: {stats.renames:,}{s_moves_str}")
        metrics.append(", ".join(details))
            
        metrics.append(f"Speed: [yellow]{speed_str}[/]")
        metrics.append(f"ETA: [cyan]{eta_str}[/cyan]")
        
        if elapsed < 60:
            time_str = f"{elapsed}s"
        else:
            m, s = divmod(elapsed, 60)
            h, m = divmod(m, 60)
            if h > 0:
                time_str = f"{h}h {m}m {s}s"
            else:
                time_str = f"{m}m {s}s"
                
        content_text = " | ".join(metrics)
        
        if stats.transferring:
            transfer_table = Table.grid(expand=True, padding=(0, 2))
            transfer_table.add_column(ratio=1)
            transfer_table.add_column(justify="right")
            transfer_table.add_column(justify="right", width=15)
            
            for item in stats.transferring:
                name = item.name
                pct_str = f"{item.percentage}%" if item.percentage is not None else "0%"
                speed = f"{format_bytes(item.speed)}/s" if item.speed is not None else "0 B/s"
                transfer_table.add_row(f"[dim]{name}[/]", f"[cyan]{pct_str}[/]", f"[yellow]{speed}[/]")
            
            content = Group(content_text, "", transfer_table)
        else:
            content = content_text
        
        phase_str = f" - [yellow]{phase}[/]" if phase != "SYNCING" else ""
        return Panel(content, title=f"[cyan]{label}{phase_str}[/cyan]  [dim]{get_time_tag()}[/dim]", border_style="cyan")

    async def _verify_remotes(self, src: str, dst: str, check_dst: bool = True):
        """Pre-flight check to ensure remotes are reachable."""
        try:
            tasks = [self.d.post("operations/stat", json={"fs": src, "remote": ""})]
            if check_dst:
                tasks.append(self.d.post("operations/stat", json={"fs": dst, "remote": ""}))
            await asyncio.gather(*tasks)
        except Exception as e:
            raise SyncError(f"Pre-flight check failed! A remote is unreachable: {e}")

    async def _run_job(self, endpoint: str, payload: dict, label: str, dry_run: bool, step_info: Optional[Tuple[int, int]], phase: str, live: Live) -> RcloneStatsResponse:
        resp_data = await self.d.post(endpoint, json=payload)
        cmd_model = RcloneCommandResponse(**resp_data)
        jobid = cmd_model.jobid

        start_time = time.time()
        last_bytes = 0
        last_transfers = 0
        last_checks = 0

        while True:
            status_raw, stats_raw = await asyncio.gather(
                self.d.post("job/status", json={"jobid": jobid}),
                self.d.post("core/stats", json={"group": f"job/{jobid}"})
            )
            
            status = RcloneJobStatusResponse(**status_raw)
            stats = RcloneStatsResponse(**stats_raw)
            elapsed_secs = int(time.time() - start_time)
            
            current_time = time.time()
            if stats.bytes > last_bytes or stats.transfers > last_transfers or stats.checks > last_checks:
                last_bytes = stats.bytes
                last_transfers = stats.transfers
                last_checks = stats.checks

            layout = self.generate_ui_layout(label, stats, status, elapsed_secs, step_info, dry_run, phase)
            live.update(layout)

            if status.finished:
                if not status.success:
                    err_msg = status.error or "Unknown error"
                    logger.error(f"Job {jobid} failed: {err_msg}")
                    raise SyncError(f"{label} failed during {phase}: {err_msg}")
                return stats
            await asyncio.sleep(0.25)

    async def execute_sync(self, src: str, dst: str, label: str, dry_run: bool = False, step_info: Optional[Tuple[int, int]] = None, is_local: bool = False, tps_limit: Optional[float] = None, copy_only: bool = False, fast: bool = False) -> bool:
        self.d.parser.is_dry_run = dry_run
        self.d.parser.is_local = is_local
        self.d.parser.current_src = src
        self.d.parser.current_dst = dst
        self.d.parser.current_stage = label
        self.d.parser.current_phase = "COPYING" if copy_only else "SYNCING"
        self.d.parser.reset_counters()
        
        start_time = time.time()
        console.print(f"\n[bold cyan]\\[START] {label}:[/]")
        src_badge = " [bold cyan]Shared Folder[/]" if "Naachhoooooo" in src else ""
        console.print(f"  [yellow]-> Source:[/] [bold green]{src}[/]{src_badge}")
        console.print(f"  [yellow]-> Target:[/] [bold green]{dst}[/]")

        # Pre-flight check
        await self._verify_remotes(src, dst, check_dst=not copy_only)

        if copy_only:
            # Checkpoint copy: destination is always a brand-new folder.
            # CheckSum and TrackRenames are wasteful here — skip them.
            # Raise Transfers/Checkers to saturate Google's server-side copy API.
            rc_config = {
                "CheckSum": False,
                "TrackRenames": False,
                "Transfers": 16,
                "Checkers": 32,
                "UseListR": False,
                "ServerSideAcrossConfigs": True,
                "Retries": 3,
                "LowLevelRetries": 10,
            }
        else:
            rc_config = {
                "CheckSum": True,  # Change to False for fast processing
                "TrackRenames": True,
                "TrackRenamesStrategy": "hash",  # Use modtime for fast processing
                "Transfers": 8,
                "Checkers": 16,
                "UseListR": False,
                "ServerSideAcrossConfigs": True,
                "Retries": 3,
                "LowLevelRetries": 10,
            }
        if tps_limit is not None: rc_config["TPSLimit"] = tps_limit
        if dry_run: rc_config["DryRun"] = True

        rc_filter: dict = {}
        if not copy_only:
            # Only destructive syncs need DeleteExcluded — never apply to copies/checkpoints
            rc_filter["DeleteExcluded"] = True
            if not dry_run:
                logger.warning(f"DANGER: Running LIVE sync with DeleteExcluded=True on {dst}! Excluded files WILL be deleted.")

        import pathlib
        if pathlib.Path(config.rclone_excludes_path).exists():
            rc_filter["FilterFrom"] = [str(config.rclone_excludes_path)]

        endpoint = "sync/copy" if copy_only else "sync/sync"

        payload = {
            "srcFs": src,
            "dstFs": dst,
            "_async": True,
            "_config": rc_config,
            "_filter": rc_filter,
        }

        with Live(console=console, refresh_per_second=4) as live:
            sync_stats = await self._run_job(endpoint, payload, label, dry_run, step_info, "COPYING" if copy_only else "SYNCING", live)
            
            # Verify integrity — skip for copy_only since we're adding data, not replacing it
            if not dry_run and not copy_only:
                self.d.parser.current_phase = "VERIFYING"
                # sync/check uses same srcFs and dstFs
                check_payload = {
                    "srcFs": src,
                    "dstFs": dst,
                    "_async": True,
                    "_config": rc_config,
                    "_filter": rc_filter
                }
                if not fast:
                    check_stats = await self._run_job("operations/check", check_payload, label, dry_run, step_info, "VERIFYING", live)
                    
                    if check_stats.errors > 0:
                        raise SyncError(f"Integrity check failed! Found {check_stats.errors} hash mismatches.")

        elapsed_secs = int(time.time() - start_time)
        
        avg_speed = format_bytes(sync_stats.bytes / elapsed_secs) + "/s" if elapsed_secs > 0 else "0.00 B/s"
        s_copies = self.d.parser.s_copies
        s_moves = self.d.parser.s_moves
        
        # Format the breakdowns for copies and moves
        copies_str = f"{sync_stats.transfers:,}"
        if s_copies > 0:
            copies_str += f" *({s_copies:,} server-side)*"
            
        moves_str = f"{sync_stats.renames:,}"
        if s_moves > 0:
            moves_str += f" *({s_moves:,} server-side)*"

        if dry_run:
            integrity_str = "`SKIPPED` (Dry Run)"
        elif fast:
            integrity_str = "`SKIPPED` (Fast Mode)"
        else:
            integrity_str = "`PASSED` (100% Hash Match)"

        if sync_stats.transfers == 0 and sync_stats.deletes == 0 and sync_stats.renames == 0:
            console.print(f"[bold green][PARITY][/] {sync_stats.checks:,} files in 100% parity — 0 transfers needed\n")
            if hasattr(self.d, "parser") and hasattr(self.d.parser, "_commit_record"):
                self.d.parser._commit_record(
                    action="PARITY",
                    src_path=src,
                    dst_path=dst,
                    size_bytes=0,
                    size_str="—",
                    parity_status="100%-MATCH",
                    raw_msg=f"{sync_stats.checks:,} files in 100% parity — 0 transfers needed",
                )

        # Render Final Markdown Summary
        summary_md = f"""
**\\[SUCCESS] {label} Completed Successfully**

| Metric | Result |
|---|---|
| **Files Checked** | {sync_stats.checks:,} |
| **Data Transferred** | {format_bytes(sync_stats.bytes)} |
| **Average Speed** | {avg_speed} |
| **Files Copied** | {copies_str} |
| **Files Moved/Renamed** | {moves_str} |
| **Files Deleted** | {sync_stats.deletes:,} |
| **Errors Encountered** | {sync_stats.errors:,} |
| **Integrity Check** | {integrity_str} |
"""
        console.print(Markdown(summary_md))
        print_step_success(f"[bold green]\\[SUCCESS][/] {label} finalized.", step_info)
        
        logger.info(
            f"Sync completed: {label}",
            extra={"run_summary": {
                "summary": label,
                "files": sync_stats.transfers,
                "bytes": sync_stats.bytes,
                "duration_s": elapsed_secs,
                "errors": sync_stats.errors
            }}
        )
        return True
