param(
    [switch]$NoDesktop,
    [string]$StartMenuDir = "",
    [string]$DesktopDir = ""
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$EntryScript = Join-Path $ProjectRoot "DualAudioMirror.py"
$IconPath = Join-Path $ProjectRoot "assets\icon.ico"

if (-not (Test-Path -LiteralPath $EntryScript)) {
    Write-Error "Entry script not found: $EntryScript"
    exit 1
}

$Candidates = @(
    (Join-Path $ProjectRoot ".venv\Scripts\pythonw.exe"),
    (Join-Path $ProjectRoot ".venv\Scripts\python.exe"),
    (Join-Path $ProjectRoot ".venv-build\Scripts\pythonw.exe"),
    (Join-Path $ProjectRoot ".venv-build\Scripts\python.exe")
)

$TargetExe = $null
foreach ($candidate in $Candidates) {
    if (Test-Path -LiteralPath $candidate) {
        $TargetExe = $candidate
        break
    }
}

if (-not $TargetExe) {
    Write-Error "Could not find a virtual environment in .venv or .venv-build. Run setup.bat first."
    exit 1
}

if ([string]::IsNullOrWhiteSpace($StartMenuDir)) {
    $StartMenuDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
}

if ([string]::IsNullOrWhiteSpace($DesktopDir)) {
    $DesktopDir = [Environment]::GetFolderPath("Desktop")
}

$WshShell = New-Object -ComObject WScript.Shell

function New-AppShortcut {
    param(
        [string]$Directory
    )
    if ([string]::IsNullOrWhiteSpace($Directory)) {
        return
    }
    if (-not (Test-Path -LiteralPath $Directory)) {
        New-Item -ItemType Directory -Path $Directory -Force | Out-Null
    }
    $ShortcutPath = Join-Path $Directory "Dual Audio Mirror.lnk"
    $Shortcut = $WshShell.CreateShortcut($ShortcutPath)
    $Shortcut.TargetPath = $TargetExe
    $Shortcut.Arguments = "`"$EntryScript`""
    $Shortcut.WorkingDirectory = $ProjectRoot
    if (Test-Path -LiteralPath $IconPath) {
        $Shortcut.IconLocation = "$IconPath,0"
    }
    $Shortcut.Description = "Dual Audio Mirror - Mirror Windows audio to two outputs"
    $Shortcut.Save()
    Write-Host "Created shortcut: $ShortcutPath"
}

New-AppShortcut -Directory $StartMenuDir
if (-not $NoDesktop) {
    New-AppShortcut -Directory $DesktopDir
}
