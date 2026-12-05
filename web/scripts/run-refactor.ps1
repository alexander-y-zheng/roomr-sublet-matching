<#
.SYNOPSIS
  Runs the Roomr React refactor unattended: one headless Claude Code session per section
  of web/PROGRESS.md, each following the protocol in web/CLAUDE.md section 10.

.EXAMPLE
  # from the repo root (roomr-sublet-matching), in Windows PowerShell:
  powershell -ExecutionPolicy Bypass -File web\scripts\run-refactor.ps1

.EXAMPLE
  # only run up to S3, and skip Tier 2 sections not started by Dec 7 noon
  powershell -ExecutionPolicy Bypass -File web\scripts\run-refactor.ps1 -StopAfter S3 -Deadline "2026-12-07 12:00"

.NOTES
  Stops when: every section is DONE, a section is BLOCKED (web/BLOCKED.md), a section fails
  twice without finishing, or you press Ctrl+C. Safe to rerun: DONE sections are skipped and an
  IN_PROGRESS section is resumed.
#>
param(
    # Tier 2 sections that haven't started by this time are skipped (S10 always runs).
    [string]$Deadline = "2026-12-07 08:00",
    # Stop after this section id (for example S3). Empty = run everything.
    [string]$StopAfter = "",
    # Optional model alias or name passed to claude --model. Empty = your default.
    [string]$Model = "",
    # Optional per-session spend cap in USD passed to claude --max-budget-usd. 0 = no cap.
    [double]$MaxBudgetUsdPerSection = 0
)

# Continue, not Stop: in Windows PowerShell 5.1, git and claude write normal progress to stderr,
# which Stop would turn into a terminating error.
$ErrorActionPreference = "Continue"
$OutputEncoding = New-Object System.Text.UTF8Encoding $false
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $RepoRoot
$ProgressFile = Join-Path $RepoRoot "web\PROGRESS.md"
$BlockedFile = Join-Path $RepoRoot "web\BLOCKED.md"
$LogDir = Join-Path $RepoRoot "web\logs"
New-Item -ItemType Directory -Force $LogDir | Out-Null
$DeadlineAt = [datetime]::Parse($Deadline)

function Write-Step([string]$Text) {
    $stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Write-Host "[$stamp] $Text" -ForegroundColor Cyan
    Add-Content -Path (Join-Path $LogDir "runner.log") -Value "[$stamp] $Text" -Encoding UTF8
}

function Get-Sections {
    # Until S0 merges, main has no web/PROGRESS.md: read the board from the S0 branch instead.
    if (Test-Path $ProgressFile) {
        $lines = Get-Content $ProgressFile -Encoding UTF8
    } else {
        $s0 = git branch --list "web/s0-*" | Select-Object -First 1
        if (-not $s0) { $s0 = git branch -r --list "origin/web/s0-*" | Select-Object -First 1 }
        $lines = @()
        if ($s0) { $lines = git show ("{0}:web/PROGRESS.md" -f $s0.Trim().TrimStart('*').Trim()) }
    }
    $rows = @()
    foreach ($line in $lines) {
        if ($line -match '^\|\s*(S\d+)\s*\|\s*(\d)\s*\|\s*([^|]+?)\s*\|\s*(\w+)\s*\|') {
            $rows += [pscustomobject]@{ Id = $Matches[1]; Tier = [int]$Matches[2]; Title = $Matches[3]; Status = $Matches[4] }
        }
    }
    if ($rows.Count -eq 0) {
        Write-Step "Could not read any sections from web/PROGRESS.md (on main or the S0 branch). Stopping."
        exit 1
    }
    return $rows
}

function Sync-Main {
    # Only fast-forwards; never discards work. A dirty tree (other than web/BLOCKED.md and logs)
    # is left for the next session to resume, as web/CLAUDE.md section 10.2 says.
    $dirty = git status --porcelain | Where-Object { $_ -notmatch 'web/BLOCKED.md' -and $_ -notmatch 'web/logs/' }
    if ($dirty) {
        Write-Step "Working tree has uncommitted changes; leaving them for the agent to resume."
        return
    }
    git fetch -q origin 2>$null | Out-Null
    # Until S0 (which adds web/ and its .gitignore entries) is merged, stay on the S0 branch:
    # switching to main would strand web/'s ignored build files as untracked noise.
    git cat-file -e origin/main:web/PROGRESS.md 2>$null
    if ($LASTEXITCODE -ne 0) { return }
    git checkout main 2>$null | Out-Null
    git pull --ff-only 2>$null | Out-Null
}

