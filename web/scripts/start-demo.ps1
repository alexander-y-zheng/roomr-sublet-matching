<#
.SYNOPSIS
  Starts the Roomr demo in one command: builds the React client if web/client/dist is missing or
  older than its sources, resets the database to a preset (LIVE by default) and starts the server
  on http://localhost:8000 (web/CLAUDE.md section 11, S10).

.EXAMPLE
  # from the repo root (roomr-sublet-matching), in Windows PowerShell:
  powershell -ExecutionPolicy Bypass -File web\scripts\start-demo.ps1

.EXAMPLE
  # start from the backup preset instead (root CLAUDE.md L14)
  powershell -ExecutionPolicy Bypass -File web\scripts\start-demo.ps1 -Scenario LIVE_BACKUP

.EXAMPLE
  # smoke test on a temporary database: build if needed, start the server, check it, stop it
  powershell -ExecutionPolicy Bypass -File web\scripts\start-demo.ps1 -Check

.NOTES
  Stop the server with Ctrl+C. Nothing here needs the network: the Python virtualenv (and, to
  build, the client's packages) must already be installed (web/DEMO_SCRIPT.md, "Install once").
#>
param(
    # The preset to load before serving (erases demo\demo.db). See config.SCENARIOS.
    [string]$Scenario = "LIVE",
    [int]$Port = 8000,
    # Build the client even when dist\ looks current.
    [switch]$Rebuild,
    # Keep the database as it is (no reset); for restarting after a crash mid-demo.
    [switch]$NoReset,
    # Start on a temporary database, check /api/health and the admin page, then stop (for testing
    # this script; demo\demo.db and the uploads are not touched).
    [switch]$Check
)

# Continue, not Stop: npm and uvicorn write normal progress to stderr, which Windows PowerShell 5.1
# would turn into a terminating error under Stop.
$ErrorActionPreference = "Continue"
$OutputEncoding = New-Object System.Text.UTF8Encoding $false
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
$env:npm_config_update_notifier = "false"  # npm would otherwise look for its own updates online

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$ClientDir = Join-Path $RepoRoot "web\client"
$DistIndex = Join-Path $ClientDir "dist\index.html"
$RunPy = Join-Path $RepoRoot "web\api\run.py"
$Python = Join-Path $RepoRoot "demo\.venv\Scripts\python.exe"

function Write-Step([string]$Text) { Write-Host "[start-demo] $Text" -ForegroundColor Cyan }
function Stop-WithError([string]$Text, [string]$Next) {
    Write-Host "[start-demo] $Text" -ForegroundColor Red
    if ($Next) { Write-Host "             Next: $Next" -ForegroundColor Yellow }
    exit 1
}
function Get-Listener([int]$P) {
    Get-NetTCPConnection -LocalPort $P -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
}

# 1. What has to be installed already (no network on demo day).
if (-not (Test-Path $Python)) {
    Stop-WithError "No Python virtualenv at demo\.venv." "cd demo; python -m venv .venv; .venv\Scripts\python -m pip install -r requirements.txt -r ..\web\api\requirements.txt"
}

# 2. One server per database: the demo and the Streamlit backup both use demo\demo.db, and a second
# server would reset it under the running one. They are found by their command lines, on any port
# and even while busy; a server started with its own --db (the e2e server, -Check) doesn't count.
if (-not $Check) {
    $running = Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -and ($_.CommandLine -notmatch '--db' -or $_.CommandLine -match 'demo[\\/]demo\.db') }
    $roomr = $running | Where-Object { $_.CommandLine -match 'web[\\/]api[\\/]run\.py' } | Select-Object -First 1
    if ($roomr) {
        Stop-WithError "Roomr is already running on demo\demo.db (process $($roomr.ProcessId))." "Use the windows that are open, or stop it first (Ctrl+C in its shell, or Stop-Process -Id $($roomr.ProcessId))."
    }
    $streamlit = $running | Where-Object { $_.CommandLine -match 'streamlit' } | Select-Object -First 1
    if ($streamlit) {
        Stop-WithError "The Streamlit backup is running (process $($streamlit.ProcessId)) and uses the same database." "Stop it first (Ctrl+C in its shell, or Stop-Process -Id $($streamlit.ProcessId))."
    }
}
$busy = Get-Listener $Port
if ($busy) {
    Stop-WithError "Port $Port is in use by another program (process $($busy.OwningProcess))." "Stop that program, or pass -Port 8001 and use that port in the window URLs."
}

# 3. Build the client when dist\ is missing or older than any of its sources.
$sources = @("src", "public") | ForEach-Object { Get-ChildItem -LiteralPath (Join-Path $ClientDir $_) -Recurse -File -ErrorAction SilentlyContinue }
$sources += @("index.html", "package.json", "package-lock.json", "vite.config.ts", "tsconfig.json") |
    ForEach-Object { Get-Item -LiteralPath (Join-Path $ClientDir $_) -ErrorAction SilentlyContinue }
