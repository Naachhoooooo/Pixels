<#
.SYNOPSIS
    Installs or Uninstalls the iOS Syncer Background Daemon as a Windows Scheduled Task.

.DESCRIPTION
    Configures a background task that executes `ios-syncer daemon` on user logon.
    Automatically polls for connected iPhones and synchronizes new media silently.

.EXAMPLE
    .\install_background_service.ps1 -Install
    .\install_background_service.ps1 -Uninstall
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory=$false)]
    [switch]$Install,

    [Parameter(Mandatory=$false)]
    [switch]$Uninstall,

    [Parameter(Mandatory=$false)]
    [int]$IntervalSeconds = 300
)

$TaskName = "iOS-Syncer-Daemon"
$PythonExe = (Get-Command python.exe -ErrorAction SilentlyContinue).Source

if (-not $PythonExe) {
    Write-Error "Python was not found in PATH. Please ensure Python 3.10+ is installed."
    exit 1
}

if ($Uninstall) {
    $existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($existing) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Host "SUCCESS: Unregistered Scheduled Task '$TaskName'." -ForegroundColor Green
    } else {
        Write-Host "Task '$TaskName' is not registered." -ForegroundColor Yellow
    }
    exit 0
}

# Default action is Install
Write-Host "Configuring Windows Scheduled Task: $TaskName..." -ForegroundColor Cyan

$Action = New-ScheduledTaskAction `
    -Execute $PythonExe `
    -Argument "-m ios_syncer.cli daemon --interval $IntervalSeconds" `
    -WorkingDirectory "$PSScriptRoot"

$Trigger = New-ScheduledTaskTrigger -AtLogOn

$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Days 365) `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1)

# Register or overwrite task
Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Description "Automated background sync daemon for iOS Syncer (polling every $IntervalSeconds seconds)." `
    -Force | Out-Null

Write-Host "SUCCESS: Registered Windows Scheduled Task '$TaskName'!" -ForegroundColor Green
Write-Host "  - Trigger: At User Logon"
Write-Host "  - Interval: $IntervalSeconds seconds"
Write-Host "  - Command: $PythonExe -m ios_syncer.cli daemon --interval $IntervalSeconds"
Write-Host "  - To start now: Start-ScheduledTask -TaskName '$TaskName'"
Write-Host "  - To remove: .\install_background_service.ps1 -Uninstall"
