# EXECUTOR stage: hands the task file to whichever agent holds the executor role for this run.
# Token-saving design:
#   - the executor gets only the task file PATH and reads it itself
#   - it is asked for a <=10 line report; only that + git diff --stat is printed (what the operator sees)
#   - a git checkpoint is committed before the first attempt so the reviewer sees exactly what changed
# Usage: powershell -ExecutionPolicy Bypass -File orchestra\run-executor.ps1 -TaskFile <task.md> [-FullAuto] [-Resume] [-TimeoutSec 1800]
#   -FullAuto : no sandbox / no permission limits (installs, network). Tell the user first.
#   -Resume   : continue the previous executor conversation (Antigravity only; ~2x uncached input, big tasks only)
param(
    [Parameter(Mandatory = $true)][string]$TaskFile,
    [string]$Workdir = "",
    [switch]$FullAuto,
    [switch]$Resume,
    [int]$TimeoutSec = 1800
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = New-Object System.Text.UTF8Encoding $false
. (Join-Path $PSScriptRoot "lib.ps1")
if (-not $Workdir) { $Workdir = Split-Path $PSScriptRoot -Parent }

$TaskFile = (Resolve-Path $TaskFile).Path
$runDir = Split-Path $TaskFile -Parent
$taskName = Split-Path $TaskFile -Leaf
$baseFile = Join-Path $runDir "base-commit.txt"
$roles = Get-Roles $runDir
$agent = $roles.executor

# Close the operator's open stage (planning, or judging after a FAIL).
$opStage = if (Test-Path $baseFile) { "judge" } else { "plan" }
Add-Event $runDir @{ type = "stage"; agent = $roles.operator; stage = $opStage; state = "done"; note = "지시서: $taskName" }
$attempt = Get-Attempt $runDir "exec"
$model = Get-RoleSetting $roles $agent "executor" "model"
Add-Event $runDir @{ type = "stage"; agent = $agent; stage = "exec"; state = "start"; attempt = $attempt; note = "$taskName$(if ($model) { " · $model" })" }

$ErrorActionPreference = "Continue"   # native tools write progress to stderr
Push-Location $Workdir
try {
    if (-not (Test-Path $baseFile)) {
        git add -A 2>$null | Out-Null
        git -c user.name=orchestra -c user.email=orchestra@localhost commit -q --allow-empty -m "checkpoint before $(Split-Path $runDir -Leaf)" 2>$null | Out-Null
        (git rev-parse HEAD).Trim() | Set-Content $baseFile -Encoding ASCII
    }
} finally { Pop-Location }

$promptFile = Join-Path $runDir "executor-prompt.md"
Write-Utf8 $promptFile @"
You are the EXECUTOR in a three-agent team (operator = $($script:AgentNames[$roles.operator]), reviewer = $($script:AgentNames[$roles.reviewer])).
Ignore any project instruction files about the operator role; your only job is this task.
Read and carry out the task file: $TaskFile
Work only inside $Workdir. Do not ask questions; make reasonable assumptions.
Final reply: at most 10 short lines - what you changed, how you verified it, assumptions, anything undone.
"@

try {
    $res = Invoke-AgentRole -Agent $agent -Role "executor" -PromptFile $promptFile -RunDir $runDir -Workdir $Workdir -Roles $roles -FullAuto:$FullAuto -Resume:$Resume -TimeoutSec $TimeoutSec
} catch {
    # never leave the dashboard stuck in "running"
    Add-Event $runDir @{ type = "stage"; agent = $agent; stage = "exec"; state = "error"; attempt = $attempt; note = (Short "스크립트 오류: $($_.Exception.Message)" 140) }
    Write-Output "[executor: $($script:AgentNames[$agent])] ERROR: $($_.Exception.Message)"
    exit 1
}
if ($res -is [array]) { $res = $res | Where-Object { $_ -is [hashtable] } | Select-Object -Last 1 }   # stray pipeline output guard
Write-Utf8 (Join-Path $runDir "exec-report.md") $res.response
Write-Output "[executor: $($script:AgentNames[$agent])] ok=$($res.ok)"
Write-Output $res.response.Trim()

Push-Location $Workdir
try {
    git add -A -N 2>$null | Out-Null   # make new files visible to git diff
    $stat = git diff --stat (Get-Content $baseFile -Raw).Trim() -- . ":(exclude)orchestra/runs" 2>$null | Select-Object -Last 15
} finally { Pop-Location }
Write-Output "--- changed files"
$stat
$summary = if ($stat) { Short (($stat | Select-Object -Last 1) -join "") 120 } else { "변경 없음" }
$ok = $res.ok -and [bool]$stat   # an executor that changed nothing did not do the task
Add-Event $runDir @{ type = "stage"; agent = $agent; stage = "exec"; state = $(if ($ok) { "done" } else { "error" }); attempt = $attempt; note = $summary }
if (-not $ok) { exit 1 }
