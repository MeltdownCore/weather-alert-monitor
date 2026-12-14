# Sign WeatherAlertMonitor.exe with a code-signing certificate.
# The project does not include a certificate. See README.md, "Code signing".
param(
    [string]$Exe = "dist\WeatherAlertMonitor.exe",
    [string]$PfxPath = "",
    [string]$Thumbprint = "",
    [string]$TimestampUrl = "http://timestamp.digicert.com"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path $Exe)) {
    $candidate = Join-Path $root $Exe
    if (Test-Path $candidate) { $Exe = $candidate }
}
if (-not (Test-Path $Exe)) {
    Write-Error "Exe not found: $Exe"
    exit 1
}

$signtool = $null
$command = Get-Command signtool.exe -ErrorAction SilentlyContinue
if ($command) { $signtool = $command.Source }
if (-not $signtool) {
    $kits = "${env:ProgramFiles(x86)}\Windows Kits\10\bin"
    if (Test-Path $kits) {
        $found = Get-ChildItem $kits -Recurse -Filter signtool.exe -ErrorAction SilentlyContinue |
            Where-Object { $_.FullName -match '\\x64\\' } |
            Sort-Object FullName -Descending | Select-Object -First 1
        if ($found) { $signtool = $found.FullName }
    }
}
if (-not $signtool) {
    Write-Error "signtool.exe not found. Install the Windows SDK."
    exit 1
}

if ($Thumbprint) {
    & $signtool sign /fd SHA256 /tr $TimestampUrl /td SHA256 /sha1 $Thumbprint $Exe
} elseif ($PfxPath) {
    if (-not (Test-Path $PfxPath)) {
        Write-Error "Certificate not found: $PfxPath"
        exit 1
    }
    $secure = Read-Host -AsSecureString "Certificate password"
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    $plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
    try {
        & $signtool sign /fd SHA256 /tr $TimestampUrl /td SHA256 /f $PfxPath /p $plain $Exe
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
        $plain = $null
    }
} else {
    Write-Host "No certificate given. Pass -Thumbprint or -PfxPath."
    exit 2
}

if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $signtool verify /pa /v $Exe
Get-AuthenticodeSignature $Exe | Format-List Status, StatusMessage, SignerCertificate
