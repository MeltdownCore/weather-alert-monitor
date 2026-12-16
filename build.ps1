# Build WeatherAlertMonitor.exe with PyInstaller.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "Installing build tools..."
python -m pip install --quiet --upgrade pyinstaller pillow

Write-Host "Generating icon..."
python tools/make_icon.py

# Fetch UPX once and check its SHA-256. UPX shrinks the bundled DLLs and
# extension modules; the build still works without it, but the exe is larger.
$upxVersion = "5.3.1"
$upxSha = "9ff51d1646153b33e8c595b02a4f042fe76be6e7f0abcb752918373ac1f9af04"
$upxDir = Join-Path $PSScriptRoot "build\tools\upx-$upxVersion-win64"
$upxExe = Join-Path $upxDir "upx.exe"
if (-not (Test-Path $upxExe)) {
    Write-Host "Fetching UPX $upxVersion..."
    try {
        $zip = Join-Path $env:TEMP "upx-$upxVersion-win64.zip"
        $url = "https://github.com/upx/upx/releases/download/v$upxVersion/upx-$upxVersion-win64.zip"
        Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
        $got = (Get-FileHash -Algorithm SHA256 -Path $zip).Hash.ToLowerInvariant()
        if ($got -ne $upxSha) { throw "UPX checksum mismatch" }
        $tmp = Join-Path $env:TEMP "wam-upx-extract"
        if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
        Expand-Archive -Path $zip -DestinationPath $tmp -Force
        $found = Get-ChildItem -Path $tmp -Filter "upx.exe" -Recurse | Select-Object -First 1
        if (-not $found) { throw "upx.exe is missing from the archive" }
        New-Item -ItemType Directory -Path $upxDir -Force | Out-Null
        Copy-Item -Path $found.FullName -Destination $upxExe -Force
        Remove-Item -Recurse -Force $tmp
        Remove-Item -Force $zip
    } catch {
        Write-Warning "UPX is not available, so the exe will be larger. $($_.Exception.Message)"
    }
}

$env:PYINSTALLER_ZLIB_COMPRESSION_LEVEL = "9"
# Keep PyInstaller's cache in the tree. Store Python redirects AppData paths
# for child processes, which stops UPX from opening the cached files.
$env:PYINSTALLER_CONFIG_DIR = Join-Path $PSScriptRoot "build\.pyi-cache"
$pyiArgs = @("--noconfirm", "--clean", "WeatherAlertMonitor.spec")
if (Test-Path $upxExe) {
    Write-Host "Compressing bundled libraries with UPX..."
    $pyiArgs = @("--noconfirm", "--clean", "--upx-dir", $upxDir, "WeatherAlertMonitor.spec")
}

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
