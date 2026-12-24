# Build the single-file strictor.exe into .\dist\strictor.exe
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
python -m PyInstaller --noconfirm --clean --onefile --console --name strictor --add-data "assets;assets" strictor_entry.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
Write-Host "Built: $root\dist\strictor.exe"
