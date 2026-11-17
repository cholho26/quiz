# Executor: hands a task file to the Antigravity CLI (agy) and saves its report.
# Usage: powershell -ExecutionPolicy Bypass -File orchestra\run-antigravity.ps1 -TaskFile <task.md> [-Workdir <dir>] [-FullAuto] [-Model <id>] [-TimeoutSec 1800]
param(
    [Parameter(Mandatory = $true)][string]$TaskFile,
    [string]$Workdir = "",
    [switch]$FullAuto,
    [string]$Model = "",
    [int]$TimeoutSec = 1800
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
if (-not $Workdir) { $Workdir = Split-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) -Parent }

$TaskFile = (Resolve-Path $TaskFile).Path
$runDir = Split-Path $TaskFile -Parent
$outFile = Join-Path $runDir "exec-report.md"

$prompt = @"
You are the EXECUTOR in a three-agent team (Claude = operator, you = executor, Codex = reviewer).
Read the task file at: $TaskFile
Carry out the task completely inside this workspace: $Workdir
Do not stop to ask questions; make reasonable assumptions and note them.
When finished, reply with a concise report: files created/changed, commands run, results, assumptions, anything left undone.
"@

$agyArgs = @("-p", $prompt, "--print-timeout", "$($TimeoutSec)s", "--add-dir", $Workdir)
# Headless mode cannot prompt, so tools are auto-approved. By default the terminal runs in agy's sandbox;
# -FullAuto removes the sandbox (unrestricted commands: installs, network, etc.).
$agyArgs += "--dangerously-skip-permissions"
if (-not $FullAuto) { $agyArgs += "--sandbox" }
if ($Model) { $agyArgs += @("--model", $Model) }

$ErrorActionPreference = "Continue"   # agy writes progress to stderr; don't treat it as fatal
Push-Location $Workdir
try {
    $out = & agy @agyArgs 2>&1 | ForEach-Object { "$_" }
    $code = $LASTEXITCODE
} finally { Pop-Location }

$text = ($out -join "`n")
Set-Content -Path $outFile -Value $text -Encoding UTF8
Write-Output $text
Write-Output "`n[antigravity exit=$code] report saved: $outFile"
exit $code