function Invoke-Section($Section, [bool]$Resume) {
    $id = $Section.Id
    $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $log = Join-Path $LogDir "$id-$stamp.jsonl"
    $mode = "Start"
    if ($Resume) { $mode = "Resume (a previous session for this section did not finish)" }

    # Plain ASCII, no double quotes: it is piped to claude on stdin.
    $prompt = @"
You are running UNATTENDED with no human available. Repository: $RepoRoot

Task: section $id ($($Section.Title)) of the Roomr React refactor. Mode: $mode.

1. Read web/CLAUDE.md in full, then the parts of the root CLAUDE.md it points you to.
2. Follow web/CLAUDE.md section 10 (the section protocol) exactly for section $id only: branch,
   plan, build with tests, run every test layer, run the review loop with a fresh reviewer
   subagent each round (up to 5 rounds), fix, open the PR, merge it to main, update
   web/PROGRESS.md and web/TRACE.md.
3. Do not start any other section. Do not ask questions: decide, and log decisions in
   web/CLAUDE.md section 14.
4. Use the stuck rule (section 10.6) if you cannot finish cleanly.
5. FOREGROUND ONLY. This headless session ends the moment you end your turn, and anything still
   running in the background is killed. Never set run_in_background on a Bash or Agent call, and
   never end your turn to wait for a test run, a server or a subagent. Run test suites in the
   foreground with a timeout of up to 600000 ms; if a suite takes longer, run it in parts (for
   example one test file at a time). Run each reviewer subagent in the foreground; for two
   reviewers, put both Agent calls in the same message. End your turn only when the section
   is DONE or BLOCKED.
6. Your final line must be exactly SECTION ${id}: DONE or SECTION ${id}: BLOCKED
   (and for S10, print ALL_SECTIONS_DONE on the line before it).
"@

    $claudeArgs = @("-p", "--dangerously-skip-permissions", "--output-format", "stream-json", "--verbose")
    if ($Model -ne "") { $claudeArgs += @("--model", $Model) }
    if ($MaxBudgetUsdPerSection -gt 0) { $claudeArgs += @("--max-budget-usd", "$MaxBudgetUsdPerSection") }

    Write-Step "Starting $id ($($Section.Title)), mode: $mode. Log: $log"
    $prompt | & claude @claudeArgs | Out-File -FilePath $log -Encoding utf8
    $code = $LASTEXITCODE
    Write-Step "$id session exited with code $code"

    $tail = Get-Content $log -Tail 5 -Encoding UTF8 | Out-String
    if ($tail -match "SECTION ${id}: BLOCKED") { return "BLOCKED" }
    if ($tail -match "SECTION ${id}: DONE") { return "DONE" }
    $script:ResetAt = Get-RateLimitReset $log
    if ($null -ne $script:ResetAt) { return "RATE_LIMITED" }
    return "UNKNOWN"
}

function Get-RateLimitReset([string]$Log) {
    # The session log (stream-json) carries rate_limit_event lines. A session that ended on the
    # usage limit has a last event whose status is not "allowed", or ends with a limit message.
    # Returns the local reset time, or $null when the session did not hit the limit.
    $status = "allowed"
    $reset = $null
    foreach ($line in Get-Content $Log -Encoding UTF8) {
        if ($line -match '"type":"rate_limit_event"') {
            if ($line -match '"status":"(\w+)"') { $status = $Matches[1] }
            if ($line -match '"resetsAt":(\d+)') { $reset = [long]$Matches[1] }
        }
    }
    $tail = Get-Content $Log -Tail 3 -Encoding UTF8 | Out-String
    $limited = ($status -eq "rejected") -or ($tail -match "usage limit|limit reached|rate_limit_error|out of extra usage")
    if (-not $limited) { return $null }
    if ($null -ne $reset) { return [DateTimeOffset]::FromUnixTimeSeconds($reset).LocalDateTime }
    return (Get-Date).AddMinutes(30)
}

