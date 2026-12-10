$ErrorActionPreference='Stop'
python -m PyInstaller --noconfirm --onefile --windowed --name GLK --distpath (Split-Path $PSScriptRoot) --workpath (Join-Path $env:TEMP 'glk-pyi') --specpath (Join-Path $env:TEMP 'glk-pyi') (Join-Path $PSScriptRoot 'glk.py')
if ($LASTEXITCODE -ne 0) { throw "GLK build failed" }
