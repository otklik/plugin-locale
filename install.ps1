$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
$python=(Get-Command python.exe -CommandType Application | Select-Object -First 1).Source
& $python -c "import sys,tkinter; assert sys.version_info >= (3,11)"
if ($LASTEXITCODE) {throw 'Python 3.11+ with Tk is required'}
$npm=Get-Command npm.cmd -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
if ($npm -and !(Test-Path (Join-Path $PSScriptRoot '.local\ast\node_modules\typescript'))) {
    $ast=Join-Path $PSScriptRoot '.local\ast'
    New-Item -ItemType Directory -Force -Path $ast | Out-Null
    & $npm.Source --prefix $ast install --no-save --no-audit --no-fund typescript parse5
    if ($LASTEXITCODE) {throw 'Failed to install AST parser packages (typescript, parse5)'}
}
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
