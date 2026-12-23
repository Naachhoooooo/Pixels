#Requires -Version 5.1
# pixels:// custom protocol handler — NO Add-Type, no external DLL.
# Pure PowerShell native commands only. Fast startup, no JIT compile delay.
# Security: Only paths inside "D:\RClone - Active" are permitted.
param([string]$url)

if (-not $url -and $args.Count -gt 0) { $url = $args[0] }

$logPath = Join-Path $PSScriptRoot "pixels_handler.log"
function Write-Log([string]$msg) {
    "[{0}] {1}" -f (Get-Date -Format "HH:mm:ss"), $msg |
        Out-File -FilePath $logPath -Append -Encoding UTF8
}

Write-Log "Started: $url"

# ── Parse URL: pixels://<action>/?<encoded-path> ──────────────────────────────
if ($url -notmatch '^pixels://([^/]+)/\?(.*)$') {
    Write-Log "ERROR: URL did not match expected format: $url"
    exit 1
}

$action = $Matches[1].ToLower()
$path   = [uri]::UnescapeDataString($Matches[2])

# Normalize slashes
$path = $path.Replace('/', '\')

# Fix missing drive backslash  (D:RClone → D:\RClone)
if ($path -match '^([A-Za-z]:)([^\\].*)$') {
    $path = $Matches[1] + '\' + $Matches[2]
}

# Trim trailing backslash
$path = $path.TrimEnd('\')

Write-Log "Action: $action | Path: $path"

# ── Security constraint ───────────────────────────────────────────────────────
if (-not $path.StartsWith("D:\RClone - Active", [System.StringComparison]::OrdinalIgnoreCase)) {
    Write-Log "SECURITY BLOCK: Path not inside 'D:\RClone - Active'"
    exit 2
}

# ── Dispatch — pure PowerShell, zero Add-Type ─────────────────────────────────
switch ($action) {

    'open' {
        # Opens file in its default application, or opens folder in Explorer
        Write-Log "Opening: $path"
        try {
            if (Test-Path -LiteralPath $path -PathType Container) {
                Start-Process explorer.exe -ArgumentList "`"$path`""
            } else {
                Invoke-Item -LiteralPath $path
            }
            Write-Log "Open OK"
        } catch { Write-Log "Open ERROR: $_" }
    }

    'folder' {
        # Highlights file(s) in Explorer. Supports pipe-separated multi-file.
        Write-Log "Explorer select: $path"
        try {
            if ($path -match '\|') {
                # Multiple files: open parent folder of first, select all
                $files  = $path -split '\|'
                $folder = Split-Path $files[0]
                # Open the folder, then select the first file (Windows limitation without COM)
                Start-Process explorer.exe -ArgumentList "/select,`"$($files[0])`""
            } elseif (Test-Path -LiteralPath $path -PathType Container) {
                # It's a directory — open it directly
                Start-Process explorer.exe -ArgumentList "`"$path`""
            } else {
                # Single file — open parent and highlight it
                Start-Process explorer.exe -ArgumentList "/select,`"$path`""
            }
            Write-Log "Explorer OK"
        } catch { Write-Log "Explorer ERROR: $_" }
    }

    'props' {
        # Opens Windows native File Properties dialog via Shell COM.
        # Keep the hidden host alive briefly so Windows does not close the Properties dialog on exit.
        Write-Log "Properties: $path"
        try {
            $shell  = New-Object -ComObject Shell.Application
            $parent = Split-Path -LiteralPath $path -Parent
            $leaf   = Split-Path -LiteralPath $path -Leaf
            $folder = $shell.Namespace($parent)
            $item   = $folder.ParseName($leaf)
            $item.InvokeVerb("properties") 2>$null
            Write-Log "Properties OK"
            Start-Sleep -Seconds 60
        } catch { Write-Log "Properties ERROR: $_" }
    }

    default {
        Write-Log "SECURITY BLOCK: Unknown action '$action'"
        exit 3
    }
}
