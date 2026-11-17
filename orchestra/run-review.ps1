# REVIEWER stage: whichever agent holds the reviewer role checks ONLY the diff since the run's checkpoint,
# read-only. The diff is inlined in the prompt so the reviewer doesn't have to explore the workspace.
# Only the verdict/issues are printed (what the operator sees). PASS closes the run.
# Usage: powershell -ExecutionPolicy Bypass -File orchestra\run-review.ps1 -TaskFile <task.md> [-MaxInlineDiffKB 60]
param(
    [Parameter(Mandatory = $true)][string]$TaskFile,
    [string]$Workdir = "",
    [int]$MaxInlineDiffKB = 60,
    [int]$TimeoutSec = 900
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = New-Object System.Text.UTF8Encoding $false
. (Join-Path $PSScriptRoot "lib.ps1")
if (-not $Workdir) { $Workdir = Split-Path $PSScriptRoot -Parent }

$TaskFile = (Resolve-Path $TaskFile).Path
$runDir = Split-Path $TaskFile -Parent
$baseFile = Join-Path $runDir "base-commit.txt"
$diffFile = Join-Path $runDir "changes.diff"
if (-not (Test-Path $baseFile)) { throw "No base-commit.txt in $runDir - run run-executor.ps1 first." }
$roles = Get-Roles $runDir
$agent = $roles.reviewer

$attempt = Get-Attempt $runDir "review"
$effort = Get-RoleSetting $roles $agent "reviewer" "effort"
Add-Event $runDir @{ type = "stage"; agent = $agent; stage = "review"; state = "start"; attempt = $attempt; note = $(if ($effort) { "effort=$effort" } else { "" }) }

$ErrorActionPreference = "Continue"
Push-Location $Workdir
try {
    git add -A -N 2>$null | Out-Null
    $diff = (git diff (Get-Content $baseFile -Raw).Trim() -- . ":(exclude)orchestra/runs" 2>$null) -join "`n"
} finally { Pop-Location }
Write-Utf8 $diffFile $diff

function Finish-Review([string]$verdict, [string]$note) {
    Add-Event $runDir @{ type = "stage"; agent = $agent; stage = "review"; state = "done"; attempt = $attempt; verdict = $verdict; note = $note }
    if ($verdict -eq "PASS") {
        Add-Event $runDir @{ type = "stage"; agent = $roles.operator; stage = "judge"; state = "start"; note = "결과 확인 후 보고" }
        Add-Event $runDir @{ type = "run"; state = "done"; note = "검수 통과" }
    } else {
        Add-Event $runDir @{ type = "stage"; agent = $roles.operator; stage = "judge"; state = "start"; note = "수정 지시서 작성" }
    }
}

if (-not $diff.Trim()) {
    Finish-Review "FAIL" "변경 사항 없음"
    Write-Output "VERDICT: FAIL`nISSUES: 1. No changes were made by the executor."
    exit 1
}

$taskText = Get-Content $TaskFile -Raw -Encoding UTF8
$origTask = Join-Path $runDir "task.md"
if ((Split-Path $TaskFile -Leaf) -ne "task.md" -and (Test-Path $origTask)) {
    $taskText = (Get-Content $origTask -Raw -Encoding UTF8) + "`n`n" + $taskText   # a fix task builds on the original
}
$diffPart = if ([Text.Encoding]::UTF8.GetByteCount($diff) -le $MaxInlineDiffKB * 1024) { "Changes since checkpoint (git diff):`n$diff" }
            else { "The diff is large; read it from $diffFile (and only open other files if needed)." }

$promptFile = Join-Path $runDir "review-prompt.md"
Write-Utf8 $promptFile @"
You are the REVIEWER in a three-agent team (operator = $($script:AgentNames[$roles.operator]), executor = $($script:AgentNames[$roles.executor])).
Ignore any project instruction files about the operator role. Do NOT modify any file.
Review the changes below against the task. Open other files only when the diff is insufficient.
TASK:
$taskText

$diffPart

Reply tersely in exactly this form:
VERDICT: PASS or FAIL
ISSUES: numbered, each "file:line [high|medium|low] problem -> fix", or "none"
NOTES: at most 2 lines, or "none"
"@

Add-Event $runDir @{ type = "activity"; agent = $agent; text = "diff 검토 시작 ($([math]::Round([Text.Encoding]::UTF8.GetByteCount($diff)/1024,1)) KB)" }
$before = Get-WorkspaceFingerprint $Workdir
try {
    $res = Invoke-AgentRole -Agent $agent -Role "reviewer" -PromptFile $promptFile -RunDir $runDir -Workdir $Workdir -Roles $roles -TimeoutSec $TimeoutSec
} catch {
    Finish-Review "FAIL" (Short "검수 스크립트 오류: $($_.Exception.Message)" 140)
    Write-Output "[reviewer: $($script:AgentNames[$agent])] ERROR: $($_.Exception.Message)"
    exit 1
}
if ($res -is [array]) { $res = $res | Where-Object { $_ -is [hashtable] } | Select-Object -Last 1 }   # stray pipeline output guard
$tampered = (Get-WorkspaceFingerprint $Workdir) -ne $before

$review = "$($res.response)".Trim()
Write-Utf8 (Join-Path $runDir "review.md") $review
$verdict = if ($review -match "VERDICT:\s*PASS") { "PASS" } else { "FAIL" }
$issues = if ($review -match "(?s)ISSUES:\s*(.+?)(\r?\nNOTES:|$)") { Short $Matches[1] 140 } else { "" }
if ($tampered) {
    $verdict = "FAIL"; $issues = "검수자가 작업 폴더를 변경함 - 결과를 신뢰할 수 없음. $issues"
    Add-Event $runDir @{ type = "activity"; agent = $agent; text = "경고: 검수 중 파일이 변경됨" }
}
Finish-Review $verdict $issues

if ($review) { $review } else { Write-Output "(no review output)" }
if ($tampered) { Write-Output "WARNING: the reviewer modified the workspace during review; verdict forced to FAIL." }
Write-Output "[reviewer: $($script:AgentNames[$agent])]"
if ($verdict -ne "PASS") { exit 1 }
