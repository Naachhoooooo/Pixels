################################################################################
#  install_pixels_protocol.ps1
#  Registers the  pixels://  custom URI scheme for the current user (HKCU).
#  Run once.  No administrator rights required.
#  If you want system-wide registration (HKLM), run as Administrator.
################################################################################

$handlerScript = Join-Path $PSScriptRoot "pixels_handler.ps1"
$powershell    = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"

# Direct invocation via powershell.exe with Hidden window
$command = "`"$powershell`" -NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$handlerScript`" `"%1`""

Write-Host "Registering pixels:// protocol..."
Write-Host "Handler: $handlerScript"
Write-Host "Command: $command"
Write-Host ""

# ── User-level (HKCU) — no admin required, overrides HKLM ───────────────────
$hkcuRoot = "HKCU:\Software\Classes\pixels"
$hkcuCmd  = "$hkcuRoot\shell\open\command"

New-Item -Path $hkcuRoot    -Force | Out-Null
New-Item -Path "$hkcuRoot\shell"       -Force | Out-Null
New-Item -Path "$hkcuRoot\shell\open"  -Force | Out-Null
New-Item -Path $hkcuCmd     -Force | Out-Null

Set-ItemProperty -Path $hkcuRoot   -Name "(default)"     -Value "URL:Project Pixels Protocol"
Set-ItemProperty -Path $hkcuRoot   -Name "URL Protocol"  -Value ""
Set-ItemProperty -Path $hkcuCmd    -Name "(default)"     -Value $command

Write-Host "[OK] HKCU registration complete (user-level, no admin needed)."

# ── System-level (HKLM) — only succeeds if running as Administrator ───────────
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)

if ($isAdmin) {
    $hklmRoot = "HKLM:\Software\Classes\pixels"
    $hklmCmd  = "$hklmRoot\shell\open\command"
    New-Item -Path $hklmRoot   -Force | Out-Null
    New-Item -Path "$hklmRoot\shell"      -Force | Out-Null
    New-Item -Path "$hklmRoot\shell\open" -Force | Out-Null
    New-Item -Path $hklmCmd    -Force | Out-Null
    Set-ItemProperty -Path $hklmRoot   -Name "(default)"     -Value "URL:Project Pixels Protocol"
    Set-ItemProperty -Path $hklmRoot   -Name "URL Protocol"  -Value ""
    Set-ItemProperty -Path $hklmCmd    -Name "(default)"     -Value $command
    Write-Host "[OK] HKLM registration complete (system-wide, elevated)."
} else {
    Write-Host "[--] Skipped HKLM (not running as Administrator). HKCU override is sufficient."
}

Write-Host ""
Write-Host "Done. The pixels:// protocol is now registered."
Write-Host "You can test it by clicking a link in any report, or running:"
Write-Host "  Start-Process 'pixels://folder/?D%3A%5CRClone%20-%20Active'"
Write-Host ""

# ── Optional: Add Defender exclusion to reduce startup lag ────────────────────
if ($isAdmin) {
    $handlerDir = $PSScriptRoot
    try {
        Add-MpPreference -ExclusionPath $handlerDir -ErrorAction Stop
        Write-Host "[OK] Windows Defender exclusion added for: $handlerDir"
        Write-Host "     This removes the ~1s Defender scan delay on every button click."
    } catch {
        Write-Host "[--] Could not add Defender exclusion: $_"
    }
} else {
    Write-Host "[TIP] To eliminate the ~1 second click delay, run this script as Administrator."
    Write-Host "      It will add a Windows Defender exclusion for the registry folder."
    Write-Host "      Or manually add in: Windows Security > Virus & threat protection >"
    Write-Host "      Manage settings > Add or remove exclusions > Add folder:"
    Write-Host "      $PSScriptRoot"
}
