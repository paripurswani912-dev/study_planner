param(
    [string]$RemoteUrl = "",
    [int]$Port = 5175,
    [ValidateSet("window", "browser-app")]
    [string]$Mode = "window"
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$PythonW = Join-Path $RepoRoot ".venv\Scripts\pythonw.exe"
$IconPath = Join-Path $RepoRoot "app\static\img\icon.ico"

if (-not (Test-Path $PythonW)) {
    throw "Virtual environment pythonw.exe not found at $PythonW"
}

$ArgsList = @("desktop_app.py", "--port", "$Port", "--mode", $Mode)
if ($RemoteUrl) {
    $ArgsList += @("--remote-url", $RemoteUrl)
}
$Arguments = ($ArgsList | ForEach-Object { if ($_ -match "\s") { "`"$_`"" } else { $_ } }) -join " "

$WshShell = New-Object -ComObject WScript.Shell
$DesktopDir = [Environment]::GetFolderPath("Desktop")
$StartMenuDir = Join-Path ([Environment]::GetFolderPath("Programs")) ""

foreach ($Dir in @($DesktopDir, $StartMenuDir)) {
    $ShortcutPath = Join-Path $Dir "Study Planner.lnk"
    $Shortcut = $WshShell.CreateShortcut($ShortcutPath)
    $Shortcut.TargetPath = $PythonW
    $Shortcut.Arguments = $Arguments
    $Shortcut.WorkingDirectory = $RepoRoot
    if (Test-Path $IconPath) {
        $Shortcut.IconLocation = "$IconPath,0"
    }
    $Shortcut.Description = "Study Planner — Personal Study Management System"
    $Shortcut.Save()
    Write-Output "Created shortcut: $ShortcutPath"
}
