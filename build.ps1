# Build WeatherAlertMonitor.exe with PyInstaller.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "Installing build tools..."
python -m pip install --quiet --upgrade pyinstaller pillow winrt-runtime winrt-Windows.UI.Notifications winrt-Windows.Data.Xml.Dom winrt-Windows.Foundation winrt-Windows.Foundation.Collections

Write-Host "Generating icon..."
python tools/make_icon.py

$env:PYINSTALLER_ZLIB_COMPRESSION_LEVEL = "9"
# Keep PyInstaller's cache in the tree.
$env:PYINSTALLER_CONFIG_DIR = Join-Path $PSScriptRoot "build\.pyi-cache"
# UPX stays off. Packed executables look like malware to antivirus machine
# learning and caused a Defender false positive (Trojan:Win32/Bearfoos.A!ml).
$pyiArgs = @("--noconfirm", "--clean", "WeatherAlertMonitor.spec")

Write-Host "Building one-file executable..."
python -m PyInstaller @pyiArgs
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }

$exe = Join-Path $PSScriptRoot "dist\WeatherAlertMonitor.exe"
if (Test-Path $exe) {
    $size = [math]::Round((Get-Item $exe).Length / 1e6, 2)
    $hash = (Get-FileHash -Algorithm SHA256 -Path $exe).Hash.ToLower()
    $sums = Join-Path $PSScriptRoot "dist\SHA256SUMS.txt"
    [System.IO.File]::WriteAllText($sums, "$hash  WeatherAlertMonitor.exe`n",
        [System.Text.Encoding]::ASCII)
    Write-Host ""
    Write-Host "Built $exe ($size MB)"
    Write-Host "SHA-256 $hash"
    Write-Host "Checksums $sums"
} else {
    Write-Error "Build did not produce $exe"
}
