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
try {
    $rawPath = [uri]::UnescapeDataString($Matches[2])
} catch {
    Write-Log "ERROR: Invalid URL encoding: $_"
    exit 1
}

$allowedRoot = [System.IO.Path]::GetFullPath("D:\RClone - Active").TrimEnd('\')

function Resolve-ValidatedPixelsPath([string]$candidate) {
    if ([string]::IsNullOrWhiteSpace($candidate) -or $candidate -match '["\r\n\0]') {
        return $null
    }
    $norm = $candidate.Replace('/', '\').Trim()
    if ($norm -match '^([A-Za-z]:)([^\\].*)$') {
        $norm = $Matches[1] + '\' + $Matches[2]
    }
    try {
        $full = [System.IO.Path]::GetFullPath($norm).TrimEnd('\')
    } catch {
        return $null
    }
    $isRoot = $full.Equals($allowedRoot, [System.StringComparison]::OrdinalIgnoreCase)
    $isChild = $full.StartsWith($allowedRoot + '\', [System.StringComparison]::OrdinalIgnoreCase)
    if (-not ($isRoot -or $isChild)) {
        return $null
    }
    return $full
}

# ── Security constraint ───────────────────────────────────────────────────────
$validatedPaths = @()
if ($action -eq 'folder' -and $rawPath -match '\|') {
    foreach ($part in ($rawPath -split '\|')) {
        $vp = Resolve-ValidatedPixelsPath $part
        if ($null -eq $vp) {
            Write-Log "SECURITY BLOCK: Segment not inside '$allowedRoot': $part"
            exit 2
        }
        $validatedPaths += $vp
    }
    $path = $validatedPaths[0]
} else {
    $path = Resolve-ValidatedPixelsPath $rawPath
    if ($null -eq $path) {
        Write-Log "SECURITY BLOCK: Path not inside '$allowedRoot': $rawPath"
        exit 2
    }
    $validatedPaths = @($path)
}

Write-Log "Action: $action | Path: $path"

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
            if ($validatedPaths.Count -gt 1) {
                $firstFile = $validatedPaths[0]
                $null = Split-Path -LiteralPath $firstFile -Parent
                Start-Process explorer.exe -ArgumentList "/select,`"$firstFile`""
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
            $parent = Split-Path -LiteralPath $path -Parent
            $leaf   = Split-Path -LiteralPath $path -Leaf
            $shell  = New-Object -ComObject Shell.Application
            $folder = $shell.Namespace($parent)
            if ($null -eq $folder) {
                Write-Log "Properties ERROR: Parent folder unavailable ($parent)"
                exit 4
            }
            $item = $folder.ParseName($leaf)
            if ($null -eq $item) {
                Write-Log "Properties ERROR: Item not found ($leaf)"
                exit 4
            }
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
