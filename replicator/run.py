import asyncio
import atexit
import json
import logging
import re
import shutil
import signal
import sys
import time
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any, List, Optional, Tuple

import typer
from rich.live import Live
from rich.panel import Panel
from rich.status import Status
from rich.table import Table
from typing_extensions import Annotated

from api import AsyncRcloneAPI
from config import RCLONE_BIN, SyncError, config
from daemon import AsyncRcloneDaemon
from engine import SyncEngine
from utils import StepTracker, console, logger, print_step_success, setup_logging, stop_logging

# ---------------------------------------------------------------------------
# Supported Rclone Deduplication Modes
# ---------------------------------------------------------------------------
class DedupeMode(str, Enum):
    rename = "rename"
    skip = "skip"
    first = "first"
    newest = "newest"
    oldest = "oldest"
    largest = "largest"
    smallest = "smallest"
    list = "list"
    interactive = "interactive"

# ---------------------------------------------------------------------------
# Two-Phase Interactive Google Drive Deduplication Workflow
# ---------------------------------------------------------------------------
async def execute_dedupe_workflow(target: str, mode: str, dry_run: bool, daemon: Optional[Any] = None) -> None:
    start_time = time.time()
    header_mode = "[bold red]DRY RUN (Simulation)[/]" if dry_run else "[bold green]LIVE APPLY[/]"

    # 1. Target Directory & Parameter Header
    header_text = (
        f"[bold white]Target Directory :[/] [cyan]{target}[/]\n"
        f"[bold white]Execution Mode   :[/] {header_mode}\n"
        f"[bold white]Strategy Mode    :[/] [yellow]{mode}[/]"
    )
    console.print()
    console.print(Panel(header_text, title="[bold cyan]Google Drive Deduplication Engine[/bold cyan]", border_style="cyan"))

    # 2. Phase 1: Duplicate Discovery & Live Listing
    console.print("\n[bold cyan]Phase 1: Duplicate Discovery & Listing[/bold cyan]")
    
    cmd_list = [RCLONE_BIN, "dedupe", "--dedupe-mode", "list", target, "--stats", "250ms", "--stats-log-level", "NOTICE", "--use-json-log"]
    proc_list = await asyncio.create_subprocess_exec(
        *cmd_list,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE
    )

    # Determine total items if embedded in target path or folder name
    target_match = re.search(r"(\d+)\s*Items", target, re.IGNORECASE)
    total_items = int(target_match.group(1)) if target_match else 0

    duplicate_sets: List[dict] = []
    current_set: Optional[dict] = None
    items_scanned = 0

    init_status = f"0 / {total_items:,} objects listed" if total_items > 0 else "scanning remote objects..."
    with Status(f"[bold cyan]Crawling remote directory tree...[/] [white]{init_status}[/]", console=console, spinner="dots") as status:
        async def _update_status():
            while proc_list.returncode is None:
                if total_items > 0:
                    pct = min(100.0, (items_scanned / total_items * 100)) if total_items > 0 else 0
                    status.update(f"[bold cyan]Crawling remote directory tree...[/] [white]{items_scanned:,} / {total_items:,} objects listed[/] [cyan]({pct:.0f}%)[/cyan]")
                elif items_scanned > 0:
                    status.update(f"[bold cyan]Crawling remote directory tree...[/] [white]{items_scanned:,} objects listed[/]")
                else:
                    status.update("[bold cyan]Crawling remote directory tree...[/]")
                await asyncio.sleep(0.25)

        status_task = asyncio.create_task(_update_status())

        async def _read_list_stdout():
            nonlocal current_set
            while True:
                line_bytes = await proc_list.stdout.readline()
                if not line_bytes:
                    break
                line = line_bytes.decode('utf-8', errors='replace').rstrip()
                if not line:
                    continue
                
                h = re.match(r"^(.+):\s+(\d+)\s+duplicates$", line.strip())
                if h:
                    current_set = {
                        "path": h.group(1).strip(),
                        "count": int(h.group(2)),
                        "copies": []
                    }
                    duplicate_sets.append(current_set)
                    continue
                
                m = re.match(r"^\s*(\d+):\s+([\d,]+)\s+bytes,\s+([0-9\-:\. ]+),\s+md5\s+([a-f0-9]+)", line)
                if m and current_set:
                    current_set["copies"].append({
                        "idx": int(m.group(1)),
                        "bytes": int(m.group(2).replace(",", "")),
                        "mtime": m.group(3).strip(),
                        "md5": m.group(4).strip()
                    })

        async def _read_list_stderr():
            nonlocal items_scanned, total_items
            while True:
                line_bytes = await proc_list.stderr.readline()
                if not line_bytes:
                    break
                line = line_bytes.decode('utf-8', errors='replace').rstrip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    stats = data.get("stats")
                    if stats:
                        checks = stats.get("checks", 0)
                        listed = stats.get("listed", 0)
                        items_scanned = max(items_scanned, checks, listed)
                        tot_checks = stats.get("totalChecks", 0)
                        if tot_checks > 0 and total_items == 0:
                            total_items = tot_checks
                except Exception:
                    continue

        await asyncio.gather(_read_list_stdout(), _read_list_stderr())
        await proc_list.wait()
        status_task.cancel()

    total_dupes = len(duplicate_sets)
    if total_dupes == 0:
        console.print("[white]0 duplicate objects found. Target is 100% clean.[/white]\n")
        elapsed_total = time.time() - start_time
        m, s = divmod(int(elapsed_total), 60)
        dur_str = f"{m}m {s}s" if m > 0 else f"{elapsed_total:.1f}s"
        console.print(f"  [bold white]• Target Remote:[/]   [cyan]{target}[/]")
        console.print(f"  [bold white]• Execution Mode:[/]  {header_mode}")
        console.print(f"  [bold white]• Strategy Mode:[/]   [yellow]{mode}[/]")
        console.print(f"  [bold white]• Duplicates:[/]      [bold green]0 sets found (Clean)[/bold green]")
        console.print(f"  [bold white]• Duration:[/]        [white]{dur_str}[/]\n")
        return

    console.print(f"[bold green]Found {total_dupes} duplicate set{'s' if total_dupes > 1 else ''} across target directory:[/]\n")

    clones_count = 0
    variants_count = 0

    for i, dset in enumerate(duplicate_sets, 1):
        copies = dset["copies"]
        md5_set = set(c["md5"] for c in copies) if copies else set()
        is_clone = len(md5_set) == 1

        if is_clone:
            clones_count += 1
            type_badge = "[bold green](Identical clone)[/]"
        else:
            variants_count += 1
            type_badge = "[bold yellow](Differing content)[/]"

        console.print(f"  [bold yellow][{i}/{total_dupes}][/bold yellow] [bold white]{dset['path']}[/] [dim]({len(copies)} variants)[/dim]  {type_badge}")
        for j, c in enumerate(copies):
            connector = "└─" if j == len(copies) - 1 else "├─"
            console.print(f"        [dim]{connector}[/dim] Variant {c['idx']}: [cyan]{c['bytes']:,} B[/cyan]  •  [dim]MD5:[/] [white]{c['md5'][:8]}[/]")
        console.print()
        await asyncio.sleep(0.35)

    # 3. Phase 2: Duplicate Resolution
    console.print("[bold cyan]Phase 2: Duplicate Resolution[/bold cyan]")
    
    if dry_run:
        console.print("[dim italic]Simulating safe resolution with rename strategy...[/dim italic]\n")
        pruned_sim = 0
        renamed_sim = 0

        for i, dset in enumerate(duplicate_sets, 1):
            copies = dset["copies"]
            md5_set = set(c["md5"] for c in copies) if copies else set()
            is_clone = len(md5_set) == 1

            if is_clone:
                pruned_sim += len(copies) - 1
                freed_bytes = sum(c["bytes"] for c in copies[1:])
                badge = "[bold red]🗑  WOULD PRUNE CLONE   [/]"
                detail = f"[dim](delete {len(copies)-1} clone • freed {freed_bytes} B)[/dim]"
            else:
                renamed_sim += len(copies)
                badge = "[bold cyan]↺   WOULD RENAME VARIANT[/]"
                detail = f"[dim](preserve all variants with -1, -2 suffixes)[/dim]"

            console.print(f"  [bold yellow][{i}/{total_dupes}][/bold yellow]  {badge}  [bold white]{dset['path']}[/]  {detail}")
            await asyncio.sleep(0.35)

        console.print(f"\n[dim]Dry-run simulation complete. Run with [bold white]--apply[/bold white] to execute on cloud.[/dim]")
    else:
        console.print("[dim italic]Executing live resolution via Google Drive server-side engine...[/dim italic]\n")
        cmd_dedupe = [RCLONE_BIN, "dedupe", "--dedupe-mode", mode, target, "--use-json-log", "--log-level", "INFO"]
        proc_dedupe = await asyncio.create_subprocess_exec(
            *cmd_dedupe,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )

        res_idx = 0
        actual_pruned = 0
        actual_renamed = 0
        total_ops = sum(1 if len(set(c["md5"] for c in d["copies"])) == 1 else len(d["copies"]) for d in duplicate_sets)

        async def _read_live_stderr():
            nonlocal res_idx, actual_pruned, actual_renamed
            while True:
                line_bytes = await proc_dedupe.stderr.readline()
                if not line_bytes:
                    break
                line = line_bytes.decode('utf-8', errors='replace').rstrip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except Exception:
                    continue

                msg = data.get("msg", "")
                msg_lower = msg.lower()
                obj = data.get("object", "")

                if "deleting" in msg_lower and "identical duplicates" in msg_lower:
                    res_idx += 1
                    actual_pruned += 1
                    match = re.search(r"\(md5 ([a-f0-9]+)\)", msg_lower)
                    md5_str = match.group(1)[:8] if match else "verified"
                    fn = obj or (msg.split(":")[0] if ":" in msg else msg)
                    badge = "[bold red]🗑  PRUNED CLONE       [/]"
                    console.print(f"  [bold green][{res_idx}/{total_ops}][/bold green]  {badge}  [bold white]{fn}[/]  [dim](MD5 {md5_str})[/dim]")
                    if daemon and hasattr(daemon, "parser") and getattr(daemon.parser, "_jsonl_file", None):
                        rec = {"timestamp": datetime.now().isoformat(), "action": "pruned_clone", "file": fn, "md5": md5_str}
                        daemon.parser._jsonl_file.write(json.dumps(rec) + "\n")
                    await asyncio.sleep(0.35)
                elif "renamed from" in msg_lower:
                    res_idx += 1
                    actual_renamed += 1
                    fn = obj or (msg.split(":")[0] if ":" in msg else msg)
                    badge = "[bold cyan]↺   RENAMED VARIANT    [/]"
                    console.print(f"  [bold green][{res_idx}/{total_ops}][/bold green]  {badge}  [bold white]{fn}[/]")
                    if daemon and hasattr(daemon, "parser") and getattr(daemon.parser, "_jsonl_file", None):
                        rec = {"timestamp": datetime.now().isoformat(), "action": "renamed_variant", "file": fn}
                        daemon.parser._jsonl_file.write(json.dumps(rec) + "\n")
                    await asyncio.sleep(0.35)

        await _read_live_stderr()
        await proc_dedupe.wait()

    # 4. Clean Non-Tabled Summary (No header border, no footer border)
    elapsed_total = time.time() - start_time
    m, s = divmod(int(elapsed_total), 60)
    dur_str = f"{m}m {s}s" if m > 0 else f"{elapsed_total:.1f}s"

    console.print()
    console.print(f"  [bold white]• Target Remote:[/]   [cyan]{target}[/]")
    console.print(f"  [bold white]• Execution Mode:[/]  {header_mode}")
    console.print(f"  [bold white]• Strategy Mode:[/]   [yellow]{mode}[/]")
    console.print(f"  [bold white]• Duplicates:[/]      [yellow]{total_dupes} sets[/yellow] [dim]({clones_count} identical clones, {variants_count} differing variants)[/dim]")
    if dry_run:
        console.print(f"  [bold white]• Simulated:[/]       [green]{clones_count} would prune[/green] • [cyan]{variants_count} would rename[/cyan]")
    else:
        console.print(f"  [bold white]• Resolved:[/]        [green]{clones_count} clones purged[/green] • [cyan]{variants_count} variants renamed[/cyan]")
    console.print(f"  [bold white]• Duration:[/]        [white]{dur_str}[/]")
    console.print()

