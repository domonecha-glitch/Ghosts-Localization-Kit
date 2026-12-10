$ErrorActionPreference='Stop'
$root = Split-Path $PSScriptRoot
if (!(Test-Path (Join-Path $root 'ThirdParty/python-bidi/bidi/algorithm.py'))) { throw 'Missing separate python-bidi source' }
python -m PyInstaller --noconfirm --clean --onefile --windowed --name GLK --exclude-module bidi --exclude-module numpy --distpath $root --workpath (Join-Path $env:TEMP 'glk-pyi') --specpath (Join-Path $env:TEMP 'glk-pyi') (Join-Path $PSScriptRoot 'glk.py')
if ($LASTEXITCODE -ne 0) { throw 'GLK build failed' }
