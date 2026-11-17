# Operator (Claude) calls this first: creates the run folder and marks the planning stage as started.
# Usage: powershell -ExecutionPolicy Bypass -File orchestra\new-run.ps1 -Slug <short-english-slug> -Title "<request summary>"
param(
    [Parameter(Mandatory = $true)][string]$Slug,
    [Parameter(Mandatory = $true)][string]$Title
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
. (Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) "lib.ps1")

$root = Split-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) -Parent
$id = (Get-Date -Format "yyyyMMdd-HHmmss") + "-" + ($Slug -replace "[^A-Za-z0-9-]", "-").ToLower()
$runDir = Join-Path $root "orchestra\runs\$id"
New-Item -ItemType Directory -Force $runDir | Out-Null
$meta = @{ id = $id; title = $Title; created = (Get-Date).ToUniversalTime().ToString("o") } | ConvertTo-Json -Compress
[System.IO.File]::WriteAllText((Join-Path $runDir "run.json"), $meta, (New-Object System.Text.UTF8Encoding $false))
Add-Event $runDir @{ type = "stage"; agent = "claude"; stage = "plan"; state = "start"; attempt = 1; note = "작업 지시서 작성" }
Write-Output "orchestra/runs/$id"
