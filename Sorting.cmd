@echo off
set "PIXELS_DIR=%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command "$s=[System.IO.File]::ReadAllText('%~f0'); Invoke-Expression ($s.Substring($s.LastIndexOf('###POWERSHELL###')+16))"
exit /b

###POWERSHELL###
Add-Type -AssemblyName System.Windows.Forms

# ── Preset Folder Lists ────────────────────────────────────────────────────────
$leftTabs = @(
    "D:\RClone - Active\Personal\Organize\iPhone Camera Uploads",
    "D:\RClone - Active\Personal\Organize\iPhone Camera Uploads",
    "C:\Users\Nachoo\Downloads\pixels\reports",
    "C:\Users\Nachoo\Downloads\pixels\exports",
    "C:\Users\Nachoo\Downloads"

)

$rightTabs = @(
    "D:\RClone - Active\Personal\VVIET 2022 - 2025",
    "D:\RClone - Active\Personal\VVIET 2022 - 2025",
    "D:\RClone - Active\Personal\Banglore 2025 - 2026",
    "D:\RClone - Active\Personal\Kochi 2025",
    "D:\RClone - Active\Personal\Whoami"
)

# ── Screen Geometry (50/50 Split) ─────────────────────────────────────────────
$screen     = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea
$halfWidth  = [int]($screen.Width / 2)
$workHeight = $screen.Height
$top        = $screen.Y
$leftX      = $screen.X
$rightX     = $screen.X + $halfWidth

# ── Helper to Open Explorer & Preset Tabs ─────────────────────────────────────
function Open-ExplorerWithTabs($folders, $x, $y, $w, $h) {
    if (-not $folders -or $folders.Count -eq 0) { return }

    $shell = New-Object -ComObject Shell.Application
    $ws    = New-Object -ComObject WScript.Shell

    # Capture existing Explorer HWNDs
    $existingHwnds = @{}
    try {
        $count = $shell.Windows().Count
        for ($i = 0; $i -lt $count; $i++) {
            $item = $shell.Windows().Item($i)
            if ($item -and $item.HWND) { $existingHwnds[$item.HWND] = $true }
        }
    } catch {}

    # Open first folder (creates window)
    Start-Process explorer.exe -ArgumentList "`"$($folders[0])`""

    # Detect the newly created window
    $targetWindow = $null
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        Start-Sleep -Milliseconds 200
        try {
            $count = $shell.Windows().Count
            for ($i = 0; $i -lt $count; $i++) {
                $item = $shell.Windows().Item($i)
                if ($item -and $item.HWND -and (-not $existingHwnds.ContainsKey($item.HWND))) {
                    $targetWindow = $item
                    break
                }
            }
        } catch {}
        if ($targetWindow) { break }
    }

    if ($targetWindow) {
        # Position window on screen
        try {
            $targetWindow.Left   = $x
            $targetWindow.Top    = $y
            $targetWindow.Width  = $w
            $targetWindow.Height = $h
        } catch {}

        $hwnd = [int]$targetWindow.HWND
        $ws.AppActivate($hwnd)
        Start-Sleep -Milliseconds 400

        # Open each subsequent tab
        for ($idx = 1; $idx -lt $folders.Count; $idx++) {
            $folder = $folders[$idx]
            $ws.AppActivate($hwnd)
            Start-Sleep -Milliseconds 150
            
            # Create new tab
            $ws.SendKeys("^t")
            Start-Sleep -Milliseconds 350

            # Try COM Navigate directly on the new tab
            $navigated = $false
            try {
                $count = $shell.Windows().Count
                for ($i = $count - 1; $i -ge 0; $i--) {
                    $tab = $shell.Windows().Item($i)
                    if ($tab -and [int]$tab.HWND -eq $hwnd) {
                        # Match freshly spawned blank/home tab
                        if (-not $tab.LocationURL -or $tab.LocationName -in @('This PC', 'Home', 'Quick access')) {
                            $tab.Navigate($folder)
                            $navigated = $true
                            break
                        }
                    }
                }
            } catch {}

            # Fallback to address bar navigation if COM didn't grab the tab
            if (-not $navigated) {
                $ws.AppActivate($hwnd)
                Start-Sleep -Milliseconds 150
                $ws.SendKeys("^l")
                Start-Sleep -Milliseconds 200
                Set-Clipboard -Value $folder
                $ws.SendKeys("^v~")
            }

            Start-Sleep -Milliseconds 450
        }

        # Switch back to Tab 1
        $ws.AppActivate($hwnd)
        Start-Sleep -Milliseconds 200
        $ws.SendKeys("^1")
    }
}

# 1. Open Left Window (Left 50%)
Open-ExplorerWithTabs $leftTabs $leftX $top $halfWidth $workHeight

Start-Sleep -Milliseconds 800

# 2. Open Right Window (Right 50%)
Open-ExplorerWithTabs $rightTabs $rightX $top $halfWidth $workHeight
