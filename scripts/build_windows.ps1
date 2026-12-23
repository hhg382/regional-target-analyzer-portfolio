param(
  [string]$PythonVersion = "3.12.3",
  [string]$PythonExecutable = "python",
  [string]$NodeExecutable = "node",
  [string]$NpmCli = ""
)

$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $Root

function Get-RepoValue {
  param(
    [string]$Fallback,
    [scriptblock]$Command
  )
  try {
    $value = & $Command
    if ($value) { return (($value | Select-Object -First 1).ToString()).Trim() }
  } catch {
  }
  return $Fallback
}

function Assert-FileNonEmpty {
  param([string]$Path)
  if (-not (Test-Path $Path)) {
    throw "Missing file: $Path"
  }
  if ((Get-Item $Path).Length -le 0) {
    throw "Empty file: $Path"
  }
}

function Invoke-Npm {
  param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments)
  if ($NpmCli) {
    & $NodeExecutable $NpmCli @Arguments
  } else {
    & npm @Arguments
  }
}

& $PythonExecutable -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -e ".[dev]"

Push-Location frontend
Invoke-Npm ci
Invoke-Npm run lint
Invoke-Npm test
Invoke-Npm run typecheck
Invoke-Npm run build
Pop-Location

if (-not (Test-Path frontend\dist\index.html)) {
  throw "Frontend build output missing: frontend\dist\index.html"
}
if (Test-Path backend\app\static) { Remove-Item backend\app\static -Recurse -Force }
New-Item -ItemType Directory -Force backend\app\static | Out-Null
Copy-Item frontend\dist\* backend\app\static -Recurse -Force

& .\.venv\Scripts\python.exe -m pytest
& .\.venv\Scripts\ruff.exe check backend\app backend\tests backend\desktop_entry.py scripts
& .\.venv\Scripts\pyinstaller.exe packaging\RegionalTargetAnalyzer.spec --noconfirm --clean

New-Item -ItemType Directory -Force release | Out-Null
if (Test-Path release\RegionalTargetAnalyzer) { Remove-Item release\RegionalTargetAnalyzer -Recurse -Force }
Remove-Item release\RegionalTargetAnalyzer-portable.zip -ErrorAction SilentlyContinue
Remove-Item release\RegionalTargetAnalyzer-Setup.exe -ErrorAction SilentlyContinue
Remove-Item release\SHA256SUMS.txt -ErrorAction SilentlyContinue
Remove-Item release\BUILD_REPORT.md -ErrorAction SilentlyContinue
Copy-Item dist\RegionalTargetAnalyzer release\RegionalTargetAnalyzer -Recurse -Force

Compress-Archive -Path release\RegionalTargetAnalyzer -DestinationPath release\RegionalTargetAnalyzer-portable.zip -Force
Assert-FileNonEmpty "release\RegionalTargetAnalyzer\RegionalTargetAnalyzer.exe"
Assert-FileNonEmpty "release\RegionalTargetAnalyzer-portable.zip"

$exeHash = (Get-FileHash release\RegionalTargetAnalyzer\RegionalTargetAnalyzer.exe -Algorithm SHA256).Hash
$zipHash = (Get-FileHash release\RegionalTargetAnalyzer-portable.zip -Algorithm SHA256).Hash
@(
  "$exeHash  release/RegionalTargetAnalyzer/RegionalTargetAnalyzer.exe"
  "$zipHash  release/RegionalTargetAnalyzer-portable.zip"
) | Set-Content release\SHA256SUMS.txt -Encoding ascii

$gitSha = Get-RepoValue -Fallback $env:GITHUB_SHA -Command { git rev-parse HEAD }
$gitBranch = Get-RepoValue -Fallback $env:GITHUB_REF_NAME -Command { git branch --show-current }
$runner = if ($env:RUNNER_OS) { "$env:RUNNER_OS $env:ImageOS" } else { "local Windows" }
$pythonActual = (& .\.venv\Scripts\python.exe --version).Trim()
$nodeActual = (& $NodeExecutable --version).Trim()
$npmActual = if ($NpmCli) {
  (& $NodeExecutable $NpmCli --version).Trim()
} else {
  (npm --version).Trim()
}
$exeSize = (Get-Item release\RegionalTargetAnalyzer\RegionalTargetAnalyzer.exe).Length
$zipSize = (Get-Item release\RegionalTargetAnalyzer-portable.zip).Length

@"
# Build Report

Build time: $(Get-Date -Format o)
Git commit SHA: $gitSha
Git branch: $gitBranch
Windows runner: $runner
Requested Python version: $PythonVersion
Python version: $pythonActual
Node version: $nodeActual
npm version: $npmActual

## Build Checks

Python venv: passed
Python dependencies: passed
Backend pytest: passed
Backend ruff: passed
Frontend npm ci: passed
Frontend lint: passed
Frontend unit test: passed
Frontend typecheck: passed
Frontend production build: passed
PyInstaller onedir: passed

## Artifacts

EXE path: release/RegionalTargetAnalyzer/RegionalTargetAnalyzer.exe
EXE size: $exeSize
EXE SHA-256: $exeHash
Portable ZIP path: release/RegionalTargetAnalyzer-portable.zip
Portable ZIP size: $zipSize
Portable ZIP SHA-256: $zipHash
Installer path: pending
Installer SHA-256: pending

Public data credentials are split:

- MOIS_EXACT_AGE_SERVICE_KEY
- MOIS_POPULATION_SERVICE_KEY
- SEMAS_BUSINESS_SERVICE_KEY

No API secrets are required for fixture smoke build.

Final result: executable and portable ZIP built; installer and smoke test pending.
"@ | Set-Content release\BUILD_REPORT.md -Encoding utf8

Write-Host "Built release\RegionalTargetAnalyzer\RegionalTargetAnalyzer.exe"