# ---------------------------------------------------------------------------
# Global State & Graceful Shutdown
# ---------------------------------------------------------------------------
_active_daemon: Optional[AsyncRcloneDaemon] = None

def _shutdown_handler(signum, frame):
    global _active_daemon
    sys.stderr.write("\n \033[93m[!]\033[0m  Interrupted. Cleaning up...\n")
    sys.stderr.flush()
    if _active_daemon:
        _active_daemon.stop_sync()
    sys.exit(130)

# ---------------------------------------------------------------------------
# Final Findings Display
# ---------------------------------------------------------------------------
async def display_final_findings(api: AsyncRcloneAPI, step_info: Optional[Tuple[int, int]] = None):
    from rich.progress import Progress, SpinnerColumn, TextColumn
    from rich.table import Table

    remotes = config.remotes_to_scan
    
    console.print()
    print_step_success("[bold cyan]Folder Size Calculations[/]", step_info)

    tasks_to_run = []
    folder_lists = await asyncio.gather(*(api.get_all_folders(r) for r in remotes))
    for remote, folders in zip(remotes, folder_lists):
        for folder in folders:
            if remote == "GDrive_Naachhoooooo:" and folder == "RClone - Git Version":
                continue
            tasks_to_run.append((remote, folder))

    results = []
    
    # We use asyncio.gather to perform fully parallel asynchronous queries
    with Progress(
        SpinnerColumn(),
        TextColumn("[cyan]Calculating sizes for {task.total} folders..."),
        console=console
    ) as p:
        task_id = p.add_task("sizes", total=len(tasks_to_run))
        
        # Create asynchronous tasks
        coroutines = [api.get_folder_stats(r, f, quiet=True) for r, f in tasks_to_run]
        
        # Await all size calculations concurrently
        for coro in asyncio.as_completed(coroutines):
            r, f, raw_bytes, count = await coro
            results.append((r, f, raw_bytes, count))
            p.advance(task_id)

    def get_sort_weight(folder_name: str) -> int:
        import re
        if folder_name == "RClone - Active": return 1
        elif folder_name == "RClone - Git Version": return 2
        elif folder_name.startswith("RClone - Live Version"): return 3
        elif folder_name.startswith("RClone - Base Version"): return 99
        # Dynamic: sort Checkpoint N folders in ascending order (10 + N)
        m = re.match(r"RClone - Checkpoint (\d+)", folder_name)
        if m:
            return 10 + int(m.group(1))
        return 100

    def get_version_tag(folder_name: str) -> str:
        if folder_name == "RClone - Active":
            return "[bold cyan]ACTIVE[/bold cyan]"
        elif folder_name == "RClone - Git Version":
            return "[bold blue]BRIDGE[/bold blue]"
        elif folder_name.startswith("RClone - Live Version"):
            return "[bold green]LIVE[/bold green]"
        elif folder_name.startswith("RClone - Checkpoint"):
            return "[bold yellow]SNAPSHOT[/bold yellow]"
        elif folder_name.startswith("RClone - Base Version"):
            return "[dim white]BASELINE[/dim white]"
        return "[dim]OTHER[/dim]"

    results.sort(key=lambda x: (get_sort_weight(x[1]), x[1], x[0]))

    table = Table(show_header=True, header_style="bold cyan")
    table.add_column("Version", justify="center")
    table.add_column("Folder Name")
    table.add_column("Size", justify="right", style="green")
    table.add_column("Items", justify="right", style="yellow")

    for _r, f, raw_bytes, count in results:
        gb_display = raw_bytes / (1024 ** 3)
        size_str = f"{gb_display:.3f} GiB ({raw_bytes:,} Bytes)"
        tag = get_version_tag(f)
        table.add_row(tag, f, size_str, f"{count:,}")

    console.print(table)