$newest = ($sources | Measure-Object -Property LastWriteTime -Maximum).Maximum
$stale = $Rebuild -or -not (Test-Path $DistIndex) -or ((Get-Item $DistIndex).LastWriteTime -lt $newest)
if ($stale) {
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
        Stop-WithError "The client needs a build, and npm is not on PATH." "Install Node.js 22 LTS, then open a new shell."
    }
    if (-not (Test-Path (Join-Path $ClientDir "node_modules"))) {
        Stop-WithError "The client needs a build, and its packages are not installed (web\client\node_modules)." "cd web\client; npm ci"
    }
    Write-Step "Building the client (web\client\dist)..."
    Push-Location $ClientDir
    & npm run build
    $built = $LASTEXITCODE
    Pop-Location
    if ($built -ne 0) {
        # The build type-checks first and empties dist\ only after that passes, so a type error
        # leaves the last good build in place.
        if (-not (Test-Path $DistIndex)) {
            Stop-WithError "The client build failed (exit $built) and there is no earlier build." "Read the errors above; the Streamlit backup still works (web\DEMO_SCRIPT.md)."
        }
        Write-Host "[start-demo] The client build failed (exit $built); serving the previous build in web\client\dist." -ForegroundColor Yellow
    }
} else {
    Write-Step "The client build is current (web\client\dist)."
}

# 4. Reset to the preset and serve. run.py loads the preset, preloads the models and starts uvicorn
# on 127.0.0.1 only.
$serverArgs = @($RunPy, "--port", "$Port")
if (-not $NoReset) { $serverArgs += @("--scenario", $Scenario) }
$base = "http://localhost:$Port"

if ($Check) {
    $logDir = Join-Path ([System.IO.Path]::GetTempPath()) "roomr-start-demo"
    New-Item -ItemType Directory -Force $logDir | Out-Null
    $out = Join-Path $logDir "server.out.log"
    $err = Join-Path $logDir "server.err.log"
    # Its own database and uploads folder, as the e2e server has: the demo's are never touched.
    $serverArgs += @("--db", (Join-Path $logDir "check.db"))
    $uploadsBefore = $env:ROOMR_UPLOADS_DIR
    $env:ROOMR_UPLOADS_DIR = Join-Path $logDir "uploads"
    Write-Step "Check: starting the server on port $Port with a temporary database (logs in $logDir)..."
    $proc = Start-Process -FilePath $Python -ArgumentList ($serverArgs | ForEach-Object { '"{0}"' -f $_ }) -PassThru -NoNewWindow `
        -RedirectStandardOutput $out -RedirectStandardError $err
    $ok = $false
    $problem = "the server did not answer within 90 s"
    try {
        $deadline = (Get-Date).AddSeconds(90)
        while ((Get-Date) -lt $deadline -and -not $proc.HasExited) {
            try {
                $health = Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 "$base/api/health" | Select-Object -ExpandProperty Content | ConvertFrom-Json
                $page = Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 "$base/?role=admin"
                $expected = if ($NoReset) { $health.top.scenario } else { $Scenario }
                if (-not $health.ok) { $problem = "/api/health says: $($health.message) $($health.next_step)"; break }
                if ($health.top.scenario -ne $expected) { $problem = "the scenario is '$($health.top.scenario)', not '$expected'"; break }
                if ($page.Content -notmatch 'id="root"') { $problem = "/?role=admin did not return the client"; break }
                Write-Step "Check passed: scenario $($health.top.scenario), $($health.top.mode_label), the client is served at $base/?role=admin"
                $ok = $true
                break
            } catch {
                Start-Sleep -Milliseconds 500
            }
        }
        if ($proc.HasExited -and -not $ok) { $problem = "the server exited (code $($proc.ExitCode)); see $err" }
    } finally {
        if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue }
        $proc.WaitForExit(10000) | Out-Null
        $env:ROOMR_UPLOADS_DIR = $uploadsBefore  # in case the script was run in this shell with &
    }
    if (-not $ok) { Stop-WithError "Check failed: $problem." "Read $err." }
    if (Get-Listener $Port) {
        Stop-WithError "Check passed, but port $Port is still held after stopping the server." "Get-NetTCPConnection -LocalPort $Port"
    }
    Write-Step "Server stopped; port $Port is free."
    exit 0
}

Write-Step "Starting Roomr ($(if ($NoReset) { 'no reset' } else { "scenario $Scenario" })). Open the admin window first:"
foreach ($role in @("admin", "sublessor", "subletter", "landlord")) { Write-Host "    $base/?role=$role" }
Write-Step "Press Ctrl+C to stop."
& $Python @serverArgs
exit $LASTEXITCODE