function Wait-ForReset {
    $until = $script:ResetAt.AddMinutes(2)
    if ($until -lt (Get-Date)) { $until = (Get-Date).AddMinutes(5) }
    $script:RateLimitWaits += 1
    if ($script:RateLimitWaits -gt 20) {
        Write-Step "Hit the usage limit more than 20 times. Stopping; rerun the script later."
        exit 4
    }
    Write-Step "Usage limit reached. Waiting until $until, then resuming the same section."
    while ((Get-Date) -lt $until) { Start-Sleep -Seconds 60 }
}

function Test-SectionBranch([string]$Id) {
    # An interrupted section has its branch (web/<id>-<slug>) even though main still says TODO.
    $pattern = "web/" + $Id.ToLower() + "-*"
    $found = git branch -a --list $pattern ("*/" + $pattern)
    return [bool]$found
}

function Get-RepoMark {
    # Changes whenever a session commits anything (any branch) or changes the working tree.
    $commits = git rev-list --all --count
    $tree = (git status --porcelain | Out-String).GetHashCode()
    return "$commits/$tree"
}

$script:ResetAt = $null
$script:RateLimitWaits = 0
$script:CurrentId = ""
$script:Attempts = 0
$script:Stalls = 0
# Per section: give up after this many sessions in a row that changed nothing, or this many in all.
$MaxStalls = 2
$MaxAttempts = 8

Write-Step "Runner started. Deadline for Tier 2: $DeadlineAt. StopAfter: '$StopAfter'."

while ($true) {
    if (Test-Path $BlockedFile) {
        Write-Step "web/BLOCKED.md exists. Stopping. Read it, fix, delete it, and rerun."
        exit 2
    }
    Sync-Main

    $sections = Get-Sections
    $next = $null
    foreach ($s in $sections) {
        if ($s.Status -eq "DONE" -or $s.Status -eq "SKIPPED") { continue }
        if ($s.Status -eq "BLOCKED") {
            Write-Step "$($s.Id) is BLOCKED in PROGRESS.md. Stopping."
            exit 2
        }
        if ($s.Tier -eq 2 -and $s.Status -eq "TODO" -and (Get-Date) -gt $DeadlineAt) {
            Write-Step "Skipping Tier 2 section $($s.Id): past the deadline and not started."
            continue
        }
        $next = $s
        break
    }

    if ($null -eq $next) {
        Write-Step "No sections left to run. All done."
        exit 0
    }

    if ($script:CurrentId -ne $next.Id) {
        $script:CurrentId = $next.Id
        $script:Attempts = 0
        $script:Stalls = 0
    }
    $resume = ($next.Status -eq "IN_PROGRESS") -or (Test-SectionBranch $next.Id)
    $markBefore = Get-RepoMark
    $script:Attempts += 1
    $result = Invoke-Section $next $resume
    if ($result -eq "RATE_LIMITED") { $script:Attempts -= 1; Wait-ForReset; continue }
    $markAfter = Get-RepoMark
    Sync-Main
    $after = (Get-Sections | Where-Object { $_.Id -eq $next.Id }).Status

    if ($result -eq "BLOCKED" -or (Test-Path $BlockedFile)) {
        Write-Step "$($next.Id) reported BLOCKED. Stopping."
        exit 2
    }
    if ($after -ne "DONE") {
        if ($markAfter -ne $markBefore) { $script:Stalls = 0 } else { $script:Stalls += 1 }
        if ($script:Stalls -ge $MaxStalls -or $script:Attempts -ge $MaxAttempts) {
            Write-Step "$($next.Id) not DONE after $($script:Attempts) sessions ($($script:Stalls) in a row with no progress; status: $after, result: $result). Stopping; see web/logs."
            exit 3
        }
        Write-Step "$($next.Id) not DONE yet (status: $after, result: $result, progress made: $($script:Stalls -eq 0)). Resuming (session $($script:Attempts + 1) of at most $MaxAttempts)."
        continue
    }
    Write-Step "$($next.Id) DONE."

    if ($StopAfter -ne "" -and $next.Id -eq $StopAfter) {
        Write-Step "Reached StopAfter=$StopAfter. Stopping."
        exit 0
    }
}
