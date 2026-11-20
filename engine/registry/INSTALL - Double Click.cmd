@echo off
:: Install pixels:// protocol handler
:: Double-click this file to register the protocol in Windows Registry.

echo.
echo  Installing pixels:// protocol...
echo.

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_pixels_protocol.ps1"

echo.
if %errorlevel%==0 (
    echo  [OK] Installation complete.
) else (
    echo  [ERROR] Installation failed. Try running as Administrator.
)
echo.
pause