# ---------------------------------------------------------------------------
# Typer Application & Main Async Flow
# ---------------------------------------------------------------------------
app = typer.Typer(
    rich_markup_mode="rich",
    help="[bold cyan]Pixels Replication Engine[/bold cyan]"
)

async def async_main(
    apply: bool, 
    full_sync: bool, 
    local_sync: bool, 
    reverse: bool,
    report: Optional[List[str]],
    checkpoint: bool = False,
    bwlimit: Optional[str] = None,
    tps_limit: Optional[float] = None,
    fast: bool = False,
    dedupe: bool = False,
    target: Optional[str] = None,
    dedupe_mode: DedupeMode = DedupeMode.rename
) -> None:
    global _active_daemon

    dry_run = not apply
    logger.debug(f"Starting Pixels Replication Engine | Dry Run: {dry_run}")

    tasks = []
    if dedupe:
        target_label = target if target else ", ".join(config.remotes_to_scan)
        mode_label = dedupe_mode.value if isinstance(dedupe_mode, DedupeMode) else str(dedupe_mode)
        tasks.append(("Google Drive Deduplication", f"Resolve duplicate names using {mode_label} mode on {target_label}"))
    if local_sync:
        if reverse:
            tasks.append(("Reverse Local Sync", f"Cloud-to-local sync: {config.local_sync_dst} -> {config.local_sync_src}"))
        else:
            tasks.append(("Local Sync", f"Local-to-cloud sync: {config.local_sync_src} -> {config.local_sync_dst}"))
    if full_sync:
        tasks.append(("Synchronize Remote: Ajubmx101", f"Cross-configuration sync to {config.sync1_dst.split(':')[-1]}"))
        tasks.append(("Synchronize Remote: Naachhoooooo", f"Cross-configuration sync to {config.sync2_dst_prefix}"))
        tasks.append(("Live Version Finding and Folder Naming Process", "Analyze remote contents and apply naming conventions"))
        tasks.append(("Folder Size Calculations", "Calculate exact sizes for specific remote directories"))
        tasks.append(("Remote Size Calculations", "Calculate combined total storage usage across all remotes"))
    if checkpoint:
        tasks.append(("Create Checkpoint", f"Versioned checkpoint from {config.checkpoint_remote}{config.sync2_dst_prefix}"))

    total_steps = len(tasks)
        
    tracker = StepTracker(total_steps)

    header_mode = "[bold red]DRY RUN[/bold red]" if dry_run else "[bold green]LIVE APPLY[/bold green]"
    console.print(f"\n[bold cyan]Pixels Replication Engine - {header_mode}[/bold cyan]\n")
    
    if tasks:
        for i, (title, subtext) in enumerate(tasks, 1):
            console.print(f"  [bold cyan][{i}][/bold cyan] [bold white]{title}[/bold white]")
            console.print(f"      [dim]└─ {subtext}[/dim]")

    if dedupe:
        op_tag = "dedupe"
    elif local_sync:
        dir_tag = "pull" if reverse else "push"
        op_tag = f"local_sync_{dir_tag}"
    elif full_sync:
        op_tag = "full_sync"
    elif checkpoint:
        op_tag = "checkpoint"
    elif report is not None:
        op_tag = "report"
    else:
        op_tag = "general"

    # Only create/persist a log file when applying real changes (NO log file for dry runs!)
    log_enabled = apply

    daemon = AsyncRcloneDaemon(session_tag=op_tag, enabled=log_enabled)
    _active_daemon = daemon
    await daemon.start()
    
    api = AsyncRcloneAPI(daemon)
    engine = SyncEngine(daemon)
    
    if bwlimit:
        logger.debug(f"Applying runtime bandwidth limit: {bwlimit}")
        try:
            await daemon.client.post(f"{daemon.base_url}/core/bwlimit", json={"rate": bwlimit})
        except Exception as e:
            logger.warning(f"Failed to set bwlimit: {e}")

    start_time = time.time()
    dst2: Optional[str] = None
    logger.info(
        f"Session started: mode={op_tag} dry_run={dry_run}",
        extra={"session_overview": {
            "event": "session_start",
            "mode": op_tag,
            "dry_run": dry_run,
            "fast": fast,
            "reverse": reverse,
            "target": target,
        }},
    )

    try:
        if dedupe:
            step_dedupe = tracker.next()
            mode_str = dedupe_mode.value if isinstance(dedupe_mode, DedupeMode) else str(dedupe_mode)
            targets = [target] if target else config.remotes_to_scan

            for tgt in targets:
                await execute_dedupe_workflow(tgt, mode_str, dry_run, daemon=daemon)

            print_step_success("[bold green]\\[SUCCESS][/] Deduplication finalized.", step_info=step_dedupe)

        if local_sync:
            if reverse:
                await engine.execute_sync(config.local_sync_dst, config.local_sync_src, "Reverse Local Sync (Cloud -> Local)", dry_run, step_info=tracker.next(), is_local=True, tps_limit=tps_limit, fast=fast)
            else:
                await engine.execute_sync(config.local_sync_src, config.local_sync_dst, "Local Sync to Ajubmx101", dry_run, step_info=tracker.next(), is_local=True, tps_limit=tps_limit, fast=fast)

        if full_sync:
            await engine.execute_sync(config.sync1_src, config.sync1_dst, "Syncing Ajubmx101", dry_run, step_info=tracker.next(), tps_limit=tps_limit, fast=fast)
            
            dynamic_dst_folder = await api.get_dynamic_folder(config.sync2_remote, config.sync2_dst_prefix)
            src2 = f"{config.sync2_remote}{config.sync2_src_dir}"
            dst2 = f"{config.sync2_remote}{dynamic_dst_folder}"

            await engine.execute_sync(src2, dst2, "Syncing Naachhoooooo", dry_run, step_info=tracker.next(), tps_limit=tps_limit, fast=fast)

            step3_info = tracker.next()
            console.print(f"\n[bold cyan]\\[START] Live Version Finding and Folder Naming Process:[/]")
            console.print(f"  [yellow]-> Found Folder:[/] [bold green]{dynamic_dst_folder}[/]")

            _r, _f, raw_bytes, item_count = await api.get_folder_stats(config.sync2_remote, dynamic_dst_folder)
            await api.rename_folder(config.sync2_remote, dynamic_dst_folder, config.sync2_dst_prefix, raw_bytes, item_count, dry_run, step_info=step3_info)

        if checkpoint:
            step_ckpt = tracker.next()
            console.print(f"\n[bold cyan]\\[START] Creating Checkpoint:[/]")

            # Locate the current live version folder (the source)
            live_folder = await api.get_dynamic_folder(config.checkpoint_remote, config.sync2_dst_prefix)
            ckpt_src = f"{config.checkpoint_remote}{live_folder}"

            # Auto-determine checkpoint number
            ckpt_num = await api.get_next_checkpoint_number(config.checkpoint_remote, config.checkpoint_prefix)

            # Read live version stats to embed in the checkpoint name
            _r, _f, ckpt_bytes, ckpt_count = await api.get_folder_stats(config.checkpoint_remote, live_folder)
            ckpt_gb = ckpt_bytes / (1024 ** 3)
            ckpt_dst_name = f"{config.checkpoint_prefix} {ckpt_num} - Preserved - {ckpt_gb:.3f} GB - {ckpt_count} Items"
            ckpt_dst = f"{config.checkpoint_remote}{ckpt_dst_name}"

            console.print(f"  [yellow]-> Source:[/] [bold green]{ckpt_src}[/]")
            console.print(f"  [yellow]-> Checkpoint:[/] [bold magenta]{ckpt_dst_name}[/]")

            if dry_run:
                console.print(f"  [bold yellow]\\[DRY RUN][/] Would copy to: [dim]{ckpt_dst}[/dim]")
                print_step_success("[bold yellow]\\[DRY RUN][/] Checkpoint skipped", step_info=step_ckpt)
            else:
                await engine.execute_sync(
                    ckpt_src, ckpt_dst,
                    f"Checkpoint {ckpt_num}",
                    dry_run=False,
                    step_info=step_ckpt,
                    copy_only=True,
                    tps_limit=tps_limit,
                    fast=fast
                )

        total_time = time.time() - start_time
        if total_steps > 0:
            logger.debug(f"All primary operations complete in {total_time:.1f}s")
            console.print(f"\n[bold green]\\[SUCCESS][/] Primary operations finalized in {timedelta(seconds=int(total_time))}")

        if full_sync or checkpoint:
            await display_final_findings(api, step_info=tracker.next())

        if report is not None:
            console.print("\n[bold cyan]Tree Report Generation[/]")
            targets: List[str] = []
            
            if len(report) == 1 and report[0].lower() == "all":
                for remote in config.remotes_to_scan:
                    for folder in await api.get_all_folders(remote):
                        path = f"{remote}{folder}"
                        if path == f"{config.sync2_remote}RClone - Git Version":
                            continue
                        targets.append(path)
            elif len(report) > 0:
                targets = report
            else:
                targets = [config.sync1_dst]
                if dst2 is not None:
                    targets.append(dst2)

            async def run_report(target: str) -> None:
                clean_remote = target.split(":")[0].replace(":", "") if ":" in target else "Local"
                folder_name = target.split(":")[-1].split("/")[-1].strip() or "Root_Report"
                output_file = f"{clean_remote}_{folder_name}.txt"
                console.print(f"[dim]Spawning rclone_tree_report.py for:[/] {target}")

                if dry_run:
                    console.print(f"[bold yellow]\\[DRY RUN] Would generate report:[/] {output_file}")
                    return

                report_script = Path(__file__).parent.parent / "rclone_tree_report.py"
                if not report_script.exists():
                    console.print(f"[bold yellow][WARN] Report script not found:[/] {report_script}")
                    return

                try:
                    proc = await asyncio.create_subprocess_exec(
                        sys.executable, str(report_script), target, "--output", output_file
                    )
                    await proc.wait()
                    if proc.returncode == 0:
                        console.print(f"[bold green]\\[SUCCESS] Report saved:[/] {output_file}")
                    else:
                        console.print(f"[bold red][ERROR] Report failed for {target}[/]")
                except Exception as e:
                    console.print(f"[bold red][ERROR] Failed to generate report for {target}: {e}[/]")

            if targets:
                await asyncio.gather(*(run_report(t) for t in targets))
                
        if full_sync:
            print_step_success("\n[bold cyan]Remote Size Calculations[/]", step_info=tracker.next())
            from utils import format_bytes
            
            total_bytes = 0
            total_count = 0
            
            from rich.progress import Progress, SpinnerColumn, TextColumn
            
            for target_remote in ["GDrive_Ajubmx101:", "GDrive_Naachhoooooo:"]:
                if not dry_run:
                    try:
                        with Progress(SpinnerColumn(), TextColumn(f"[dim]Calculating size for {target_remote}...[/]"), console=console, transient=True) as progress:
                            progress.add_task("calc", total=None)
                            proc = await asyncio.create_subprocess_exec(
                                "rclone", "size", target_remote, "--json",
                                stdout=asyncio.subprocess.PIPE,
                                stderr=asyncio.subprocess.PIPE
                            )
                            stdout, stderr = await proc.communicate()
                            
                        if proc.returncode == 0:
                            data = json.loads(stdout.decode('utf-8'))
                            bytes_val = data.get("bytes", 0)
                            total_bytes += bytes_val
                            total_count += data.get("count", 0)
                            
                            formatted_size = format_bytes(bytes_val)
                            console.print(f"[bold green]Size for {target_remote}[/] {formatted_size} ({bytes_val:,} Bytes) - {data.get('count', 0):,} items")
                        else:
                            console.print(f"[bold red]Failed to calculate size for {target_remote}:[/] {stderr.decode('utf-8').strip()}")
                    except Exception as e:
                        console.print(f"[bold red]Error calculating size for {target_remote}: {e}[/]")
                else:
                    console.print(f"[bold yellow][DRY RUN] Would calculate size for {target_remote}[/]")
                    
            if not dry_run:
                console.print(f"\n[bold yellow]Total Storage Usage[/]")
                console.print(f"[bold white]Combined Size:[/] [bold green]{format_bytes(total_bytes)} ({total_bytes:,} Bytes)[/]")
                console.print(f"[bold white]Total Items:[/] [bold cyan]{total_count:,}[/]\n")

    finally:
        if daemon and hasattr(daemon, "parser") and daemon.parser.session_duplicates:
            dupes = daemon.parser.session_duplicates
            dupe_lines = [
                f"[bold red]•[/] [yellow]{d['item']}[/] [dim]({d['where']} in {d['stage']})[/dim]"
                for d in dupes[:10]
            ]
            if len(dupes) > 10:
                dupe_lines.append(f"[dim]... and {len(dupes) - 10} more duplicate objects.[/dim]")
            dupe_lines.append("\n[bold yellow]Remediation:[/] Run [cyan]rclone dedupe --dedupe-mode rename \"<remote>:<folder>\"[/cyan] to resolve.")
            console.print()
            console.print(Panel("\n".join(dupe_lines), title=f"[bold red]⚠️  {len(dupes)} Duplicate Object(s) Ignored on Google Drive[/bold red]", border_style="red"))

        if daemon and hasattr(daemon, "parser") and getattr(daemon.parser, "jsonl_path", None):
            console.print(f"\n[dim]Session audit file saved to log:[/] [cyan]{daemon.parser.jsonl_path.name}[/]")
        audit_name = daemon.parser.jsonl_path.name if (daemon and hasattr(daemon, "parser") and getattr(daemon.parser, "jsonl_path", None)) else None
        actions_summary = dict(daemon.parser.session_actions) if (daemon and hasattr(daemon, "parser")) else {}
        dupes_count = len(daemon.parser.session_duplicates) if (daemon and hasattr(daemon, "parser")) else 0
        logger.info(
            f"Session finished: mode={op_tag}",
            extra={"session_overview": {
                "event": "session_end",
                "mode": op_tag,
                "dry_run": dry_run,
                "duration_s": round(time.time() - start_time, 1),
                "actions": actions_summary,
                "duplicates": dupes_count,
                "audit_log": audit_name,
            }},
        )
        await daemon.stop()
        logger.debug("Pixels Replication Engine shutdown cleanly.")


