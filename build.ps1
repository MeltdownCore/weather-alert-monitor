# Build WeatherAlertMonitor.exe with PyInstaller.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "Installing build tools..."
python -m pip install --quiet --upgrade pyinstaller pillow

Write-Host "Generating icon..."
python tools/make_icon.py

Write-Host "Building one-file executable..."
python -m PyInstaller --noconfirm --clean WeatherAlertMonitor.spec

$exe = Join-Path $PSScriptRoot "dist\WeatherAlertMonitor.exe"
if (Test-Path $exe) {
    $size = [math]::Round((Get-Item $exe).Length / 1MB, 2)
    Write-Host ""
    Write-Host "Built $exe ($size MB)"
} else {
    Write-Error "Build did not produce $exe"
}
