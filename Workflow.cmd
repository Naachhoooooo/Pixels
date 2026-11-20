@echo off
set "PIXELS_DIR=%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command "$s=[System.IO.File]::ReadAllText('%~f0'); Invoke-Expression ($s.Substring($s.LastIndexOf('###POWERSHELL###')+16))"
exit /b

###POWERSHELL###
$root = $env:PIXELS_DIR.TrimEnd([char]92)
$engineDir = Join-Path $root "engine"
$replicatorDir = Join-Path $root "replicator"
$downloadsDir = if (Test-Path "$env:USERPROFILE\Downloads") { "$env:USERPROFILE\Downloads" } else { Split-Path $root -Parent }

$ws = New-Object -ComObject WScript.Shell

# 1. Open new Windows Terminal window with Tab 1: Engine
Start-Process wt.exe -ArgumentList @("-w", "new", "--title", "Engine", "-d", $engineDir, "powershell.exe", "-NoExit")

# Wait for Tab 1 to initialize and take focus, then send command
Start-Sleep -Milliseconds 800
$ws.SendKeys("python run.py")

# 2. Open Tab 2: Replicator in the same window
Start-Process wt.exe -ArgumentList @("-w", "0", "new-tab", "--title", "Replicator", "-d", $replicatorDir, "powershell.exe", "-NoExit")

# Wait for Tab 2 to initialize and take focus, then send command
Start-Sleep -Milliseconds 800
$ws.SendKeys("python run.py --local-sync")

# 3. Open Tab 3: Downloads in the same window
Start-Process wt.exe -ArgumentList @("-w", "0", "new-tab", "--title", "Downloads", "-d", $downloadsDir, "powershell.exe", "-NoExit")

# 4. Switch active focus back to Tab 1 (Engine)
Start-Sleep -Milliseconds 300
Start-Process wt.exe -ArgumentList @("-w", "0", "focus-tab", "-t", "0")
