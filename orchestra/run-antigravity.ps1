# Executor: hands a task file to the Antigravity CLI (agy).
# Token-saving design:
#   - prompt only carries the task file PATH; agy reads it itself
#   - agy is asked for a <=10 line report; only that + a git diff --stat is printed (what Claude sees)
#   - a git checkpoint is committed before the first attempt so the reviewer sees exactly what changed
#   - -Resume continues the previous agy conversation (measured: ~2x uncached input, use only for big tasks)
# Live progress (tool steps, tokens) is streamed to events.jsonl for the dashboard.
# Usage: powershell -ExecutionPolicy Bypass -File orchestra\run-antigravity.ps1 -TaskFile <task.md> [-Resume] [-FullAuto] [-Model <id>] [-TimeoutSec 1800]
param(
    [Parameter(Mandatory = $true)][string]$TaskFile,
    [string]$Workdir = "",
    [switch]$Resume,
    [switch]$FullAuto,
    [string]$Model = "gemini-3.8-flash-medium",
    [int]$TimeoutSec = 1800
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $here "lib.ps1")
if (-not $Workdir) { $Workdir = Split-Path $here -Parent }

$TaskFile = (Resolve-Path $TaskFile).Path
$runDir = Split-Path $TaskFile -Parent
$taskName = Split-Path $TaskFile -Leaf
$convFile = Join-Path $runDir "agy-conversation.txt"
$baseFile = Join-Path $runDir "base-commit.txt"
$reportFile = Join-Path $runDir "exec-report.md"

# Close the operator's open stage (planning, or judging after a FAIL).
$opStage = if (Test-Path $baseFile) { "judge" } else { "plan" }
Add-Event $runDir @{ type = "stage"; agent = "claude"; stage = $opStage; state = "done"; note = "지시서: $taskName" }
$attempt = Get-Attempt $runDir "antigravity"
Add-Event $runDir @{ type = "stage"; agent = "antigravity"; stage = "exec"; state = "start"; attempt = $attempt; note = "$taskName · $Model" }

$ErrorActionPreference = "Continue"   # native tools write progress to stderr
Push-Location $Workdir
try {
    $git = @("-c", "user.name=orchestra", "-c", "user.email=orchestra@localhost")
    if (-not (Test-Path $baseFile)) {
        git add -A 2>$null | Out-Null
        git @git commit -q --allow-empty -m "checkpoint before $(Split-Path $runDir -Leaf)" 2>$null | Out-Null
        (git rev-parse HEAD).Trim() | Set-Content $baseFile -Encoding ASCII
    }

    $prompt = @"
You are the EXECUTOR (operator = Claude, reviewer = Codex). Read and carry out the task file: $TaskFile
Work only inside $Workdir. Do not ask questions; make reasonable assumptions.
Final reply: at most 10 short lines - what you changed, how you verified it, assumptions, anything undone.
"@
    $agyArgs = @("-p", $prompt, "--output-format", "stream-json", "--print-timeout", "$($TimeoutSec)s", "--add-dir", $Workdir, "--dangerously-skip-permissions")
    if (-not $FullAuto) { $agyArgs += "--sandbox" }
    if ($Model) { $agyArgs += @("--model", $Model) }
    if ($Resume -and (Test-Path $convFile)) { $agyArgs += @("--conversation", (Get-Content $convFile -Raw).Trim()) }

    $script:result = $null
    & agy @agyArgs 2>$null | ForEach-Object {
        try { $ev = $_ | ConvertFrom-Json } catch { return }
        if ($ev.event -eq "init" -and $ev.conversation_id) { $ev.conversation_id | Set-Content $convFile -Encoding ASCII }
        elseif ($ev.event -eq "step_update") {
            $s = $ev.step_update
            if ($s.step_type -eq "tool" -and $s.state -eq "ACTIVE") {
                $detail = ""
                if ($s.tool_info -and $s.tool_info.parameters) {
                    foreach ($p in $s.tool_info.parameters.PSObject.Properties) { if ($p.Value -is [string] -and $p.Value) { $detail = $p.Value; break } }
                }
                Add-Event $runDir @{ type = "activity"; agent = "antigravity"; text = (Short "$($s.tool_name): $detail") }
            }
            if ($s.usage) {
                $u = $s.usage
                Add-Event $runDir @{ type = "usage"; agent = "antigravity"; input = [int]$u.input_tokens; cached = [int]$u.cache_read_tokens; output = ([int]$u.output_tokens + [int]$u.thinking_tokens) }
            }
        }
        elseif ($ev.event -eq "result") { $script:result = $ev.result }
    }
    $code = $LASTEXITCODE
    $res = $script:result

    if ($res) {
        if ($res.conversation_id) { $res.conversation_id | Set-Content $convFile -Encoding ASCII }
        $res.response | Set-Content $reportFile -Encoding UTF8
        Write-Output "[antigravity] status=$($res.status) exit=$code tokens=$($res.usage.total_tokens)"
        Write-Output $res.response.Trim()
        $ok = ($res.status -eq "SUCCESS")
    } else {
        Write-Output "[antigravity] exit=$code (no result event)"
        $ok = $false
    }

    git add -A -N 2>$null | Out-Null   # make new files visible to git diff
    $stat = git diff --stat (Get-Content $baseFile -Raw).Trim() -- . ":(exclude)orchestra/runs" 2>$null | Select-Object -Last 15
    Write-Output "--- changed files"
    $stat
    $summary = if ($stat) { Short (($stat | Select-Object -Last 1) -join "") 120 } else { "변경 없음" }
    Add-Event $runDir @{ type = "stage"; agent = "antigravity"; stage = "exec"; state = $(if ($ok) { "done" } else { "error" }); attempt = $attempt; note = $summary }
} finally { Pop-Location }
exit $code
