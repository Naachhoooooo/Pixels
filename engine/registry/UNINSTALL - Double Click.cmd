@echo off
:: Uninstall pixels:// protocol handler
:: Double-click this file to remove the protocol from Windows Registry.

echo.
echo  Removing pixels:// protocol...
echo.

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0uninstall_pixels_protocol.ps1"

echo.
if %errorlevel%==0 (
    echo  [OK] Uninstallation complete.
) else (
    echo  [ERROR] Uninstallation failed. Try running as Administrator.
)
echo.
pause
