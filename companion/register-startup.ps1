$ErrorActionPreference = 'Stop'
$bridgePath = (Get-Item -LiteralPath (Join-Path $PSScriptRoot 'bridge.py')).FullName
$launcher = Get-Command pyw.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
$arguments = '"' + $bridgePath + '"'
if ($launcher) {
    $arguments = '-3 ' + $arguments
} else {
    $launcher = Get-Command pythonw.exe -CommandType Application | Select-Object -First 1
}

$startupDir = [Environment]::GetFolderPath([Environment+SpecialFolder]::Startup, [Environment+SpecialFolderOption]::Create)
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut((Join-Path $startupDir 'Horizon Sync.lnk'))
$shortcut.TargetPath = $launcher.Path
$shortcut.Arguments = $arguments
$shortcut.WorkingDirectory = Split-Path -Parent $PSScriptRoot
$shortcut.Description = 'Horizon wallpaper local sync'
$shortcut.Save()
Write-Output 'Horizon Sync will start at Windows sign-in for this user.'
