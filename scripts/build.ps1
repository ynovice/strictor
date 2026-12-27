# Build the single-file windowed Strictor.exe (desktop app + embedded installer) into .\dist\Strictor.exe
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = $env:STRICTOR_PYTHON
if (-not $py) {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { $py = $cmd.Source }
}
if (-not $py) {
    $cmd = Get-Command py -ErrorAction SilentlyContinue
    if ($cmd) { $py = $cmd.Source }
}
if (-not $py) {
    $local = Join-Path $env:LOCALAPPDATA "Python\bin\python.exe"
    if (Test-Path $local) { $py = $local }
}
if (-not $py) { throw "Python not found. Install Python 3.11+ or set STRICTOR_PYTHON." }
# Build the neutral-named watchdog first; strictor.spec embeds it into Strictor.exe.
& $py -m PyInstaller --noconfirm --clean --distpath build\watchdog --workpath build\watchdog-work runtimehost.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed (RuntimeHost watchdog)" }
if (-not (Test-Path "$root\build\watchdog\RuntimeHost.exe")) { throw "RuntimeHost.exe was not built" }
& $py -m PyInstaller --noconfirm --clean strictor.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
Write-Host "Built: $root\dist\Strictor.exe"
