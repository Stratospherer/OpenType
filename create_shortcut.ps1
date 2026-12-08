# Create a desktop shortcut "OpenType" that starts the voice input (the recognition engine starts by itself).
# Runs through conhost.exe so hiding the console never touches your Windows Terminal tabs; starts minimized.
# Usage: right-click -> Run with PowerShell, or: powershell -ExecutionPolicy Bypass -File create_shortcut.ps1
$root = $PSScriptRoot
$desktop = [Environment]::GetFolderPath('Desktop')
$shell = New-Object -ComObject WScript.Shell
$lnk = $shell.CreateShortcut((Join-Path $desktop 'OpenType.lnk'))
$lnk.TargetPath = Join-Path $env:SystemRoot 'System32\conhost.exe'
$lnk.Arguments = '"' + (Join-Path $root 'start_client.exe') + '"'
$lnk.WorkingDirectory = $root
$lnk.IconLocation = (Join-Path $root 'assets\icon.ico') + ',0'
$lnk.WindowStyle = 7
$lnk.Description = 'OpenType voice input'
$lnk.Save()
Write-Output ("created: " + (Join-Path $desktop 'OpenType.lnk'))
