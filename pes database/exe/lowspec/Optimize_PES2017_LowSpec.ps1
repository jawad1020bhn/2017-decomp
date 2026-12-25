<#
.SYNOPSIS
    Safe, reversible low-spec Windows optimizer for PES 2017.
    Tailored for 2-core low-clock CPUs (e.g. Celeron B815 @ 1.60 GHz),
    4 GB RAM, 5400 RPM HDD, and Intel HD Graphics.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\Optimize_PES2017_LowSpec.ps1 -Status
    powershell -ExecutionPolicy Bypass -File .\Optimize_PES2017_LowSpec.ps1 -GameDir "D:\PES 2017" -Launch
    powershell -ExecutionPolicy Bypass -File .\Optimize_PES2017_LowSpec.ps1 -Restore
#>
param(
    [string]$GameDir = "",
    [switch]$Launch,
    [switch]$PauseServices,
    [switch]$CloseBgApps,
    [switch]$ApplyNow,
    [switch]$Restore,
    [switch]$Status
)

$ErrorActionPreference = "Continue"
$StateDir  = Join-Path $env:LOCALAPPDATA "PES2017_LowSpec"
$StateFile = Join-Path $StateDir "backup_state.json"

$IsAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
           ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

# Common optional background CPU/RAM hogs (NEVER system-critical processes).
$BgAppCandidates = @(
    "chrome", "msedge", "firefox", "opera", "brave",
    "Discord", "Spotify", "OneDrive", "Teams", "Skype",
    "steamwebhelper", "EpicGamesLauncher", "SearchApp", "Widgets"
)

# Optional services paused only while PES 2017 runs (requires Admin).
$TempServices = @("WSearch", "DiagTrack")

function Ensure-StateDir {
    if (-not (Test-Path $StateDir)) { New-Item -ItemType Directory -Path $StateDir -Force | Out-Null }
}

function Get-ActivePowerPlanGuid {
    $out = powercfg /GETACTIVESCHEME 2>$null
    if ($out -match '([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})') {
        return $matches[1]
    }
    return $null
}

function Show-Status {
    Write-Host "=== PES 2017 Low-Spec System Snapshot ===" -ForegroundColor Cyan
    $os = Get-CimInstance Win32_OperatingSystem
    $cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
    $totalMB = [math]::Round($os.TotalVisibleMemorySize / 1024)
    $freeMB  = [math]::Round($os.FreePhysicalMemory / 1024)
    Write-Host ("CPU      : {0} ({1}C/{2}T @ {3} MHz, load {4}%)" -f $cpu.Name.Trim(), $cpu.NumberOfCores, $cpu.NumberOfLogicalProcessors, $cpu.CurrentClockSpeed, $cpu.LoadPercentage)
    Write-Host ("RAM      : {0} MB free / {1} MB total" -f $freeMB, $totalMB)
    Write-Host ("PowerPlan: {0}" -f (powercfg /GETACTIVESCHEME))
    Write-Host ("Admin    : {0}" -f $IsAdmin)

    $procs = Get-Process | Where-Object { $BgAppCandidates -contains $_.ProcessName } |
             Group-Object ProcessName | Sort-Object { ($_.Group | Measure-Object WorkingSet64 -Sum).Sum } -Descending
    if ($procs) {
        Write-Host "`nOptional background RAM/CPU users currently running:" -ForegroundColor Yellow
        foreach ($g in $procs) {
            $mb = [math]::Round((($g.Group | Measure-Object WorkingSet64 -Sum).Sum) / 1MB, 1)
            Write-Host ("  - {0,-18} ({1} proc, {2,6} MB)" -f $g.Name, $g.Count, $mb)
        }
    }

    $pes = Get-Process -Name "PES2017" -ErrorAction SilentlyContinue
    if ($pes) {
        Write-Host ("`nPES2017.exe running: PID={0}, Priority={1}, RAM={2:N0} MB" -f $pes.Id, $pes.PriorityClass, ($pes.WorkingSet64 / 1MB)) -ForegroundColor Green
    } else {
        Write-Host "`nPES2017.exe is not currently running."
    }

    if ($GameDir -and (Test-Path (Join-Path $GameDir "sider.ini"))) {
        Write-Host "`nChecking sider.ini in $GameDir..." -ForegroundColor Cyan
        $ini = Get-Content (Join-Path $GameDir "sider.ini")
        foreach ($hint in @("debug", "lookup-cache", "address-cache", "LowSpecBoost", "NoFoulReplay", "Script_NoCrowd", "Script_Entrance", "Script_Weather")) {
            $hit = $ini | Where-Object { $_ -match $hint }
            if ($hit) { $hit | ForEach-Object { Write-Host "  $_" } }
        }
    }

    $pf = Get-CimInstance Win32_PageFileSetting -ErrorAction SilentlyContinue
    if ($pf) {
        Write-Host "`nPagefile config:" -ForegroundColor Cyan
        $pf | ForEach-Object { Write-Host ("  {0}: Initial={1} MB, Max={2} MB" -f $_.Name, $_.InitialSize, $_.MaximumSize) }
    } else {
        Write-Host "`nPagefile: System-managed (tip: consider fixed 4096 MB on slow 5400 RPM HDDs to stop resizing stutter)." -ForegroundColor Yellow
    }
}

