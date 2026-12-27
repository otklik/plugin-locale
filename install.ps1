$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (!(Test-Path .venv/Scripts/python.exe)) {
    py -3.11 -m venv .venv
    if ($LASTEXITCODE) {throw 'Python 3.11 required'}
}
& .venv/Scripts/python.exe -m pip install --disable-pip-version-check -q -r requirements.txt
if ($LASTEXITCODE) {throw 'Dependencies failed'}
$base='https://huggingface.co/sankity/opus-mt-en-ru-ct2-int8/resolve/f415671a45be9453962e7c03d64a9c4c837c41d3'
New-Item -ItemType Directory -Force .local/model | Out-Null
foreach ($item in (Get-Content model.json -Raw | ConvertFrom-Json).PSObject.Properties) {
    $file=Join-Path "$PSScriptRoot/.local/model" $item.Name
    if (!(Test-Path $file) -or (Get-FileHash $file).Hash -ne $item.Value) {
        curl.exe -fsSL --retry 2 -o "$file.tmp" "$base/$($item.Name)?download=true"
        if ($LASTEXITCODE -or (Get-FileHash "$file.tmp").Hash -ne $item.Value) {throw "Invalid download $file"}
        Move-Item -LiteralPath "$file.tmp" -Destination $file -Force
    }
}
& .venv/Scripts/python.exe test_local.py
if ($LASTEXITCODE) {throw 'Self-test failed'}
$path=Join-Path ([Environment]::GetFolderPath('Programs')) 'Plugin Locale.lnk'
$link=(New-Object -ComObject WScript.Shell).CreateShortcut($path)
$link.TargetPath="$PSScriptRoot\.venv\Scripts\pythonw.exe"
$link.Arguments='"'+$PSScriptRoot+'\translate.py"'
$link.WorkingDirectory=$PSScriptRoot
$link.Hotkey='CTRL+ALT+F9'
$link.Description='Plugin Locale'
$link.Save()
$path
