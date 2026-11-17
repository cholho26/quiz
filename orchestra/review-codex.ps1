# Reviewer: Codex reviews ONLY the diff since the run's checkpoint, in a read-only sandbox.
# Token-saving design:
#   - the diff is inlined in the prompt, so Codex doesn't have to explore the workspace
#   - --ignore-user-config + disabled features drop the plugin/MCP/browser tool definitions
#   - low reasoning effort by default; --ephemeral (no session files)
#   - only the verdict/issues are printed (what Claude sees)
# Live progress and tokens go to events.jsonl for the dashboard. PASS closes the run.
# Usage: powershell -ExecutionPolicy Bypass -File orchestra\review-codex.ps1 -TaskFile <task.md> [-Effort low|medium|high] [-Model <id>]
param(
    [Parameter(Mandatory = $true)][string]$TaskFile,
    [string]$Workdir = "",
    [ValidateSet("low", "medium", "high")][string]$Effort = "low",
    [string]$Model = "",
    [int]$MaxInlineDiffKB = 60
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = New-Object System.Text.UTF8Encoding $false   # no BOM when piping the prompt to codex
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $here "lib.ps1")
if (-not $Workdir) { $Workdir = Split-Path $here -Parent }

$pkg = Get-AppxPackage -Name 'OpenAI.Codex'
if (-not $pkg) { throw "Codex app (OpenAI.Codex) is not installed." }
$codex = Join-Path $pkg.InstallLocation 'app\resources\codex.exe'

$TaskFile = (Resolve-Path $TaskFile).Path
$runDir = Split-Path $TaskFile -Parent
$baseFile = Join-Path $runDir "base-commit.txt"
$diffFile = Join-Path $runDir "changes.diff"
$outFile = Join-Path $runDir "review.md"
if (-not (Test-Path $baseFile)) { throw "No base-commit.txt in $runDir - run run-antigravity.ps1 first." }

$attempt = Get-Attempt $runDir "codex"
Add-Event $runDir @{ type = "stage"; agent = "codex"; stage = "review"; state = "start"; attempt = $attempt; note = "effort=$Effort" }

$ErrorActionPreference = "Continue"
Push-Location $Workdir
try {
    git add -A -N 2>$null | Out-Null
    $diff = (git diff (Get-Content $baseFile -Raw).Trim() -- . ":(exclude)orchestra/runs" 2>$null) -join "`n"
} finally { Pop-Location }
Set-Content $diffFile -Value $diff -Encoding UTF8

function Finish-Review([string]$verdict, [string]$note) {
    Add-Event $runDir @{ type = "stage"; agent = "codex"; stage = "review"; state = "done"; attempt = $attempt; verdict = $verdict; note = $note }
    if ($verdict -eq "PASS") {
        Add-Event $runDir @{ type = "stage"; agent = "claude"; stage = "judge"; state = "start"; note = "결과 확인 후 보고" }
        Add-Event $runDir @{ type = "run"; state = "done"; note = "검수 통과" }
    } else {
        Add-Event $runDir @{ type = "stage"; agent = "claude"; stage = "judge"; state = "start"; note = "수정 지시서 작성" }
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
if ([Text.Encoding]::UTF8.GetByteCount($diff) -le $MaxInlineDiffKB * 1024) {
    $diffPart = "Changes since checkpoint (git diff):`n$diff"
} else {
    $diffPart = "The diff is large; read it from $diffFile (and only open other files if needed)."
}

$prompt = @"
You are the REVIEWER (operator = Claude, executor = Antigravity). Do NOT modify anything.
Review the changes below against the task. Open other files or run read-only checks only when the diff is insufficient.
TASK:
$taskText

$diffPart

Reply tersely in exactly this form:
VERDICT: PASS or FAIL
ISSUES: numbered, each "file:line [high|medium|low] problem -> fix", or "none"
NOTES: at most 2 lines, or "none"
"@

$disable = 'apps','browser_use','browser_use_external','computer_use','image_generation','multi_agent','plugins','goals','skill_search','tool_suggest','sleep_tool','in_app_browser','remote_plugin','hooks'
$codexArgs = @("exec", "--skip-git-repo-check", "--ephemeral", "--ignore-user-config", "--json",
    "-s", "read-only", "-C", $Workdir, "-c", "model_reasoning_effort=$Effort", "-o", $outFile)
foreach ($f in $disable) { $codexArgs += @("--disable", $f) }
if ($Model) { $codexArgs += @("-m", $Model) }
$codexArgs += "-"   # prompt via stdin (avoids Windows argument-quoting/length limits)

Add-Event $runDir @{ type = "activity"; agent = "codex"; text = "diff 검토 시작 ($([math]::Round([Text.Encoding]::UTF8.GetByteCount($diff)/1024,1)) KB)" }
$prompt | & $codex @codexArgs 2>$null | ForEach-Object {
    try { $ev = $_ | ConvertFrom-Json } catch { return }
    if ($ev.type -eq "item.started" -and $ev.item.type -eq "command_execution") {
        Add-Event $runDir @{ type = "activity"; agent = "codex"; text = (Short "명령: $($ev.item.command)") }
    } elseif ($ev.type -eq "item.completed" -and $ev.item.type -eq "agent_message") {
        Add-Event $runDir @{ type = "activity"; agent = "codex"; text = "판정 작성" }
    } elseif ($ev.type -eq "turn.completed" -and $ev.usage) {
        $u = $ev.usage
        Add-Event $runDir @{ type = "usage"; agent = "codex"; input = ([int]$u.input_tokens - [int]$u.cached_input_tokens); cached = [int]$u.cached_input_tokens; output = ([int]$u.output_tokens + [int]$u.reasoning_output_tokens) }
    }
}
$code = $LASTEXITCODE

$review = if (Test-Path $outFile) { (Get-Content $outFile -Raw -Encoding UTF8).Trim() } else { "" }
$verdict = if ($review -match "VERDICT:\s*PASS") { "PASS" } else { "FAIL" }
$issues = if ($review -match "(?s)ISSUES:\s*(.+?)(\r?\nNOTES:|$)") { Short $Matches[1] 140 } else { "" }
Finish-Review $verdict $issues

if ($review) { $review } else { Write-Output "(no review output; exit=$code)" }
Write-Output "[codex exit=$code]"
exit $code
