# Build the single-file overseer.exe into .\dist\overseer.exe
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
python -m PyInstaller --noconfirm --clean --onefile --console --name overseer --add-data "assets;assets" overseer_entry.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
Write-Host "Built: $root\dist\overseer.exe"
