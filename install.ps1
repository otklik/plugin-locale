$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
$python=(Get-Command python.exe -CommandType Application | Select-Object -First 1).Source
& $python -c "import sys,tkinter; assert sys.version_info >= (3,11)"
if ($LASTEXITCODE) {throw 'Python 3.11+ with Tk is required'}
$gui=Join-Path (Split-Path $python) 'pythonw.exe'
if (!(Test-Path $gui)) {throw 'pythonw.exe not found'}
$path=Join-Path ([Environment]::GetFolderPath('Programs')) 'Plugin Locale.lnk'
$link=(New-Object -ComObject WScript.Shell).CreateShortcut($path)
$link.TargetPath=$gui
$link.Arguments='"'+$PSScriptRoot+'\manager.py"'
$link.WorkingDirectory=$PSScriptRoot
$link.Hotkey=''
$link.Description='Plugin Locale'
$link.Save()
$path
