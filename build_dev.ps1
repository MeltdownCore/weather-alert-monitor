# Build WeatherAlertMonitorDev.exe with PyInstaller.
# The normal build stays build.ps1 and dist\WeatherAlertMonitor.exe.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "Installing build tools..."
python -m pip install --quiet --upgrade pyinstaller pillow

Write-Host "Generating icon..."
python tools/make_icon.py

$env:PYINSTALLER_ZLIB_COMPRESSION_LEVEL = "9"
$env:PYINSTALLER_CONFIG_DIR = Join-Path $PSScriptRoot "build\.pyi-cache"
# UPX stays off to avoid antivirus false positives (see build.ps1).
$pyiArgs = @("--noconfirm", "--clean", "WeatherAlertMonitorDev.spec")

Write-Host "Building one-file developer exe..."
python -m PyInstaller @pyiArgs
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }

$exe = Join-Path $PSScriptRoot "dist\WeatherAlertMonitorDev.exe"
if (Test-Path $exe) {
    $size = [math]::Round((Get-Item $exe).Length / 1e6, 2)
    $hash = (Get-FileHash -Algorithm SHA256 -Path $exe).Hash.ToLower()
    Write-Host ""
    Write-Host "Built $exe ($size MB)"
    Write-Host "SHA-256 $hash"
} else {
    Write-Error "Build did not produce $exe"
}
