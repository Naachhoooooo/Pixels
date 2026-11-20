#!/usr/bin/env python3
"""
GDrive Ownership Inspector
-------------------
Enterprise-grade rclone wrapper to hunt down files you don't own.

Usage Examples:
  # Basic scan (shows exposed folders):
  python gdrive_ownership_inspector.py --remote "my_drive:" --email "me@company.com"

  # Scan and show a full hierarchical tree of exposed files:
  python gdrive_ownership_inspector.py --remote "my_drive:" --email "me@company.com" --tree

  # Scan and export results to a CSV file:
  python gdrive_ownership_inspector.py --remote "my_drive:" --email "me@company.com" --export "audit_results.csv"

  # Allow multiple safe emails (comma-separated):
  python gdrive_ownership_inspector.py --remote "my_drive:" --email "me@company.com,admin@company.com"
"""

import csv
import json
import shutil
import subprocess
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Set
from typing_extensions import Annotated
import typer

# ANSI Aesthetics
C = "\033[96m"   # Cyan
G = "\033[92m"   # Green
Y = "\033[93m"   # Yellow
R = "\033[91m"   # Red
W = "\033[97m"   # White
DIM = "\033[2m"  # Dim
RST = "\033[0m"  # Reset

class Spinner:
    """A non-blocking, thread-safe terminal spinner for professional progress tracking."""
    def __init__(self, message: str = "Working..."):
        self.spinner_chars = ['⠋', '⠙', '⠹', '⠸', '⠼', '⠴', '⠦', '⠧', '⠇', '⠏']
        self.delay = 0.1
        self.busy = False
        self.message = message

    def spinner_task(self):
        i = 0
        while self.busy:
            sys.stdout.write(f"\r{C}[{self.spinner_chars[i]}]{RST} {self.message}")
            sys.stdout.flush()
            time.sleep(self.delay)
            i = (i + 1) % len(self.spinner_chars)
            
    def start(self):
        self.busy = True
        threading.Thread(target=self.spinner_task, daemon=True).start()

    def stop(self):
        self.busy = False
        time.sleep(self.delay)
        sys.stdout.write("\r\033[K") # Clear the line
        sys.stdout.flush()

def extract_owner(metadata: Dict[str, Any]) -> str:
    """Extracts the most accurate owner email from rclone metadata."""
    if not metadata: return "Unknown"
    
    # Try direct owner tag
    if owner := metadata.get("owner"):
        if isinstance(owner, dict) and owner.get("emailAddress"):
            return owner["emailAddress"]
        elif isinstance(owner, str):
            return owner

    # Deep dive into permissions JSON
    if perms := metadata.get("permissions"):
        try:
            perm_data = json.loads(perms) if isinstance(perms, str) else perms
            perm_list = perm_data.get("permissions", []) if isinstance(perm_data, dict) else perm_data
            for p in perm_list:
                if isinstance(p, dict) and p.get("role", "").lower() == "owner":
                    return p.get("emailAddress", p.get("displayName", "Unknown"))
        except (json.JSONDecodeError, TypeError):
            pass
            
    return "Unknown"

def run_scan(remote: str) -> List[Dict[str, Any]]:
    """Executes rclone with metadata flags and captures stdout while showing a spinner."""
    if not shutil.which("rclone"):
        print(f"{R}[!] Error: 'rclone' is not installed or not found in system PATH.{RST}")
        print(f"{DIM}Please install rclone from https://rclone.org/downloads/ to use this tool.{RST}")
        sys.exit(1)

    cmd = [
        "rclone", "lsjson", remote,
        "--recursive",
        "--metadata",
        "--drive-metadata-owner", "read",
        "--drive-metadata-permissions", "read",
        "--no-modtime",
        "--fast-list"
    ]
    
    spinner = Spinner(f"Auditing metadata for {Y}{remote}{RST}... This may take a while.")
    spinner.start()
    
    try:
        proc = subprocess.run(cmd, capture_output=True, text=False)
        stdout = proc.stdout.decode("utf-8", errors="replace").strip()
        stderr = proc.stderr.decode("utf-8", errors="replace").strip()
    except Exception as e:
        spinner.stop()
        print(f"{R}[!] Fatal error invoking rclone: {e}{RST}")
        sys.exit(1)
    finally:
        spinner.stop()

    if proc.returncode != 0:
        print(f"{R}[!] Rclone failed with exit code {proc.returncode}.{RST}")
        if stderr:
            print(f"{Y}Rclone Error Output:\n{stderr}{RST}")
        sys.exit(1)

    if not stdout:
        return []

    try:
        return json.loads(stdout)
    except json.JSONDecodeError:
        print(f"{R}[!] Failed to parse rclone output. Ensure you are targeting a valid GDrive remote.{RST}")
        return []

