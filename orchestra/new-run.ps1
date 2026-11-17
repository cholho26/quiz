# The operator calls this first: creates the run folder, fixes the role assignment for this run
# (snapshot of orchestra/roles.json) and marks the planning stage as started.
# Usage: powershell -ExecutionPolicy Bypass -File orchestra\new-run.ps1 -Slug <short-english-slug> -Title "<request summary>"
param(
    [Parameter(Mandatory = $true)][string]$Slug,
    [Parameter(Mandatory = $true)][string]$Title
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
. (Join-Path $PSScriptRoot "lib.ps1")

$root = Split-Path $PSScriptRoot -Parent
$id = (Get-Date -Format "yyyyMMdd-HHmmss") + "-" + ($Slug -replace "[^A-Za-z0-9-]", "-").ToLower()
$runDir = Join-Path $root "orchestra\runs\$id"
New-Item -ItemType Directory -Force $runDir | Out-Null
$r = Get-Roles
$meta = [ordered]@{
    id = $id; title = $Title; created = (Get-Date).ToUniversalTime().ToString("o")
    roles = [ordered]@{ operator = $r.operator; executor = $r.executor; reviewer = $r.reviewer }
} | ConvertTo-Json -Compress
Write-Utf8 (Join-Path $runDir "run.json") $meta
Add-Event $runDir @{ type = "stage"; agent = $r.operator; stage = "plan"; state = "start"; attempt = 1; note = "작업 지시서 작성" }
Write-Output "orchestra/runs/$id"
Write-Output "roles: operator=$($r.operator) executor=$($r.executor) reviewer=$($r.reviewer)"
