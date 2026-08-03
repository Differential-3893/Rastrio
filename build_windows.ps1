[CmdletBinding()]
param(
    [string]$Python = "python",
    [string]$OutputDirectory = "",
    [string]$ProvenanceInventory = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
if ([string]::IsNullOrWhiteSpace($OutputDirectory)) {
    $OutputDirectory = Join-Path $Root "dist/windows"
}
elseif (-not [System.IO.Path]::IsPathRooted($OutputDirectory)) {
    $OutputDirectory = Join-Path $Root $OutputDirectory
}
$OutputDirectory = [System.IO.Path]::GetFullPath($OutputDirectory)

function Invoke-CheckedPython {
    param([string[]]$Arguments)
    & $Python @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Python command failed with exit code ${LASTEXITCODE}: $($Arguments -join ' ')"
    }
}

$RuntimeJson = & $Python -c @"
import json, platform, struct, sys
print(json.dumps({
    "version": platform.python_version(),
    "platform": sys.platform,
    "machine": platform.machine(),
    "pointer_bits": struct.calcsize("P") * 8,
}))
"@
if ($LASTEXITCODE -ne 0) {
    throw "Unable to inspect the selected Python interpreter: $Python"
}
$Runtime = $RuntimeJson | ConvertFrom-Json
if ($Runtime.version -ne "3.14.6") {
    throw "Rastrio Windows builds require Python 3.14.6; found $($Runtime.version)."
}
if ($Runtime.platform -ne "win32") {
    throw "build_windows.ps1 must run on Windows; found $($Runtime.platform)."
}
if ($Runtime.pointer_bits -ne 64 -or $Runtime.machine.ToLowerInvariant() -notin @("amd64", "x86_64")) {
    throw "Rastrio Windows builds require an x64 Python process; found $($Runtime.machine)."
}

$Version = (
    & $Python -c "import pathlib, sys, tomllib; print(tomllib.loads(pathlib.Path(sys.argv[1]).read_text(encoding='utf-8'))['project']['version'])" (Join-Path $Root "pyproject.toml")
).Trim()
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($Version)) {
    throw "Unable to read the Rastrio project version."
}

$TemporaryRoot = Join-Path (
    [System.IO.Path]::GetTempPath()
) ("Rastrio-Windows-build-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $TemporaryRoot | Out-Null

$PreviousMetadataDirectory = $env:RASTRIO_WINDOWS_METADATA_DIR
$PreviousPyInstallerCache = $env:PYINSTALLER_CONFIG_DIR
$env:RASTRIO_WINDOWS_METADATA_DIR = Join-Path $TemporaryRoot "metadata"
$env:PYINSTALLER_CONFIG_DIR = Join-Path $TemporaryRoot "pyinstaller-cache"

try {
    Invoke-CheckedPython @(
        (Join-Path $Root "scripts/verify_windows_release.py"),
        "check-environment",
        $Root
    )
    Invoke-CheckedPython @(
        (Join-Path $Root "scripts/make_ico.py"),
        (Join-Path $Root "assets/Rastrio-artwork-1024.png"),
        (Join-Path $Root "assets/Rastrio.ico")
    )
    Invoke-CheckedPython @(
        (Join-Path $Root "scripts/make_ico.py"),
        (Join-Path $Root "assets/Rastrio-artwork-1024.png"),
        (Join-Path $Root "assets/Rastrio.ico"),
        "--check"
    )

    $BuildDirectory = Join-Path $TemporaryRoot "build"
    $DistDirectory = Join-Path $TemporaryRoot "dist"
    Invoke-CheckedPython @(
        "-m", "PyInstaller",
        "--clean",
        "--noconfirm",
        "--log-level", "WARN",
        "--workpath", $BuildDirectory,
        "--distpath", $DistDirectory,
        (Join-Path $Root "Rastrio-Windows.spec")
    )

    $Bundle = Join-Path $DistDirectory "Rastrio"
    $BundleReport = Join-Path $TemporaryRoot "bundle-verification-report.json"
    Invoke-CheckedPython @(
        (Join-Path $Root "scripts/verify_windows_release.py"),
        "check-bundle",
        $Root,
        $Bundle,
        "--version", $Version,
        "--run-self-test",
        "--report", $BundleReport
    )

    New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null
    $Archive = Join-Path $OutputDirectory "Rastrio-$Version-Windows-x64.zip"
    $Checksum = Join-Path $OutputDirectory "SHA256SUMS.txt"
    $VerificationReport = Join-Path $OutputDirectory "windows-verification-report.json"
    Get-ChildItem -LiteralPath $OutputDirectory -File | Where-Object {
        $_.Name -like "Rastrio-*-Windows-x64.zip" -or
        $_.Name -in @(
            "SHA256SUMS.txt",
            "WINDOWS_WHEELHOUSE_SHA256SUMS.txt",
            "windows-verification-report.json"
        )
    } | Remove-Item -Force

    Invoke-CheckedPython @(
        (Join-Path $Root "scripts/verify_windows_release.py"),
        "create-archive",
        $Bundle,
        $Archive,
        "--version", $Version
    )
    Invoke-CheckedPython @(
        (Join-Path $Root "scripts/verify_windows_release.py"),
        "check-archive",
        $Root,
        $Archive,
        "--version", $Version,
        "--run-self-test",
        "--report", $VerificationReport
    )
    Invoke-CheckedPython @(
        (Join-Path $Root "scripts/verify_windows_release.py"),
        "write-checksum",
        $Archive,
        $Checksum
    )

    if (-not [string]::IsNullOrWhiteSpace($ProvenanceInventory)) {
        $ResolvedInventory = [System.IO.Path]::GetFullPath($ProvenanceInventory)
        if (-not (Test-Path -LiteralPath $ResolvedInventory -PathType Leaf)) {
            throw "Wheelhouse provenance inventory does not exist: $ResolvedInventory"
        }
        Copy-Item -LiteralPath $ResolvedInventory `
            -Destination (Join-Path $OutputDirectory "WINDOWS_WHEELHOUSE_SHA256SUMS.txt") `
            -Force
    }

    Write-Host "Windows release candidate built and verified:"
    Write-Host "  $Archive"
    Write-Host "  $Checksum"
    Write-Host "  $VerificationReport"
}
finally {
    if ($null -eq $PreviousMetadataDirectory) {
        Remove-Item Env:RASTRIO_WINDOWS_METADATA_DIR -ErrorAction SilentlyContinue
    }
    else {
        $env:RASTRIO_WINDOWS_METADATA_DIR = $PreviousMetadataDirectory
    }
    if ($null -eq $PreviousPyInstallerCache) {
        Remove-Item Env:PYINSTALLER_CONFIG_DIR -ErrorAction SilentlyContinue
    }
    else {
        $env:PYINSTALLER_CONFIG_DIR = $PreviousPyInstallerCache
    }
    Remove-Item -LiteralPath $TemporaryRoot -Recurse -Force -ErrorAction SilentlyContinue
}
