@echo off
set "REG_DIR=%~dp0"
echo.
echo  Removing pixels:// protocol...
echo.
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$s=[System.IO.File]::ReadAllText('%~f0'); Invoke-Expression ($s.Substring($s.LastIndexOf('###POWERSHELL###')+16))"
set "EC=%errorlevel%"
echo.
if "%EC%"=="0" (
    echo  [OK] Uninstallation complete.
) else (
    echo  [ERROR] Uninstallation failed. Try running as Administrator.
)
echo.
pause
exit /b %EC%

###POWERSHELL###
Write-Host "Removing pixels:// protocol registration..."

Remove-Item -Path "HKCU:\Software\Classes\pixels" -Recurse -Force -ErrorAction SilentlyContinue
Write-Host "[OK] HKCU registration removed."

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)

if ($isAdmin) {
    Remove-Item -Path "HKLM:\Software\Classes\pixels" -Recurse -Force -ErrorAction SilentlyContinue
    Write-Host "[OK] HKLM registration removed."
} else {
    Write-Host "[--] Skipped HKLM removal (not Administrator)."
}

Write-Host "Done."
