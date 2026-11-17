# Optional: operator marks the run finished (only needed when the run ends without a Codex PASS,
# e.g. stopped after 3 failed attempts). A PASS review closes the run automatically.
# Usage: powershell -ExecutionPolicy Bypass -File orchestra\mark.ps1 -RunDir <dir> -State done|failed [-Note "..."]
param(
    [Parameter(Mandatory = $true)][string]$RunDir,
    [ValidateSet("done", "failed")][string]$State = "done",
    [string]$Note = ""
)
. (Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) "lib.ps1")
$RunDir = (Resolve-Path $RunDir).Path
Add-Event $RunDir @{ type = "stage"; agent = "claude"; stage = "judge"; state = "done"; note = $Note }
Add-Event $RunDir @{ type = "run"; state = $State; note = $Note }
Write-Output "marked $State"
