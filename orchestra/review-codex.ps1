# Reviewer: asks Codex (read-only sandbox) to review the executor's work against the task.
# Usage: powershell -ExecutionPolicy Bypass -File orchestra\review-codex.ps1 -TaskFile <task.md> [-Workdir <dir>] [-Model <id>]
param(
    [Parameter(Mandatory = $true)][string]$TaskFile,
    [string]$Workdir = "",
    [string]$Model = ""
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
if (-not $Workdir) { $Workdir = Split-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) -Parent }

$pkg = Get-AppxPackage -Name 'OpenAI.Codex'
if (-not $pkg) { throw "Codex app (OpenAI.Codex) is not installed." }
$codex = Join-Path $pkg.InstallLocation 'app\resources\codex.exe'

$TaskFile = (Resolve-Path $TaskFile).Path
$runDir = Split-Path $TaskFile -Parent
$execReport = Join-Path $runDir "exec-report.md"
$outFile = Join-Path $runDir "review.md"

$prompt = @"
You are the REVIEWER in a three-agent team (Claude = operator, Antigravity = executor, you = reviewer).
Task given to the executor: $TaskFile
Executor's own report: $execReport
Workspace: $Workdir
Inspect the actual files (and run read-only checks if useful). Do NOT modify anything.
Answer in this exact structure:
VERDICT: PASS or FAIL
ISSUES: numbered list, each with file:line, severity (high/medium/low), and the concrete fix. Write "none" if none.
NOTES: anything the operator should know (unverified parts, risky assumptions).
"@

$codexArgs = @("exec", "--skip-git-repo-check", "-s", "read-only", "-C", $Workdir, "--output-last-message", $outFile)
if ($Model) { $codexArgs += @("-m", $Model) }
$codexArgs += $prompt

$ErrorActionPreference = "Continue"   # codex writes progress to stderr; don't treat it as fatal
$null = & $codex @codexArgs 2>&1
$code = $LASTEXITCODE
if (Test-Path $outFile) { Get-Content $outFile -Encoding UTF8 } else { Write-Output "(no review output)" }
Write-Output "`n[codex exit=$code] review saved: $outFile"
exit $code