@app.command()
def run(
    target: Annotated[Optional[str], typer.Argument(help="Optional remote or folder path target for deduplication or focused tasks")] = None,
    apply: Annotated[bool, typer.Option("--apply", help="Apply changes [red](disables dry-run)[/red]")] = False,
    full_sync: Annotated[bool, typer.Option("--full-sync", help="Run full cross-configuration cloud sync")] = False,
    local_sync: Annotated[bool, typer.Option("--local-sync", help="Run local-to-cloud synchronization")] = False,
    reverse: Annotated[bool, typer.Option("--reverse", help="Reverse local sync direction (Cloud -> Local)")] = False,
    checkpoint: Annotated[bool, typer.Option("--checkpoint", help="Create a versioned preserved copy of the current Live Version")] = False,
    report: Annotated[Optional[List[str]], typer.Option("--report", help="Generate tree reports for remotes")] = None,
    bwlimit: Annotated[Optional[str], typer.Option("--bwlimit", help="Apply bandwidth limit (e.g., 10M, 1G)")] = None,
    tps_limit: Annotated[Optional[float], typer.Option("--tps-limit", help="Limit HTTP transactions per second")] = None,
    verbose: Annotated[bool, typer.Option("--verbose", "-v", help="Enable DEBUG level logging")] = False,
    fast: Annotated[bool, typer.Option("--fast", help="Skip verification step for faster execution")] = False,
    dedupe: Annotated[bool, typer.Option("--dedupe", help="Run deduplication (defaults to --dedupe-mode rename)")] = False,
    dedupe_mode: Annotated[DedupeMode, typer.Option("--dedupe-mode", help="Dedupe strategy: rename (default & safest), skip, first, newest, oldest, largest, smallest, list, interactive")] = DedupeMode.rename
):
    """
    [bold green]Pixel Replicator Engine[/bold green]
    
    Perfect byte-by-byte synchronization across Google Drive remotes.
    """
    setup_logging()
    if verbose:
        logger.setLevel(logging.DEBUG)
        logger.debug("Verbose logging enabled.")

    # Auto-enable dedupe if user explicitly called --dedupe, specified a target, or passed a custom --dedupe-mode
    if dedupe or target or dedupe_mode != DedupeMode.rename:
        dedupe = True

    if not full_sync and not local_sync and not checkpoint and report is None and not dedupe:
        console.print("[bold yellow]No action specified. Use --help for usage details.[/bold yellow]")
        raise typer.Exit(code=1)

    try:
        asyncio.run(async_main(apply, full_sync, local_sync, reverse, report, checkpoint, bwlimit, tps_limit, fast, dedupe, target, dedupe_mode))
    except SyncError as e:
        console.print(f"\n[bold red][FATAL][/] {e}")
        logger.critical(f"SyncError: {e}")
        sys.exit(1)


if __name__ == "__main__":
    if not shutil.which(RCLONE_BIN):
        console.print(f"[bold red]Error:[/] {RCLONE_BIN} not found in PATH.")
        sys.exit(1)

    signal.signal(signal.SIGINT, _shutdown_handler)
    signal.signal(signal.SIGTERM, _shutdown_handler)
    
    def _atexit_cleanup():
        if _active_daemon:
            _active_daemon.stop_sync()
        stop_logging()
    atexit.register(_atexit_cleanup)
    
    app()
