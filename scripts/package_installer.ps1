$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $Root

function Assert-FileNonEmpty {
  param([string]$Path)
  if (-not (Test-Path $Path)) {
    throw "Missing file: $Path"
  }
  if ((Get-Item $Path).Length -le 0) {
    throw "Empty file: $Path"
  }
}

if (-not (Test-Path release\RegionalTargetAnalyzer\RegionalTargetAnalyzer.exe)) {
  throw "RegionalTargetAnalyzer.exe not found. Run scripts\build_windows.ps1 first."
}

$iscc = Get-Command ISCC.exe -ErrorAction SilentlyContinue
if (-not $iscc) {
  throw "ISCC.exe not found. Install Inno Setup and add it to PATH."
}

& $iscc.Source /Qp packaging\installer.iss
Assert-FileNonEmpty "release\RegionalTargetAnalyzer-Setup.exe"

$installerHash = (Get-FileHash release\RegionalTargetAnalyzer-Setup.exe -Algorithm SHA256).Hash
"$installerHash  release/RegionalTargetAnalyzer-Setup.exe" | Add-Content release\SHA256SUMS.txt -Encoding ascii
$installerSize = (Get-Item release\RegionalTargetAnalyzer-Setup.exe).Length

@(
  ""
  "## Installer"
  ""
  "Inno Setup: passed"
  "Installer path: release/RegionalTargetAnalyzer-Setup.exe"
  "Installer size: $installerSize"
  "Installer SHA-256: $installerHash"
  "Final result: executable, portable ZIP, and installer built; smoke test pending."
) | Add-Content release\BUILD_REPORT.md -Encoding utf8

Write-Host "Built release\RegionalTargetAnalyzer-Setup.exe"
