# Executor: hands a task file to the Antigravity CLI (agy).
# Token-saving design:
#   - prompt only carries the task file PATH; agy reads it itself
#   - agy is asked for a <=10 line report; only that + a git diff --stat is printed (what Claude sees)
#   - -Resume continues the previous agy conversation of this run (no re-exploring the workspace)
#   - a git checkpoint is committed before running so the reviewer can see exactly what changed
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
if (-not $Workdir) { $Workdir = Split-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) -Parent }

$TaskFile = (Resolve-Path $TaskFile).Path
$runDir = Split-Path $TaskFile -Parent
$convFile = Join-Path $runDir "agy-conversation.txt"
$baseFile = Join-Path $runDir "base-commit.txt"
$reportFile = Join-Path $runDir "exec-report.md"
$usageLog = Join-Path $runDir "usage.log"

$ErrorActionPreference = "Continue"   # native tools write progress to stderr
Push-Location $Workdir
try {
    # Checkpoint: the first run of a task records the base commit; retries keep the same base.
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
    $agyArgs = @("-p", $prompt, "--output-format", "json", "--print-timeout", "$($TimeoutSec)s", "--add-dir", $Workdir, "--dangerously-skip-permissions")
    if (-not $FullAuto) { $agyArgs += "--sandbox" }
    if ($Model) { $agyArgs += @("--model", $Model) }
    if ($Resume -and (Test-Path $convFile)) { $agyArgs += @("--conversation", (Get-Content $convFile -Raw).Trim()) }

    $raw = (& agy @agyArgs 2>$null) -join "`n"
    $code = $LASTEXITCODE

    try { $res = $raw | ConvertFrom-Json } catch { $res = $null }
    if ($res) {
        if ($res.conversation_id) { $res.conversation_id | Set-Content $convFile -Encoding ASCII }
        $res.response | Set-Content $reportFile -Encoding UTF8
        $u = $res.usage
        "$(Get-Date -Format s) antigravity model=$Model in=$($u.input_tokens) cached=$($u.cache_read_tokens) out=$($u.output_tokens) think=$($u.thinking_tokens) total=$($u.total_tokens)" | Add-Content $usageLog -Encoding UTF8
        Write-Output "[antigravity] status=$($res.status) exit=$code tokens=$($u.total_tokens)"
        Write-Output $res.response.Trim()
    } else {
        $raw | Set-Content $reportFile -Encoding UTF8
        Write-Output "[antigravity] exit=$code (non-JSON output, see $reportFile)"
        Write-Output (($raw -split "`n" | Select-Object -Last 5) -join "`n")
    }

    git add -A -N 2>$null | Out-Null   # make new files visible to git diff
    Write-Output "--- changed files"
    git diff --stat (Get-Content $baseFile -Raw).Trim() -- . ":(exclude)orchestra/runs" 2>$null | Select-Object -Last 15
} finally { Pop-Location }
exit $code