function Save-Backup([string]$ExePath) {
    Ensure-StateDir
    if (Test-Path $StateFile) {
        Write-Host "Backup state already exists at $StateFile (keeping original baseline)." -ForegroundColor DarkGray
        return (Get-Content $StateFile -Raw | ConvertFrom-Json)
    }

    $dvrPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\GameDVR"
    $gcPath  = "HKCU:\System\GameConfigStore"
    $appKey  = "HKCU:\Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers"

    $state = [ordered]@{
        SavedAt           = (Get-Date).ToString("s")
        PowerPlanGuid     = Get-ActivePowerPlanGuid
        AppCaptureEnabled = (Get-ItemProperty -Path $dvrPath -Name "AppCaptureEnabled" -ErrorAction SilentlyContinue).AppCaptureEnabled
        GameDVR_Enabled   = (Get-ItemProperty -Path $gcPath  -Name "GameDVR_Enabled"   -ErrorAction SilentlyContinue).GameDVR_Enabled
        ExePath           = $ExePath
        OrigLayerValue    = if ($ExePath) { (Get-ItemProperty -Path $appKey -Name $ExePath -ErrorAction SilentlyContinue).$ExePath } else { $null }
        PausedServices    = @()
    }
    $state | ConvertTo-Json -Depth 4 | Set-Content -Path $StateFile -Encoding UTF8
    Write-Host "Saved original settings backup to $StateFile" -ForegroundColor Green
    return $state
}

function Restore-Defaults {
    if (-not (Test-Path $StateFile)) {
        Write-Host "No backup found at $StateFile - nothing to restore." -ForegroundColor Yellow
        return
    }
    $state = Get-Content $StateFile -Raw | ConvertFrom-Json
    Write-Host "Restoring original settings saved at $($state.SavedAt)..." -ForegroundColor Cyan

    if ($state.PowerPlanGuid) {
        powercfg /SETACTIVE $state.PowerPlanGuid | Out-Null
        Write-Host "  Restored power plan: $($state.PowerPlanGuid)"
    }

    $dvrPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\GameDVR"
    $gcPath  = "HKCU:\System\GameConfigStore"
    if ($null -eq $state.AppCaptureEnabled) {
        Remove-ItemProperty -Path $dvrPath -Name "AppCaptureEnabled" -ErrorAction SilentlyContinue
    } else {
        Set-ItemProperty -Path $dvrPath -Name "AppCaptureEnabled" -Value $state.AppCaptureEnabled -Type DWord -ErrorAction SilentlyContinue
    }
    if ($null -eq $state.GameDVR_Enabled) {
        Remove-ItemProperty -Path $gcPath -Name "GameDVR_Enabled" -ErrorAction SilentlyContinue
    } else {
        Set-ItemProperty -Path $gcPath -Name "GameDVR_Enabled" -Value $state.GameDVR_Enabled -Type DWord -ErrorAction SilentlyContinue
    }
    Write-Host "  Restored Xbox Game Bar / Game DVR registry flags."

    if ($state.ExePath) {
        $appKey = "HKCU:\Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers"
        if ($null -eq $state.OrigLayerValue) {
            Remove-ItemProperty -Path $appKey -Name $state.ExePath -ErrorAction SilentlyContinue
        } else {
            Set-ItemProperty -Path $appKey -Name $state.ExePath -Value $state.OrigLayerValue -Type String -ErrorAction SilentlyContinue
        }
        Write-Host "  Restored AppCompatFlags for $($state.ExePath)"
    }

    if ($state.PausedServices -and $IsAdmin) {
        foreach ($svcName in $state.PausedServices) {
            Start-Service -Name $svcName -ErrorAction SilentlyContinue
            Write-Host "  Restarted service: $svcName"
        }
    } elseif ($state.PausedServices) {
        Write-Host "  NOTE: Re-run as Administrator to restart services: $($state.PausedServices -join ', ')" -ForegroundColor Yellow
    }

    Remove-Item $StateFile -Force -ErrorAction SilentlyContinue
    Write-Host "All backed-up settings restored." -ForegroundColor Green
}

