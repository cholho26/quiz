# Reviewer: Codex reviews ONLY the diff since the run's checkpoint, in a read-only sandbox.
# Token-saving design:
#   - the diff is inlined in the prompt, so Codex doesn't have to explore the workspace
#   - --ignore-user-config + disabled features drop the plugin/MCP/browser tool definitions
#   - low reasoning effort by default; --ephemeral (no session files)
#   - only the verdict/issues are printed (what Claude sees); token usage goes to usage.log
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
if (-not $Workdir) { $Workdir = Split-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) -Parent }

$pkg = Get-AppxPackage -Name 'OpenAI.Codex'
if (-not $pkg) { throw "Codex app (OpenAI.Codex) is not installed." }
$codex = Join-Path $pkg.InstallLocation 'app\resources\codex.exe'

$TaskFile = (Resolve-Path $TaskFile).Path
$runDir = Split-Path $TaskFile -Parent
$baseFile = Join-Path $runDir "base-commit.txt"
$diffFile = Join-Path $runDir "changes.diff"
$outFile = Join-Path $runDir "review.md"
$usageLog = Join-Path $runDir "usage.log"
if (-not (Test-Path $baseFile)) { throw "No base-commit.txt in $runDir - run run-antigravity.ps1 first." }

$ErrorActionPreference = "Continue"
Push-Location $Workdir
try {
    git add -A -N 2>$null | Out-Null
    $diff = (git diff (Get-Content $baseFile -Raw).Trim() -- . ":(exclude)orchestra/runs" 2>$null) -join "`n"
} finally { Pop-Location }
Set-Content $diffFile -Value $diff -Encoding UTF8

if (-not $diff.Trim()) { Write-Output "VERDICT: FAIL`nISSUES: 1. No changes were made by the executor."; exit 1 }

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

$events = $prompt | & $codex @codexArgs 2>$null
$code = $LASTEXITCODE

$in = 0; $cached = 0; $out = 0; $think = 0
foreach ($line in $events) {
    if ($line -match '"turn.completed"') {
        try { $u = ($line | ConvertFrom-Json).usage; $in += $u.input_tokens; $cached += $u.cached_input_tokens; $out += $u.output_tokens; $think += $u.reasoning_output_tokens } catch {}
    }
}
"$(Get-Date -Format s) codex effort=$Effort in=$in cached=$cached out=$out think=$think" | Add-Content $usageLog -Encoding UTF8

if (Test-Path $outFile) { (Get-Content $outFile -Raw -Encoding UTF8).Trim() } else { Write-Output "(no review output; exit=$code)" }
Write-Output "[codex exit=$code tokens in=$in (cached $cached) out=$out]"
exit $code
