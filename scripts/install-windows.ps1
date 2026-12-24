#Requires -Version 5.1
<#
.SYNOPSIS
    Direct Windows installer / updater / uninstaller for GV Support Desk.
    Downloads the latest GitHub Release, verifies SHA-256, installs to
    %LOCALAPPDATA%\GVSupportDesk\app\GVSupportDesk.exe, and registers
    Start Menu, Desktop shortcut, and Windows Apps & Features (no admin needed).

.EXAMPLE
    irm https://raw.githubusercontent.com/Hosz/gv-automation/main/scripts/install-windows.ps1 | iex
#>

param(
    [switch]$Uninstall,
    [switch]$NoDesktop,
    [string]$Repo = "Hosz/gv-automation"
)

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$AppName = "GV Support Desk"
$ExeName = "GVSupportDesk.exe"
$InstallRoot = Join-Path $env:LOCALAPPDATA "GVSupportDesk"
$AppDir = Join-Path $InstallRoot "app"
$TargetExe = Join-Path $AppDir $ExeName

if ($Uninstall) {
    if (Test-Path $TargetExe) {
        Write-Host "Uninstalling $AppName (preserving local database and sheet_sync/ data)..."
        & $TargetExe --uninstall
    } else {
        $startLink = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\$AppName.lnk"
        $deskLink = Join-Path ([Environment]::GetFolderPath("Desktop")) "$AppName.lnk"
        Remove-Item -LiteralPath $startLink, $deskLink -Force -ErrorAction SilentlyContinue
        Remove-Item -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\GVSupportDesk" -Force -ErrorAction SilentlyContinue
        if (Test-Path $AppDir) {
            Remove-Item -LiteralPath $AppDir -Recurse -Force -ErrorAction SilentlyContinue
        }
        Write-Host "Uninstalled $AppName (user data in $InstallRoot preserved)."
    }
    return
}

Write-Host "Fetching latest $AppName release from github.com/$Repo..." -ForegroundColor Cyan
$headers = @{
    "Accept"     = "application/vnd.github+json"
    "User-Agent" = "GV-Support-Desk-Installer"
}
$release = Invoke-RestMethod -Uri "https://api.github.com/repos/$Repo/releases/latest" -Headers $headers -TimeoutSec 20
$tag = $release.tag_name

$exeAsset = $release.assets | Where-Object { $_.name -like "*-windows-x64.exe" } | Select-Object -First 1
if (-not $exeAsset) {
    $exeAsset = $release.assets | Where-Object { $_.name -like "*.exe" } | Select-Object -First 1
}
if (-not $exeAsset) {
    throw "No Windows .exe release asset found in release $tag."
}

$sumsAsset = $release.assets | Where-Object { $_.name -ieq "SHA256SUMS.txt" } | Select-Object -First 1

$tmpDir = Join-Path ([System.IO.Path]::GetTempPath()) ("gv_support_install_" + [Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $tmpDir -Force | Out-Null

try {
    $dlPath = Join-Path $tmpDir $exeAsset.name
    Write-Host "Downloading $($exeAsset.name) ($tag)..." -ForegroundColor Cyan
    Invoke-WebRequest -Uri $exeAsset.browser_download_url -OutFile $dlPath -Headers $headers -UseBasicParsing

    if ($sumsAsset) {
        Write-Host "Verifying SHA-256 checksum..." -ForegroundColor Cyan
        $sumsText = (Invoke-WebRequest -Uri $sumsAsset.browser_download_url -Headers $headers -UseBasicParsing).Content
        $expectedHash = $null
        foreach ($line in ($sumsText -split "`r?`n")) {
            $trimmed = $line.Trim()
            if ($trimmed -match '^([0-9a-fA-F]{64})\s+\*?(.+)$') {
                $fname = [System.IO.Path]::GetFileName($Matches[2].Trim())
                if ($fname -ieq $exeAsset.name) {
                    $expectedHash = $Matches[1].ToLowerInvariant()
                    break
                }
            }
        }
        if ($expectedHash) {
            $actualHash = (Get-FileHash -LiteralPath $dlPath -Algorithm SHA256).Hash.ToLowerInvariant()
            if ($actualHash -ne $expectedHash) {
                throw "SHA-256 mismatch for $($exeAsset.name)! Expected $expectedHash, got $actualHash."
            }
            Write-Host "SHA-256 verified OK." -ForegroundColor Green
        }
    }

    # Stop running installed instance gracefully before replacing .exe
    Get-Process -Name "GVSupportDesk" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 300

    New-Item -ItemType Directory -Path $AppDir -Force | Out-Null
    Copy-Item -LiteralPath $dlPath -Destination $TargetExe -Force

    $installArgs = @("--install")
    if ($NoDesktop) { $installArgs += "--no-desktop" }
    Write-Host "Registering Start Menu shortcut and Windows Apps & Features entry..." -ForegroundColor Cyan
    & $TargetExe @installArgs

    Write-Host ""
    Write-Host "$AppName $tag installed successfully!" -ForegroundColor Green
    Write-Host "  App Path  : $TargetExe"
    Write-Host "  User Data : $InstallRoot"
    Write-Host "You can now launch '$AppName' from the Start Menu or Desktop. Future updates install automatically inside the app."
} finally {
    Remove-Item -LiteralPath $tmpDir -Recurse -Force -ErrorAction SilentlyContinue
}