function Apply-Tweaks([string]$ExePath) {
    $state = Save-Backup -ExePath $ExePath

    # 1. Power plan: High Performance (keeps Celeron B815 locked at full 1.59-1.60 GHz)
    $hpGuid = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
    $plans = powercfg /LIST 2>$null
    if ($plans -match $hpGuid) {
        powercfg /SETACTIVE $hpGuid | Out-Null
        Write-Host "  [OK] Power plan -> High Performance" -ForegroundColor Green
    } else {
        powercfg -duplicatescheme $hpGuid | Out-Null
        powercfg /SETACTIVE $hpGuid | Out-Null
        Write-Host "  [OK] Created & activated High Performance power plan" -ForegroundColor Green
    }

    # 2. Disable Xbox Game DVR background recording (saves CPU + RAM on 4 GB machines)
    $dvrPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\GameDVR"
    $gcPath  = "HKCU:\System\GameConfigStore"
    if (-not (Test-Path $dvrPath)) { New-Item -Path $dvrPath -Force | Out-Null }
    if (-not (Test-Path $gcPath))  { New-Item -Path $gcPath  -Force | Out-Null }
    Set-ItemProperty -Path $dvrPath -Name "AppCaptureEnabled" -Value 0 -Type DWord
    Set-ItemProperty -Path $gcPath  -Name "GameDVR_Enabled"   -Value 0 -Type DWord
    Write-Host "  [OK] Xbox Game Bar / DVR capture disabled (HKCU)" -ForegroundColor Green

    # 3. Disable Fullscreen Optimizations for PES2017.exe (lower DWM overhead on Intel HD Graphics)
    if ($ExePath -and (Test-Path $ExePath)) {
        $appKey = "HKCU:\Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers"
        if (-not (Test-Path $appKey)) { New-Item -Path $appKey -Force | Out-Null }
        $cur = (Get-ItemProperty -Path $appKey -Name $ExePath -ErrorAction SilentlyContinue).$ExePath
        if (-not $cur -or $cur -notmatch "DISABLEDXMAXIMIZEDWINDOWEDMODE") {
            $newVal = ("$cur ~ DISABLEDXMAXIMIZEDWINDOWEDMODE").Trim()
            Set-ItemProperty -Path $appKey -Name $ExePath -Value $newVal -Type String
        }
        Write-Host "  [OK] Disabled Fullscreen Optimizations for $ExePath" -ForegroundColor Green
    }

    # 4. Optionally close heavy background apps (interactive safety!)
    if ($CloseBgApps) {
        $running = Get-Process | Where-Object { $BgAppCandidates -contains $_.ProcessName }
        $names = $running | Select-Object -ExpandProperty ProcessName -Unique
        if ($names) {
            Write-Host "`nClosing optional background apps: $($names -join ', ')" -ForegroundColor Yellow
            $ans = Read-Host "Proceed? (y/N)"
            if ($ans -match '^[yY]') {
                foreach ($n in $names) {
                    Get-Process -Name $n -ErrorAction SilentlyContinue | Stop-Process -ErrorAction SilentlyContinue
                }
                Write-Host "  [OK] Requested background apps to close." -ForegroundColor Green
            }
        }
    }

    # 5. Optionally pause WSearch / DiagTrack while playing (Admin only, auto-restored on exit)
    if ($PauseServices) {
        if (-not $IsAdmin) {
            Write-Host "  [SKIP] -PauseServices needs Administrator rights." -ForegroundColor Yellow
        } else {
            $paused = @()
            foreach ($svcName in $TempServices) {
                $svc = Get-Service -Name $svcName -ErrorAction SilentlyContinue
                if ($svc -and $svc.Status -eq "Running") {
                    Stop-Service -Name $svcName -Force -ErrorAction SilentlyContinue
                    $paused += $svcName
                    Write-Host "  [OK] Temporarily paused service: $svcName" -ForegroundColor Green
                }
            }
            if ($paused.Count -gt 0) {
                $obj = Get-Content $StateFile -Raw | ConvertFrom-Json
                $obj.PausedServices = $paused
                $obj | ConvertTo-Json -Depth 4 | Set-Content -Path $StateFile -Encoding UTF8
            }
        }
    }
}

