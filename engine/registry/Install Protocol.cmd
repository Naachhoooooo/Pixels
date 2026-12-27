@echo off
set "REG_DIR=%~dp0"
echo.
echo  Installing pixels:// protocol...
echo.
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$s=[System.IO.File]::ReadAllText('%~f0'); Invoke-Expression ($s.Substring($s.LastIndexOf('###POWERSHELL###')+16))"
set "EC=%errorlevel%"
echo.
if "%EC%"=="0" (
    echo  [OK] Installation complete.
) else (
    echo  [ERROR] Installation failed. Try running as Administrator.
)
echo.
pause
exit /b %EC%

###POWERSHELL###
$handlerDir     = $env:REG_DIR.TrimEnd('\')
$launcherScript = Join-Path $handlerDir "pixels_launcher.vbs"
$wscript        = "$env:SystemRoot\System32\wscript.exe"
$command        = "`"$wscript`" `"$launcherScript`" `"%1`""

Write-Host "Registering pixels:// protocol..."
Write-Host "Launcher: $launcherScript"
Write-Host "Command: $command"
Write-Host ""

# User-level (HKCU) - no admin required, overrides HKLM
$hkcuRoot = "HKCU:\Software\Classes\pixels"
$hkcuCmd  = "$hkcuRoot\shell\open\command"

New-Item -Path $hkcuRoot              -Force | Out-Null
New-Item -Path "$hkcuRoot\shell"      -Force | Out-Null
New-Item -Path "$hkcuRoot\shell\open" -Force | Out-Null
New-Item -Path $hkcuCmd               -Force | Out-Null

Set-ItemProperty -Path $hkcuRoot -Name "(default)"    -Value "URL:Project Pixels Protocol"
Set-ItemProperty -Path $hkcuRoot -Name "URL Protocol" -Value ""
Set-ItemProperty -Path $hkcuCmd  -Name "(default)"    -Value $command

Write-Host "[OK] HKCU registration complete (user-level, no admin needed)."

# System-level (HKLM) - only when running as Administrator
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)

if ($isAdmin) {
    $hklmRoot = "HKLM:\Software\Classes\pixels"
    $hklmCmd  = "$hklmRoot\shell\open\command"
    New-Item -Path $hklmRoot              -Force | Out-Null
    New-Item -Path "$hklmRoot\shell"      -Force | Out-Null
    New-Item -Path "$hklmRoot\shell\open" -Force | Out-Null
    New-Item -Path $hklmCmd               -Force | Out-Null
    Set-ItemProperty -Path $hklmRoot -Name "(default)"    -Value "URL:Project Pixels Protocol"
    Set-ItemProperty -Path $hklmRoot -Name "URL Protocol" -Value ""
    Set-ItemProperty -Path $hklmCmd  -Name "(default)"    -Value $command
    Write-Host "[OK] HKLM registration complete (system-wide, elevated)."
} else {
    Write-Host "[--] Skipped HKLM (not running as Administrator). HKCU override is sufficient."
}

Write-Host ""
Write-Host "Done. The pixels:// protocol is now registered."
Write-Host "Test command: Start-Process 'pixels://folder/?D%3A%5CRClone%20-%20Active'"
Write-Host ""

if ($isAdmin) {
    try {
        Add-MpPreference -ExclusionPath $handlerDir -ErrorAction Stop
        Write-Host "[OK] Windows Defender exclusion added for: $handlerDir"
    } catch {
        Write-Host "[--] Could not add Defender exclusion: $_"
    }
} else {
    Write-Host "[TIP] Run as Administrator once to add a Windows Defender exclusion for:"
    Write-Host "      $handlerDir"
}
