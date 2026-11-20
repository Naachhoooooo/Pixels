#!/usr/bin/env python3
"""
Pixels Replication Engine - Synthetic Duplicate Generator for Sandbox Testing

Safely creates synthetic duplicate test files on Google Drive strictly inside:
    _dedupe_test/
to test and validate deduplication dry-run simulation and live execution.
"""

import json
import subprocess
import sys
import urllib.parse
import urllib.request
from typing import Optional

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

console = Console()

REMOTE_NAME = "GDrive_Naachhoooooo"
CHECKPOINT_FOLDER = "RClone - Checkpoint 4 - Preserved - 268.104 GB - 35798 Items"
SANDBOX_FOLDER = f"{CHECKPOINT_FOLDER}/_dedupe_test"


def get_drive_access_token() -> str:
    """Extract and validate OAuth Bearer token from Rclone config."""
    proc = subprocess.run(["rclone", "config", "dump"], capture_output=True, text=True, check=True)
    cfg = json.loads(proc.stdout)
    if REMOTE_NAME not in cfg:
        raise RuntimeError(f"Remote '{REMOTE_NAME}' not found in rclone configuration.")
    
    remote_cfg = cfg[REMOTE_NAME]
    token_info = json.loads(remote_cfg["token"])
    access_token = token_info.get("access_token")

    # Test token validity
    headers = {"Authorization": f"Bearer {access_token}"}
    req = urllib.request.Request("https://www.googleapis.com/drive/v3/about?fields=user", headers=headers)
    try:
        with urllib.request.urlopen(req) as resp:
            return access_token
    except urllib.error.HTTPError:
        # Token expired; refresh using refresh_token
        refresh_data = urllib.parse.urlencode({
            "client_id": remote_cfg["client_id"],
            "client_secret": remote_cfg["client_secret"],
            "refresh_token": token_info["refresh_token"],
            "grant_type": "refresh_token"
        }).encode("utf-8")
        refresh_req = urllib.request.Request("https://oauth2.googleapis.com/token", data=refresh_data)
        with urllib.request.urlopen(refresh_req) as resp:
            new_token = json.loads(resp.read().decode())
            return new_token["access_token"]


def get_or_create_sandbox_folder(access_token: str) -> str:
    """Finds or creates the _dedupe_test directory inside the target Checkpoint."""
    # 1. Use rclone to ensure directory exists on Drive
    full_remote_path = f"{REMOTE_NAME}:{SANDBOX_FOLDER}"
    subprocess.run(["rclone", "mkdir", full_remote_path], check=True, capture_output=True)

    # 2. Get folder ID via rclone lsjson
    parent_remote = f"{REMOTE_NAME}:{CHECKPOINT_FOLDER}"
    proc = subprocess.run(["rclone", "lsjson", "--dirs-only", parent_remote], capture_output=True, text=True, check=True)
    dirs = json.loads(proc.stdout)
    for d in dirs:
        if d.get("Name") == "_dedupe_test":
            return d["ID"]
    
    raise RuntimeError(f"Could not resolve folder ID for {full_remote_path}")


def upload_drive_file(access_token: str, parent_id: str, name: str, content: str) -> dict:
    """Uploads a file directly via Google Drive API multipart upload, bypassing rclone client checks."""
    boundary = "-------314159265358979323846"
    delimiter = f"\r\n--{boundary}\r\n"
    close_delim = f"\r\n--{boundary}--\r\n"

    metadata = json.dumps({"name": name, "parents": [parent_id]})
    body = (
        f"{delimiter}Content-Type: application/json; charset=UTF-8\r\n\r\n"
        f"{metadata}"
        f"{delimiter}Content-Type: text/plain\r\n\r\n"
        f"{content}"
        f"{close_delim}"
    ).encode("utf-8")

    req = urllib.request.Request(
        "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart",
        data=body,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": f"multipart/related; boundary={boundary}",
            "Content-Length": str(len(body))
        }
    )
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode())


def copy_drive_file(access_token: str, file_id: str, target_name: str) -> dict:
    """Creates an identical clone object using Google Drive API copy endpoint."""
    body = json.dumps({"name": target_name}).encode("utf-8")
    req = urllib.request.Request(
        f"https://www.googleapis.com/drive/v3/files/{file_id}/copy",
        data=body,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json"
        }
    )
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode())


def main():
    console.print(Panel(
        f"[bold cyan]Synthetic Duplicate Generator[/bold cyan]\n"
        f"[dim]Target: {REMOTE_NAME}:{SANDBOX_FOLDER}[/dim]",
        border_style="cyan"
    ))

    with console.status("[yellow]Authenticating with Google Drive API...[/yellow]"):
        token = get_drive_access_token()
        parent_id = get_or_create_sandbox_folder(token)

    table = Table(title="Generated Sandbox Duplicates", border_style="green")
    table.add_column("Type", style="bold white")
    table.add_column("File Name", style="cyan")
    table.add_column("File ID", style="dim")
    table.add_column("Behavior Tested")

    with console.status("[yellow]Creating synthetic duplicates...[/yellow]"):
        # 1. Identical Clones (Exact same MD5)
        base_clone = upload_drive_file(token, parent_id, "clone_test.txt", "Identical memory payload 1234567890.")
        cloned_copy = copy_drive_file(token, base_clone["id"], "clone_test.txt")
        table.add_row("Identical Clone A", "clone_test.txt", base_clone["id"][:16] + "...", "[green]Will be pruned (Identical MD5)[/green]")
        table.add_row("Identical Clone B", "clone_test.txt", cloned_copy["id"][:16] + "...", "[green]Kept as primary[/green]")

        base_clone2 = upload_drive_file(token, parent_id, "test_file.txt", "Secondary memory clone payload 987654321.")
        cloned_copy2 = copy_drive_file(token, base_clone2["id"], "test_file.txt")
        table.add_row("Identical Clone A", "test_file.txt", base_clone2["id"][:16] + "...", "[green]Will be pruned (Identical MD5)[/green]")
        table.add_row("Identical Clone B", "test_file.txt", cloned_copy2["id"][:16] + "...", "[green]Kept as primary[/green]")

        # 2. Differing Variants (Different Content/MD5)
        v1 = upload_drive_file(token, parent_id, "variant_test.txt", "Alpha variant with high-res payload.")
        v2 = upload_drive_file(token, parent_id, "variant_test.txt", "Beta variant with different content hash.")
        table.add_row("Differing Variant 1", "variant_test.txt", v1["id"][:16] + "...", "[yellow]Will be renamed to -1 suffix[/yellow]")
        table.add_row("Differing Variant 2", "variant_test.txt", v2["id"][:16] + "...", "[yellow]Kept or renamed[/yellow]")

        vc1 = upload_drive_file(token, parent_id, "variant_conflict.txt", "Conflict version 1 with detailed metadata.")
        vc2 = upload_drive_file(token, parent_id, "variant_conflict.txt", "Conflict version 2 with alternate description.")
        table.add_row("Differing Variant 1", "variant_conflict.txt", vc1["id"][:16] + "...", "[yellow]Will be renamed to -1 suffix[/yellow]")
        table.add_row("Differing Variant 2", "variant_conflict.txt", vc2["id"][:16] + "...", "[yellow]Kept or renamed[/yellow]")

    console.print()
    console.print(table)
    console.print()
    console.print(f"[bold green]✔ Ready to test![/bold green] Run the replication engine dry-run:")
    console.print(f'[bold white]python replicator/run.py --dedupe "{REMOTE_NAME}:{SANDBOX_FOLDER}"[/bold white]\n')


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        console.print(f"[bold red]Error:[/] {e}")
        sys.exit(1)