function Boost-RunningPes {
    $pes = Get-Process -Name "PES2017" -ErrorAction SilentlyContinue
    if (-not $pes) { return $false }
    foreach ($p in $pes) {
        try {
            $p.PriorityClass = [System.Diagnostics.ProcessPriorityClass]::High
            # Ensure both logical cores are enabled (0x3 on 2-core CPUs; leave wider CPUs alone)
            $nc = [Environment]::ProcessorCount
            if ($nc -eq 2) { $p.ProcessorAffinity = [IntPtr]0x3 }
            Write-Host ("  [OK] Boosted PES2017.exe (PID {0}) -> Priority=High, Cores={1}" -f $p.Id, $nc) -ForegroundColor Green
        } catch {
            Write-Host ("  [WARN] Could not boost PID {0}: {1}" -f $p.Id, $_.Exception.Message) -ForegroundColor Yellow
        }
    }
    return $true
}

# ====================== Main ======================
if ($Status) { Show-Status; exit 0 }
if ($Restore) { Restore-Defaults; exit 0 }

# Auto-detect GameDir if empty (check script directory and parent)
if (-not $GameDir) {
    foreach ($cand in @((Get-Location).Path, $PSScriptRoot, (Split-Path $PSScriptRoot -Parent))) {
        if ($cand -and (Test-Path (Join-Path $cand "PES2017.exe"))) {
            $GameDir = $cand
            break
        }
    }
}
$ExePath = if ($GameDir -and (Test-Path (Join-Path $GameDir "PES2017.exe"))) { Join-Path $GameDir "PES2017.exe" } else { "" }

if (-not $Launch -and -not $ApplyNow) {
    Show-Status
    Write-Host "`nUsage:" -ForegroundColor Cyan
    Write-Host "  Apply + boost running PES2017.exe : .\Optimize_PES2017_LowSpec.ps1 -ApplyNow [-CloseBgApps] [-PauseServices]"
    Write-Host "  Launch Sider+PES2017 & auto-undo  : .\Optimize_PES2017_LowSpec.ps1 -GameDir 'D:\PES 2017' -Launch [-CloseBgApps] [-PauseServices]"
    Write-Host "  Restore all original settings     : .\Optimize_PES2017_LowSpec.ps1 -Restore"
    exit 0
}

Write-Host "Applying safe, reversible low-spec optimizations..." -ForegroundColor Cyan
Apply-Tweaks -ExePath $ExePath

if ($ApplyNow -and -not $Launch) {
    if (-not (Boost-RunningPes)) {
        Write-Host "  (Start PES2017.exe now, then re-run -ApplyNow to set High priority.)" -ForegroundColor DarkGray
    }
    Write-Host "Done. Run Restore_PES2017_Defaults.bat when finished playing." -ForegroundColor Green
    exit 0
}

if ($Launch) {
    if (-not $ExePath) {
        Write-Host "ERROR: Could not find PES2017.exe. Pass -GameDir 'C:\path\to\PES 2017'." -ForegroundColor Red
        Restore-Defaults
        exit 1
    }
    $siderExe = Join-Path $GameDir "sider.exe"
    if (Test-Path $siderExe) {
        Write-Host "Starting sider.exe..." -ForegroundColor Cyan
        Start-Process -FilePath $siderExe -WorkingDirectory $GameDir
        Start-Sleep -Seconds 2
    }
    Write-Host "Starting PES2017.exe..." -ForegroundColor Cyan
    $proc = Start-Process -FilePath $ExePath -WorkingDirectory $GameDir -PassThru
    Start-Sleep -Seconds 4
    Boost-RunningPes | Out-Null
    Write-Host "Waiting for PES2017.exe (PID $($proc.Id)) to exit before restoring settings..." -ForegroundColor Cyan
    $proc.WaitForExit()
    Restore-Defaults
}
