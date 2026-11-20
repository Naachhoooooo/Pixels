################################################################################
#  uninstall_pixels_protocol.ps1
#  Removes the  pixels://  custom URI scheme (both HKCU and HKLM if elevated).
################################################################################

Write-Host "Removing pixels:// protocol registration..."

# HKCU
Remove-Item -Path "HKCU:\Software\Classes\pixels" -Recurse -Force -ErrorAction SilentlyContinue
Write-Host "[OK] HKCU registration removed."

# HKLM (admin only)
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)

if ($isAdmin) {
    Remove-Item -Path "HKLM:\Software\Classes\pixels" -Recurse -Force -ErrorAction SilentlyContinue
    Write-Host "[OK] HKLM registration removed."
} else {
    Write-Host "[--] Skipped HKLM removal (not Administrator)."
}

Write-Host "Done."
