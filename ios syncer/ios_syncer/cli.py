"""
Command-line interface for iOS Syncer powered by Typer and Rich.
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path
from typing import Optional

# Reconfigure stdout/stderr on Windows to prevent cp1252 UnicodeEncodeError
if sys.platform == "win32":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import typer
from rich.console import Console
from rich.panel import Panel
from rich.progress import (
    BarColumn,
    DownloadColumn,
    Progress,
    TextColumn,
    TimeRemainingColumn,
    TransferSpeedColumn,
)
from rich.table import Table

from ios_syncer.config import SyncConfig
from ios_syncer.engine import SyncCoordinator
from ios_syncer.livephoto.bundle import LivePhotoBundle, SingleMediaUnit
from ios_syncer.transport.device import DeviceManager, LockState

app = typer.Typer(
    name="ios-syncer",
    help="Secure, read-only iOS-to-Windows media sync engine with Live Photo UUID pairing.",
    add_completion=False,
)
console = Console()

# Configure logging to console
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


@app.command()
def devices(
    transport: str = typer.Option("auto", "--transport", "-t", help="Transport filter: 'auto', 'usb', or 'wifi'"),
) -> None:
    """Lists connected iOS devices and their lockdown/trust status."""
    manager = DeviceManager()
    from ios_syncer.transport.device import TransportType

    pref_trans = None
    if transport.lower() == "usb":
        pref_trans = TransportType.USB
    elif transport.lower() == "wifi":
        pref_trans = TransportType.WIFI

    async def _run():
        with console.status("[bold green]Probing usbmuxd and Wi-Fi endpoints..."):
            devs = await manager.list_devices(preferred_transport=pref_trans)

        if not devs:
            console.print("[yellow]No iOS devices detected. Connect via USB or ensure local Wi-Fi pairing.[/yellow]")
            return

        table = Table(title="Connected iOS Devices")
        table.add_column("Device Name", style="cyan bold")
        table.add_column("Model", style="white")
        table.add_column("iOS Version", style="white")
        table.add_column("Transport", style="magenta")
        table.add_column("Status", style="bold")
        table.add_column("UDID", style="dim")

        for d in devs:
            if d.lock_state == LockState.UNLOCKED:
                status = "[green]Ready (Unlocked)[/green]"
            elif d.lock_state == LockState.PASSCODE_LOCKED:
                status = "[yellow]Locked (Passcode Required)[/yellow]"
            elif d.lock_state == LockState.UNPAIRED:
                status = "[red]Untrusted (Pairing Required)[/red]"
            else:
                status = "[white]Unknown[/white]"

            table.add_row(
                d.name,
                d.product_type,
                d.product_version,
                d.transport.value.upper(),
                status,
                d.udid,
            )

        console.print(table)

    asyncio.run(_run())


@app.command()
def scan(
    udid: Optional[str] = typer.Option(None, "--udid", "-u", help="Specific device UDID"),
    dest: Optional[Path] = typer.Option(None, "--dest", "-d", help="Target Windows destination directory"),
    transport: str = typer.Option("auto", "--transport", "-t", help="Transport mode: 'auto', 'usb', or 'wifi'"),
    strict_uuid: bool = typer.Option(False, "--strict-uuid", help="Enforce remote UUID checks across all assets"),
) -> None:
    """Performs discovery and delta evaluation without transferring files."""
    config = SyncConfig(strict_uuid_mode=strict_uuid, transport_mode=transport.lower())
    if dest:
        config.destination_dir = dest
    coordinator = SyncCoordinator(config=config)

    async def _run():
        with console.status("[bold green]Crawling /DCIM and computing delta signature..."):
            try:
                report = await coordinator.scan(preferred_udid=udid)
            except Exception as exc:
                console.print(f"[red bold]Scan failed:[/red bold] {exc}")
                return

        table = Table(title=f"Scan Report: {report.device.name} ({report.device.udid})")
        table.add_column("Metric", style="cyan")
        table.add_column("Count / Value", style="white bold")

        table.add_row("Total Remote Media Files", str(report.total_remote_items))
        table.add_row("Identified Live Photo Bundles", str(report.live_photo_bundles))
        table.add_row("Standalone Media Items", str(report.standalone_units))
        table.add_row(
            "Pending Transfer (Delta)",
            f"[green]{report.pending_units}[/green] ({round(report.pending_bytes / (1024 * 1024), 2)} MB)",
        )
        table.add_row(
            "Already Synchronized (Skipped)",
            f"[dim]{report.skipped_units}[/dim] ({round(report.skipped_bytes / (1024 * 1024), 2)} MB)",
        )
        table.add_row("Destination Virtual Root", str(config.destination_dir))

        console.print(table)

    asyncio.run(_run())


@app.command()
def sync(
    udid: Optional[str] = typer.Option(None, "--udid", "-u", help="Specific device UDID"),
    dest: Optional[Path] = typer.Option(None, "--dest", "-d", help="Target Windows destination directory"),
    transport: str = typer.Option("auto", "--transport", "-t", help="Transport mode: 'auto', 'usb', or 'wifi'"),
    strict_uuid: bool = typer.Option(False, "--strict-uuid", help="Enforce remote UUID checks across all assets"),
    motion_photo: bool = typer.Option(
        False, "--motion-photo", help="Bind Live Photos into a single Android-compatible Motion Photo file"
    ),
    limit: Optional[int] = typer.Option(None, "--limit", "-l", help="Limit number of units to sync (test batch)"),
) -> None:
    """Runs incremental media synchronization with Live Photo pairing."""
    config = SyncConfig(
        strict_uuid_mode=strict_uuid,
        motion_photo_mode=motion_photo,
        transport_mode=transport.lower(),
    )
    if dest:
        config.destination_dir = dest
    coordinator = SyncCoordinator(config=config)

    async def _run():
        console.print(Panel.fit("[bold blue]iOS Syncer Ingestion Engine[/bold blue]", border_style="blue"))

        progress = Progress(
            TextColumn("[bold blue]{task.fields[filename]}", justify="left"),
            BarColumn(),
            "[progress.percentage]{task.percentage:>3.1f}%",
            "-",
            DownloadColumn(),
            "-",
            TransferSpeedColumn(),
            "-",
            TimeRemainingColumn(),
        )

        overall_task = progress.add_task("Total", total=100, filename="Initializing...")

        def on_unit_start(unit, current_idx, total_count):
            name = (
                f"[LivePhoto] {unit.stem}"
                if isinstance(unit, LivePhotoBundle)
                else unit.item.filename
            )
            progress.update(
                overall_task,
                filename=f"[{current_idx}/{total_count}] {name}",
                completed=int((current_idx - 1) / total_count * 100),
            )

        def on_progress(bytes_read, total_bytes, filename):
            pass

        with progress:
            try:
                summary = await coordinator.sync(
                    preferred_udid=udid,
                    on_progress=on_progress,
                    on_unit_start=on_unit_start,
                    limit=limit,
                )
                progress.update(overall_task, completed=100, filename="Complete")
            except Exception as exc:
                console.print(f"[red bold]Sync failed:[/red bold] {exc}")
                return

        console.print(
            f"\n[green bold]Sync Finished Successfully![/green bold]\n"
            f"  - Units Transferred: [bold]{summary.completed_units}[/bold]\n"
            f"  - Total Volume: [bold]{round(summary.bytes_transferred / (1024 * 1024), 2)} MB[/bold]\n"
            f"  - Failures: [bold]{summary.failed_units}[/bold]\n"
            f"  - Destination: [cyan]{config.destination_dir}[/cyan]"
        )

    asyncio.run(_run())


@app.command()
def status(
    udid: Optional[str] = typer.Option(None, "--udid", "-u", help="Specific device UDID")
) -> None:
    """Displays local SQLite synchronization catalog statistics."""
    config = SyncConfig()
    from ios_syncer.delta.db import SyncDatabase

    db = SyncDatabase(config.catalog_db_path)
    if not udid:
        # Fetch first device in DB
        cursor = db._conn.execute("SELECT udid, device_name, last_sync_timestamp FROM devices LIMIT 1;")
        row = cursor.fetchone()
        if not row:
            console.print("[yellow]Catalog is currently empty. Run 'ios-syncer sync' first.[/yellow]")
            return
        udid = row["udid"]
        dev_name = row["device_name"]
        last_sync = row["last_sync_timestamp"]
    else:
        dev_name = "Specified Device"
        last_sync = "Unknown"

    stats = db.get_sync_stats(udid)
    table = Table(title=f"Catalog Status: {dev_name} ({udid})")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", style="white bold")

    table.add_row("Database File", str(config.catalog_db_path))
    table.add_row("Last Synchronized", str(last_sync))
    table.add_row("Total Cataloged Files", str(stats["total_files"]))
    table.add_row("Completed Files", str(stats["completed_files"]))
    table.add_row("Total Size on Windows", f"{round(stats['total_bytes'] / (1024 * 1024), 2)} MB")

    console.print(table)


# ==============================================================================
# Files App Sub-Commands (HouseArrest / On My iPhone)
# ==============================================================================

files_cli = typer.Typer(
    name="files",
    help="Access and sync documents from the Apple Files app (On My iPhone app containers).",
    no_args_is_help=True,
)


@files_cli.command(name="list")
def files_list(
    udid: Optional[str] = typer.Option(None, "--udid", "-u", help="Specific device UDID"),
    app_filter: Optional[str] = typer.Option(None, "--app", "-a", help="Filter by app name or bundle ID (e.g., 'vlc', 'lens')"),
    transport: str = typer.Option("auto", "--transport", "-t", help="Transport mode: 'auto', 'usb', or 'wifi'"),
) -> None:
    """Lists accessible file-sharing applications and their documents."""
    config = SyncConfig(transport_mode=transport.lower())
    coordinator = SyncCoordinator(config=config)

    async def _run():
        with console.status("[bold green]Discovering file-sharing containers on device..."):
            try:
                device, app_results = await coordinator.list_files_app(
                    preferred_udid=udid, app_filter=app_filter
                )
            except Exception as exc:
                console.print(f"[red bold]Discovery failed:[/red bold] {exc}")
                return

        if not app_results:
            console.print("[yellow]No accessible file-sharing apps found matching filter.[/yellow]")
            return

        table = Table(title=f"Files App Storage: {device.name} ({device.udid})")
        table.add_column("App Name", style="cyan bold")
        table.add_column("Bundle Identifier", style="dim")
        table.add_column("Files", style="white bold")
        table.add_column("Total Size", style="green")

        total_files = 0
        total_size = 0

        for b_id, name, items in app_results:
            app_size = sum(item.size_bytes for item in items)
            total_files += len(items)
            total_size += app_size
            table.add_row(
                name,
                b_id,
                str(len(items)),
                f"{round(app_size / (1024 * 1024), 2)} MB",
            )

        console.print(table)
        console.print(
            f"\n[bold]Total:[/bold] [cyan]{len(app_results)}[/cyan] apps, "
            f"[bold]{total_files}[/bold] documents, "
            f"[green]{round(total_size / (1024 * 1024), 2)} MB[/green]"
        )

        if app_filter and app_results:
            for b_id, name, items in app_results:
                detail_table = Table(title=f"Documents in {name} ({b_id})")
                detail_table.add_column("Filename", style="cyan")
                detail_table.add_column("Folder", style="dim")
                detail_table.add_column("Size", style="green")

                for item in items:
                    detail_table.add_row(
                        item.filename,
                        item.folder.replace("Files/", ""),
                        f"{round(item.size_bytes / (1024 * 1024), 2)} MB",
                    )
                console.print(detail_table)

    asyncio.run(_run())


@files_cli.command(name="sync")
def files_sync(
    udid: Optional[str] = typer.Option(None, "--udid", "-u", help="Specific device UDID"),
    app_filter: Optional[str] = typer.Option(None, "--app", "-a", help="Filter by app name or bundle ID (e.g., 'vlc', 'lens')"),
    dest: Optional[Path] = typer.Option(None, "--dest", "-d", help="Target Windows destination directory"),
    transport: str = typer.Option("auto", "--transport", "-t", help="Transport mode: 'auto', 'usb', or 'wifi'"),
    limit: Optional[int] = typer.Option(None, "--limit", "-l", help="Limit number of documents to sync"),
) -> None:
    """Synchronizes documents from the Apple Files app to Windows."""
    config = SyncConfig(transport_mode=transport.lower())
    if dest:
        config.destination_dir = dest
    coordinator = SyncCoordinator(config=config)

    async def _run():
        console.print(Panel.fit("[bold blue]iOS Syncer Files Transfer[/bold blue]", border_style="blue"))

        progress = Progress(
            TextColumn("[bold blue]{task.fields[filename]}", justify="left"),
            BarColumn(),
            "[progress.percentage]{task.percentage:>3.1f}%",
            "-",
            DownloadColumn(),
            "-",
            TransferSpeedColumn(),
            "-",
            TimeRemainingColumn(),
        )

        overall_task = progress.add_task("Total", total=100, filename="Initializing...")

        def on_file_start(desc, current_idx, total_count):
            progress.update(
                overall_task,
                filename=f"[{current_idx}/{total_count}] {desc}",
                completed=int((current_idx - 1) / total_count * 100),
            )

        with progress:
            try:
                summary = await coordinator.sync_files_app(
                    preferred_udid=udid,
                    app_filter=app_filter,
                    dest_dir=dest,
                    on_file_start=on_file_start,
                    limit=limit,
                )
                progress.update(overall_task, completed=100, filename="Complete")
            except Exception as exc:
                console.print(f"[red bold]Files sync failed:[/red bold] {exc}")
                return

        console.print(
            f"\n[green bold]Files Sync Finished Successfully![/green bold]\n"
            f"  - Documents Transferred: [bold]{summary.completed_units}[/bold]\n"
            f"  - Total Volume: [bold]{round(summary.bytes_transferred / (1024 * 1024), 2)} MB[/bold]\n"
            f"  - Failures: [bold]{summary.failed_units}[/bold]\n"
            f"  - Target Directory: [cyan]{dest or (config.destination_dir / 'Files')}[/cyan]"
        )

    asyncio.run(_run())


app.add_typer(files_cli, name="files")


@app.command()
def daemon(
    interval: int = typer.Option(300, "--interval", "-i", help="Interval between sync checks in seconds"),
    dest: Optional[Path] = typer.Option(None, "--dest", "-d", help="Target Windows destination directory"),
) -> None:
    """Runs iOS Syncer as a continuous background daemon."""
    from ios_syncer.daemon import SyncDaemon

    config = SyncConfig(daemon_interval_seconds=interval)
    if dest:
        config.destination_dir = dest
    coordinator = SyncCoordinator(config=config)
    d = SyncDaemon(coordinator=coordinator, interval_seconds=interval)

    console.print(f"[bold green]Starting iOS Syncer daemon (interval: {interval}s)... Press Ctrl+C to exit.[/bold green]")
    try:
        asyncio.run(d.run())
    except KeyboardInterrupt:
        console.print("[yellow]Daemon shut down by user.[/yellow]")


if __name__ == "__main__":
    app()
