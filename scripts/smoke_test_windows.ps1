$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $Root

function Get-FreeTcpPort {
  $listener = [System.Net.Sockets.TcpListener]::new(
    [System.Net.IPAddress]::Loopback,
    0
  )
  $listener.Start()
  try {
    return ([System.Net.IPEndPoint]$listener.LocalEndpoint).Port
  } finally {
    $listener.Stop()
  }
}

function Test-PortOpen {
  param(
    [string]$HostName,
    [int]$Port
  )
  $client = New-Object System.Net.Sockets.TcpClient
  try {
    $async = $client.BeginConnect($HostName, $Port, $null, $null)
    if (-not $async.AsyncWaitHandle.WaitOne(1000)) {
      return $false
    }
    $client.EndConnect($async)
    return $true
  } catch {
    return $false
  } finally {
    $client.Close()
  }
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

function Assert-NoTraceback {
  param([string]$Path)
  $logFiles = @()
  if (Test-Path $Path) {
    $logFiles = @(Get-ChildItem $Path -Recurse -File -Include *.log,*.txt -ErrorAction SilentlyContinue)
  }
  foreach ($file in $logFiles) {
    $matches = Select-String -Path $file.FullName -Pattern "Traceback", "Unhandled exception" -SimpleMatch -ErrorAction SilentlyContinue
    if ($matches) {
      throw "Traceback or unhandled exception found in log: $($file.FullName)"
    }
  }
  return $logFiles.Count
}

function Write-LogTail {
  param(
    [string]$Label,
    [string]$Path
  )
  if (-not (Test-Path $Path)) {
    Write-Host "$Label missing: $Path"
    return
  }
  if ((Get-Item $Path).Length -le 0) {
    Write-Host "$Label empty: $Path"
    return
  }
  Write-Host "--- $Label ($Path) ---"
  Get-Content $Path -Tail 200
}

function Get-HttpStatusFromException {
  param($ErrorRecord)
  $response = $ErrorRecord.Exception.Response
  if ($null -eq $response -or $null -eq $response.StatusCode) {
    return $null
  }
  return [int]$response.StatusCode
}

function ConvertFrom-Utf8JsonResponse {
  param($Response)
  if ($Response.RawContentStream -and $Response.RawContentStream.PSObject.Methods.Name -contains "ToArray") {
    $content = [System.Text.Encoding]::UTF8.GetString($Response.RawContentStream.ToArray())
  } else {
    $content = $Response.Content
  }
  return $content | ConvertFrom-Json
}

function Invoke-Utf8JsonRequest {
  param(
    [string]$Uri,
    [ValidateSet("Get", "Post", "Put", "Delete")]
    [string]$Method = "Get",
    [string]$Body
  )
  $parameters = @{
    Uri = $Uri
    Method = $Method
    UseBasicParsing = $true
    TimeoutSec = 30
  }
  if ($PSBoundParameters.ContainsKey("Body")) {
    $parameters.Body = [System.Text.Encoding]::UTF8.GetBytes($Body)
    $parameters.ContentType = "application/json; charset=utf-8"
  }
  $response = Invoke-WebRequest @parameters
  return ConvertFrom-Utf8JsonResponse $response
}

$exeRelative = "release\RegionalTargetAnalyzer\RegionalTargetAnalyzer.exe"
Assert-FileNonEmpty $exeRelative
$exe = (Resolve-Path $exeRelative).Path

$localAppData = [Environment]::GetFolderPath("LocalApplicationData")
if (-not $localAppData) {
  throw "LOCALAPPDATA is not available."
}
$smokeDataDir = Join-Path $localAppData "RegionalTargetAnalyzer\SmokeTest"
if (Test-Path $smokeDataDir) {
  Remove-Item $smokeDataDir -Recurse -Force
}
New-Item -ItemType Directory -Force $smokeDataDir | Out-Null
if (-not ((Resolve-Path $smokeDataDir).Path.StartsWith((Resolve-Path $localAppData).Path))) {
  throw "Smoke data directory is not under LOCALAPPDATA: $smokeDataDir"
}

$smokeLogDir = Join-Path $smokeDataDir "logs"
New-Item -ItemType Directory -Force $smokeLogDir | Out-Null
$stdoutPath = Join-Path $smokeLogDir "smoke-stdout.log"
$stderrPath = Join-Path $smokeLogDir "smoke-stderr.log"
$appLogPath = Join-Path $smokeLogDir "desktop.log"
$stopFile = Join-Path $smokeDataDir "smoke-stop.signal"
Remove-Item $stopFile -Force -ErrorAction SilentlyContinue

$smokePort = Get-FreeTcpPort
$baseUrl = "http://127.0.0.1:$smokePort"
$env:RTA_HOST = "127.0.0.1"
$env:RTA_PORT = "$smokePort"
$env:RTA_STRICT_PORT = "1"
$env:RTA_DATA_DIR = $smokeDataDir
$env:RTA_SMOKE_HEADLESS = "1"
$env:RTA_SMOKE_STOP_FILE = $stopFile

$process = $null
$normalExit = $false
$portReleased = $false
$forcedTermination = $false
$stopSignalSent = $false
$tracebackStatus = "not_checked"
try {
  $process = Start-Process `
    -FilePath $exe `
    -WorkingDirectory (Split-Path $exe -Parent) `
    -PassThru `
    -RedirectStandardOutput $stdoutPath `
    -RedirectStandardError $stderrPath
  # Acquire the native handle before exit so Windows PowerShell can read ExitCode later.
  $null = $process.Handle

  if (-not $process -or $process.HasExited) {
    throw "Executable process did not stay running."
  }

  $health = $null
  $lastHealthStatus = $null
  $lastHealthErrorType = $null
  $lastHealthErrorMessage = $null
  $healthStartedAt = Get-Date
  $healthAttempts = 0

  for ($i = 1; $i -le 60; $i++) {
    $healthAttempts = $i
    if ($process.HasExited) {
      $lastHealthErrorType = "ProcessExited"
      $lastHealthErrorMessage = "Application exited during startup."
      break
    }

    try {
      $response = Invoke-WebRequest `
        -Uri "$baseUrl/health" `
        -UseBasicParsing `
        -TimeoutSec 2
      $lastHealthStatus = [int]$response.StatusCode
      $health = ConvertFrom-Utf8JsonResponse $response

      if ($health.status -eq "ok") {
        break
      }

      $lastHealthErrorType = "UnexpectedHealthResponse"
      $lastHealthErrorMessage = $health | ConvertTo-Json -Compress
    } catch {
      $lastHealthStatus = Get-HttpStatusFromException $_
      $lastHealthErrorType = $_.Exception.GetType().FullName
      $lastHealthErrorMessage = $_.Exception.Message
    }

    Start-Sleep -Seconds 1
  }

  if (-not $health -or $health.status -ne "ok") {
    $elapsedSeconds = [math]::Round(((Get-Date) - $healthStartedAt).TotalSeconds, 1)
    $portOpen = Test-PortOpen -HostName "127.0.0.1" -Port $smokePort
    $processExited = $process.HasExited
    $exitCode = if ($processExited) { $process.ExitCode } else { "running" }
    Write-Host "Health failure diagnostics"
    Write-Host "Attempts: $healthAttempts"
    Write-Host "Elapsed seconds: $elapsedSeconds"
    Write-Host "Process exited: $processExited"
    Write-Host "Process exit code: $exitCode"
    Write-Host "Target URL: $baseUrl/health"
    Write-Host "TCP port open: $portOpen"
    Write-Host "Last HTTP status: $lastHealthStatus"
    Write-Host "Last exception type: $lastHealthErrorType"
    Write-Host "Last exception message: $lastHealthErrorMessage"
    Write-Host "stdout path: $stdoutPath"
    Write-Host "stderr path: $stderrPath"
    Write-Host "app log path: $appLogPath"
    Write-LogTail -Label "EXE stdout" -Path $stdoutPath
    Write-LogTail -Label "EXE stderr" -Path $stderrPath
    Write-LogTail -Label "App log" -Path $appLogPath
    throw "Health endpoint did not return ok. URL=$baseUrl/health"
  }

  if (-not (Test-PortOpen -HostName "127.0.0.1" -Port $smokePort)) {
    throw "Port $smokePort is not open after health check."
  }

  $resources = Invoke-Utf8JsonRequest -Uri "$baseUrl/health/resources"
  $requiredResources = @(
    "static_index",
    "static_assets",
    "population_fixture",
    "semas_fixture"
  )
  foreach ($name in $requiredResources) {
    $value = $resources.PSObject.Properties[$name].Value
    if ($true -ne $value) {
      Write-Host "--- Resource preflight diagnostic ---"
      Write-Host ($resources | ConvertTo-Json -Depth 10)
      throw "Resource preflight failed: $name=$value"
    }
  }

  $indexResponse = Invoke-WebRequest `
    -Uri "$baseUrl/" `
    -UseBasicParsing `
    -TimeoutSec 30
  $contentSecurityPolicy = [string]$indexResponse.Headers["Content-Security-Policy"]
  $requiredKakaoSources = @(
    "http://*.daumcdn.net",
    "https://*.daumcdn.net",
    "http://*.kakaocdn.net",
    "https://*.kakaocdn.net"
  )
  foreach ($requiredKakaoSource in $requiredKakaoSources) {
    if ($contentSecurityPolicy -notlike "*$requiredKakaoSource*") {
      throw "Static UI CSP is missing Kakao CDN source: $requiredKakaoSource"
    }
  }
  if ($indexResponse.Content -notmatch '<div id="root"') {
    throw "Static UI index did not return the React root."
  }
  $assetMatch = [regex]::Match($indexResponse.Content, '/assets/[^"'']+')
  if (-not $assetMatch.Success) {
    throw "Static UI index did not reference a bundled asset."
  }
  $assetResponse = Invoke-WebRequest `
    -Uri "$baseUrl$($assetMatch.Value)" `
    -UseBasicParsing `
    -TimeoutSec 30
  if ($assetResponse.StatusCode -ne 200 -or -not $assetResponse.Content) {
    throw "Static UI bundled asset was not returned."
  }

  $analysisBody = @{
    sido = "경상북도"
    sigungu = "경산시"
    dongs = @("하양읍")
    keywords = @("오토바이")
    mode = "fixture"
    resident_category = "1"
    use_extended_keywords = $false
    use_cache = $true
    force_refresh = $false
    include_naver = $false
    include_semas = $true
    include_kakao = $true
  } | ConvertTo-Json -Depth 5
  $analysis = Invoke-Utf8JsonRequest `
    -Uri "$baseUrl/api/analysis" `
    -Method Post `
    -Body $analysisBody
  if (-not $analysis.run_id) {
    throw "Fixture analysis did not return run_id."
  }
  $populationRows = @($analysis.population)
  $businesses = @($analysis.businesses)
  $steps = @($analysis.steps)
  if ($analysis.summary.business_count -le 0) {
    Write-Host "--- Fixture analysis diagnostic ---"
    Write-Host (
      $analysis |
        Select-Object run_id, summary, steps |
        ConvertTo-Json -Depth 10
    )
    throw "Fixture analysis returned no businesses."
  }
  if (-not $analysis.population -or $populationRows.Count -le 0) {
    Write-Host "--- Fixture analysis diagnostic ---"
    Write-Host (
      $analysis |
        Select-Object run_id, summary, steps |
        ConvertTo-Json -Depth 10
    )
    throw "Fixture analysis returned no population rows."
  }
  if ($populationRows.Count -ne 1) {
    Write-Host "--- Fixture population diagnostic ---"
    Write-Host ($populationRows | ConvertTo-Json -Depth 10)
    throw "Fixture population did not honor selected dong filter. Expected 1 row for 하양읍, got $($populationRows.Count)."
  }
  $fixturePopulation = $populationRows |
    Where-Object { $_.dong -eq "하양읍" } |
    Select-Object -First 1
  if (-not $fixturePopulation) {
    Write-Host "--- Fixture population diagnostic ---"
    Write-Host ($populationRows | ConvertTo-Json -Depth 10)
    throw "Fixture analysis did not return the expected 하양읍 population row."
  }
  if ($analysis.summary.total_population -ne $fixturePopulation.total_population) {
    throw "Fixture summary total_population did not match selected 하양읍 population."
  }
  $fixtureBusiness = $businesses |
    Where-Object {
      $_.admin_dong_name -eq "하양읍" -and
      $_.name -eq "예시A모터스"
    } |
    Select-Object -First 1
  if (-not $fixtureBusiness) {
    Write-Host "--- Fixture business diagnostic ---"
    Write-Host ($businesses | ConvertTo-Json -Depth 10)
    throw "Fixture analysis did not return the expected SEMAS business."
  }
  if (-not (@($fixtureBusiness.sources) -contains "SEMAS")) {
    Write-Host "--- Fixture business diagnostic ---"
    Write-Host ($fixtureBusiness | ConvertTo-Json -Depth 10)
    throw "Fixture SEMAS business did not include SEMAS source."
  }
  $naverBusiness = $businesses |
    Where-Object { @($_.sources) -contains "NAVER" } |
    Select-Object -First 1
  if ($naverBusiness) {
    Write-Host "--- Fixture business diagnostic ---"
    Write-Host ($businesses | ConvertTo-Json -Depth 10)
    throw "Fixture analysis unexpectedly returned a NAVER source."
  }
  $semasStep = $steps |
    Where-Object { $_.source -eq "SEMAS" } |
    Select-Object -First 1
  if (-not $semasStep -or $semasStep.collected_count -lt 1) {
    Write-Host "--- Fixture step diagnostic ---"
    Write-Host ($steps | ConvertTo-Json -Depth 10)
    throw "Fixture SEMAS step did not collect the expected business."
  }

  $mapKey = Invoke-Utf8JsonRequest -Uri "$baseUrl/api/map/kakao-key"
  if ($null -eq $mapKey.configured) {
    throw "Kakao map key endpoint did not return a safe configured flag."
  }

  $csv = Invoke-Utf8JsonRequest -Uri "$baseUrl/api/analysis/$($analysis.run_id)/export/csv"
  if (-not $csv.files -or $csv.files.Count -lt 3) {
    throw "CSV export did not return expected files."
  }
  foreach ($csvPath in $csv.files) {
    Assert-FileNonEmpty $csvPath
  }
  $exportDir = Join-Path $smokeDataDir "exports"
  New-Item -ItemType Directory -Force $exportDir | Out-Null
  $excelPath = Join-Path $exportDir "smoke.xlsx"
  Invoke-WebRequest `
    -Uri "$baseUrl/api/analysis/$($analysis.run_id)/export/excel" `
    -OutFile $excelPath `
    -UseBasicParsing `
    -TimeoutSec 30
  if (-not (Test-Path $excelPath) -or (Get-Item $excelPath).Length -le 0) {
    throw "Excel export file was not created."
  }
  $geojsonPath = Join-Path $exportDir "smoke.geojson"
  Invoke-WebRequest `
    -Uri "$baseUrl/api/analysis/$($analysis.run_id)/export/geojson" `
    -OutFile $geojsonPath `
    -UseBasicParsing `
    -TimeoutSec 30
  if (-not (Test-Path $geojsonPath) -or (Get-Item $geojsonPath).Length -le 0) {
    throw "GeoJSON export file was not created."
  }

  $dbPath = Join-Path $smokeDataDir "regional_target_analyzer.sqlite3"
  if (-not (Test-Path $dbPath)) {
    throw "SQLite database was not created at smoke data path."
  }
  Assert-FileNonEmpty $dbPath

  if ($process.HasExited) {
    throw "Application exited before smoke stop signal. ExitCode=$($process.ExitCode)"
  }

  Set-Content `
    -Path $stopFile `
    -Value "stop" `
    -Encoding ascii
  $stopSignalSent = $true

  if (-not $process.WaitForExit(30000)) {
    Write-Host "EXE did not exit after smoke stop signal."
    Write-LogTail -Label "EXE stdout" -Path $stdoutPath
    Write-LogTail -Label "EXE stderr" -Path $stderrPath
    Write-LogTail -Label "App log" -Path $appLogPath
    throw "Application did not exit normally after smoke stop signal."
  }
  # Windows PowerShell can leave ExitCode unset after the timed overload,
  # especially when stdout/stderr are redirected. Finalize and refresh it.
  $process.WaitForExit()
  $process.Refresh()

  if ($process.ExitCode -ne 0) {
    Write-LogTail -Label "EXE stdout" -Path $stdoutPath
    Write-LogTail -Label "EXE stderr" -Path $stderrPath
    Write-LogTail -Label "App log" -Path $appLogPath
    throw "Application exited with non-zero code: $($process.ExitCode)"
  }
  $normalExit = $true

  if (-not (Test-Path $appLogPath)) {
    throw "Desktop app log was not created: $appLogPath"
  }
  $appLogContent = Get-Content $appLogPath -Raw
  if ($appLogContent -notmatch "Smoke stop signal received") {
    Write-LogTail -Label "App log" -Path $appLogPath
    throw "Desktop app log did not record the smoke stop signal."
  }
  if ($appLogContent -notmatch "Stopping desktop server") {
    Write-LogTail -Label "App log" -Path $appLogPath
    throw "Desktop app log did not record server shutdown."
  }

  $logCount = Assert-NoTraceback -Path $smokeDataDir
  $tracebackStatus = "none found in $logCount log/text files"

  @(
    ""
    "## Windows Smoke Test"
    ""
    "Smoke time: $(Get-Date -Format o)"
    "Smoke port: $smokePort"
    "Smoke URL: $baseUrl"
    "Smoke lifecycle mode: packaged EXE headless"
    "Health: ok"
    "Resource preflight: ok"
    "Kakao CDN CSP (HTTP/HTTPS *.daumcdn.net, *.kakaocdn.net): ok"
    "Static UI: ok"
    "Fixture run: $($analysis.run_id)"
    "Business count: $($analysis.summary.business_count)"
    "Expected fixture business: 예시A모터스 / 하양읍 / SEMAS"
    "Naver sources: none"
    "Population rows: $($populationRows.Count)"
    "Population total: $($analysis.summary.total_population)"
    "CSV files: $($csv.files.Count)"
    "Excel export: created"
    "GeoJSON export: created"
    "SQLite DB: created"
    "Stop signal: received"
    "Process exit code: $($process.ExitCode)"
    "Forced termination: false"
    "Kakao key missing state: safe configured flag returned"
    "Traceback: $tracebackStatus"
    "Data dir: $smokeDataDir"
    "Log dir: $smokeLogDir"
  ) | Add-Content release\BUILD_REPORT.md -Encoding utf8
} finally {
  if ($process) {
    if (-not $process.HasExited) {
      $forcedTermination = $true
      Write-Host "Force-stopping EXE during smoke cleanup."
      Stop-Process -Id $process.Id -Force
      $process.WaitForExit(5000) | Out-Null
    }
  }
  for ($i = 0; $i -lt 10; $i++) {
    if (-not (Test-PortOpen -HostName "127.0.0.1" -Port $smokePort)) {
      $portReleased = $true
      break
    }
    Start-Sleep -Seconds 1
  }
  Remove-Item Env:\RTA_HOST -ErrorAction SilentlyContinue
  Remove-Item Env:\RTA_PORT -ErrorAction SilentlyContinue
  Remove-Item Env:\RTA_STRICT_PORT -ErrorAction SilentlyContinue
  Remove-Item Env:\RTA_DATA_DIR -ErrorAction SilentlyContinue
  Remove-Item Env:\RTA_SMOKE_HEADLESS -ErrorAction SilentlyContinue
  Remove-Item Env:\RTA_SMOKE_STOP_FILE -ErrorAction SilentlyContinue
  Remove-Item $stopFile -Force -ErrorAction SilentlyContinue
}

if ($forcedTermination) {
  throw "Application required forced termination during smoke cleanup."
}
if (-not $normalExit) {
  throw "Application did not exit normally after smoke stop signal."
}
if (-not $stopSignalSent) {
  throw "Smoke stop signal was not sent."
}
if (-not $portReleased) {
  throw "Port $smokePort was not released after application shutdown."
}

@(
  "Normal termination: ok"
  "Smoke lifecycle mode: packaged EXE headless"
  "Stop signal: received"
  "Process exit code: $($process.ExitCode)"
  "Forced termination: false"
  "Port $smokePort released: ok"
  "Final result: Windows smoke test passed."
) | Add-Content release\BUILD_REPORT.md -Encoding utf8

Write-Host "Windows smoke test passed."