def build_and_print_tree(files_data: List[Dict[str, Any]]):
    """Builds a beautiful CLI file tree highlighting non-owned files."""
    tree = {}
    
    # Build nested dict
    for f in files_data:
        parts = f["path"].split("/")
        current = tree
        for part in parts[:-1]:
            current = current.setdefault(part, {})
        current[parts[-1]] = f

    def print_node(node, prefix=""):
        items = list(node.items())
        for i, (name, content) in enumerate(items):
            is_last = (i == len(items) - 1)
            connector = "└── " if is_last else "├── "
            
            if isinstance(content, dict) and "owner" not in content:
                # It's a folder
                print(f"{prefix}{connector}{C}📁 {name}{RST}")
                print_node(content, prefix + ("    " if is_last else "│   "))
            else:
                # It's a file
                owner = content.get("owner", "Unknown")
                print(f"{prefix}{connector}{W}📄 {name}{RST} {DIM}[Owner: {R}{owner}{DIM}]{RST}")

    print(f"\n{W}TREE VIEW: Exposed Files & Folders{RST}\n")
    print(f"{C}📁 (Root){RST}")
    print_node(tree)

def export_to_csv(rogue_files: List[Dict[str, Any]], filename: str):
    """Exports the list of rogue files to a CSV file."""
    try:
        with open(filename, mode='w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=["name", "path", "owner"])
            writer.writeheader()
            writer.writerows(rogue_files)
        print(f"{G}[✓] Successfully exported {len(rogue_files)} records to {filename}{RST}")
    except Exception as e:
        print(f"{R}[!] Failed to export to CSV: {e}{RST}")

app = typer.Typer(rich_markup_mode="rich", help="[bold yellow]GDrive Ownership Inspector[/bold yellow]")


@app.command()
def main(
    remote: Annotated[str,           typer.Option("--remote", help='Target remote [dim](e.g., "GDrive:RClone")[/dim]')],
    email:  Annotated[str,           typer.Option("--email",  help="Your GDrive email(s) to check against [dim](comma-separated)[/dim]")],
    tree:   Annotated[bool,          typer.Option("--tree",   help="Display full hierarchical file tree")] = False,
    export: Annotated[Optional[str], typer.Option("--export", metavar="FILE", help="Export results to a CSV file")] = None,
):
    """
    [bold yellow]GDrive Ownership Inspector[/bold yellow]

    Find files in your Google Drive that are owned by external identities.
    """

    print(f"\n{C}=== GDrive Ownership Inspector ==={RST}")
    raw_data = run_scan(remote)
    rogue_files = []
    infected_folders: Set[str] = set()
    safe_emails = [e.strip().lower() for e in email.split(',')]
    
    total_files = sum(1 for item in raw_data if not item.get("IsDir"))
    processed = 0

    if total_files > 0:
        print(f"{W}Analyzing {total_files} files for ownership violations...{RST}")
    
    for item in raw_data:
        if item.get("IsDir"): continue
        
        path = item.get("Path", "")
        owner = extract_owner(item.get("Metadata", {}))
        
        # Exact match check
        if owner.lower() not in safe_emails:
            folder = path.rsplit("/", 1)[0] if "/" in path else "(Root)"
            infected_folders.add(folder)
            rogue_files.append({
                "name": item.get("Name", "?"),
                "path": path,
                "owner": owner
            })

        processed += 1
        # Simple progress indicator updates 20 times during the loop or on completion
        if processed % max(1, total_files // 20) == 0 or processed == total_files:
            percent = int((processed / max(1, total_files)) * 100)
            sys.stdout.write(f"\r{DIM}Progress: [{percent:3d}%] {processed}/{total_files} files analyzed...{RST}")
            sys.stdout.flush()

    if total_files > 0:
        print() # New line after progress bar

    if not rogue_files:
        print(f"\n{G}[✓] Clean sweep. All {total_files} files in '{remote}' are owned by safe emails.{RST}\n")
        return

    print(f"\n{Y}[!] Alert: Found {len(rogue_files)} files owned by external identities.{RST}")

    if tree:
        build_and_print_tree(rogue_files)
    else:
        print(f"\n{W}EXPOSED FOLDERS (Default View){RST}")
        print(f"{DIM}Run with --tree to map individual files.{RST}\n")
        for folder in sorted(infected_folders):
            print(f"  {Y}📁 {folder}{RST}")
            
    if export:
        print()
        export_to_csv(rogue_files, export)
        
    print()

if __name__ == "__main__":
    app()