# Shared helpers for the orchestra scripts:
#   - progress events for the dashboard (orchestra/runs/<run>/events.jsonl)
#   - role assignment (orchestra/roles.json, snapshotted into each run's run.json)
#   - one adapter per agent (antigravity / codex / claude) for the executor and reviewer roles,
#     each tuned for low token use.
$script:Utf8NoBom = New-Object System.Text.UTF8Encoding $false
$script:OrchestraDir = $PSScriptRoot
# Callers must set: $OutputEncoding = New-Object System.Text.UTF8Encoding $false  (prompts are piped via stdin)
$script:AgentNames = @{ claude = "Claude Code"; antigravity = "Antigravity"; codex = "Codex" }

function Add-Event {
    param([string]$RunDir, [hashtable]$Data)
    $Data["ts"] = (Get-Date).ToUniversalTime().ToString("o")
    $line = ($Data | ConvertTo-Json -Compress -Depth 5) + "`n"
    $path = Join-Path $RunDir "events.jsonl"
    for ($i = 0; $i -lt 5; $i++) {
        try { [System.IO.File]::AppendAllText($path, $line, $script:Utf8NoBom); return } catch { Start-Sleep -Milliseconds 50 }
    }
}

function Get-Attempt {
    param([string]$RunDir, [string]$Stage)
    $path = Join-Path $RunDir "events.jsonl"
    if (-not (Test-Path $path)) { return 1 }
    $n = @(Get-Content $path -Encoding UTF8 | Where-Object { $_ -match "`"stage`":`"$Stage`"" -and $_ -match '"type":"stage"' -and $_ -match '"state":"start"' }).Count
    return $n + 1
}

function Short([string]$s, [int]$n = 90) {
    if (-not $s) { return "" }
    $s = ($s -replace "\s+", " ").Trim()
    if ($s.Length -gt $n) { return $s.Substring(0, $n) + "…" }
    return $s
}

function Write-Utf8([string]$Path, [string]$Text) { [System.IO.File]::WriteAllText($Path, $Text, $script:Utf8NoBom) }

# ---------- roles ----------
function Get-Roles {
    param([string]$RunDir = "")
    $global = Get-Content (Join-Path $script:OrchestraDir "roles.json") -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($RunDir -and (Test-Path (Join-Path $RunDir "run.json"))) {
        $meta = Get-Content (Join-Path $RunDir "run.json") -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($meta.roles) {
            # roles are fixed for the life of a run; settings come from the live file
            return [pscustomobject]@{ operator = $meta.roles.operator; executor = $meta.roles.executor; reviewer = $meta.roles.reviewer; settings = $global.settings }
        }
    }
    return $global
}

function Get-RoleSetting {
    param($Roles, [string]$Agent, [string]$Role, [string]$Key)
    try { return $Roles.settings.$Agent.$Role.$Key } catch { return $null }
}

# ---------- executables ----------
function Get-AgentExe([string]$Agent) {
    switch ($Agent) {
        "antigravity" { $c = Get-Command agy -ErrorAction SilentlyContinue; if ($c) { return $c.Source } }
        "codex" { $p = Get-AppxPackage -Name 'OpenAI.Codex' -ErrorAction SilentlyContinue; if ($p) { return (Join-Path $p.InstallLocation 'app\resources\codex.exe') } }
        "claude" {
            $c = Get-Command claude -ErrorAction SilentlyContinue
            if ($c) { return $c.Source }
            $f = Get-ChildItem "$env:LOCALAPPDATA\Claude-Data\*\claude-code\*\*\claude.exe" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
            if ($f) { return $f.FullName }
        }
    }
    throw "$Agent is not installed (executable not found)."
}

function Get-WorkspaceFingerprint([string]$Workdir) {
    Push-Location $Workdir
    try { return ((git status --porcelain 2>$null) + (git diff 2>$null) -join "`n").GetHashCode() } finally { Pop-Location }
}

# ---------- adapters ----------
# Each returns @{ ok = bool; response = string } and streams activity/usage events.
# Prompts are passed through a file or stdin, never as long command-line arguments.

function Invoke-Antigravity {
    param([string]$Role, [string]$PromptFile, [string]$RunDir, [string]$Workdir, $Roles, [switch]$FullAuto, [switch]$Resume, [int]$TimeoutSec)
    $exe = Get-AgentExe "antigravity"
    $model = Get-RoleSetting $Roles "antigravity" $Role "model"
    $effort = Get-RoleSetting $Roles "antigravity" $Role "effort"
    $convFile = Join-Path $RunDir "antigravity-$Role-conversation.txt"
    $prompt = "Read the instructions in this file and follow them exactly: $PromptFile"
    $a = @("-p", $prompt, "--output-format", "stream-json", "--print-timeout", "$($TimeoutSec)s", "--add-dir", $Workdir, "--dangerously-skip-permissions")
    if ($Role -eq "reviewer") { $a += @("--mode", "plan", "--sandbox") }
    elseif (-not $FullAuto) { $a += "--sandbox" }
    if ($model) { $a += @("--model", $model) }
    if ($effort) { $a += @("--effort", $effort) }
    if ($Resume -and (Test-Path $convFile)) { $a += @("--conversation", (Get-Content $convFile -Raw).Trim()) }

    $script:res = $null
    & $exe @a 2>$null | ForEach-Object {
        try { $ev = $_ | ConvertFrom-Json } catch { return }
        if ($ev.event -eq "init" -and $ev.conversation_id) { $ev.conversation_id | Set-Content $convFile -Encoding ASCII }
        elseif ($ev.event -eq "step_update") {
            $s = $ev.step_update
            if ($s.step_type -eq "tool" -and $s.state -eq "ACTIVE") {
                $detail = ""
                if ($s.tool_info -and $s.tool_info.parameters) {
                    foreach ($p in $s.tool_info.parameters.PSObject.Properties) { if ($p.Value -is [string] -and $p.Value) { $detail = $p.Value; break } }
                }
                Add-Event $RunDir @{ type = "activity"; agent = "antigravity"; text = (Short "$($s.tool_name): $detail") }
            }
            if ($s.usage) {
                $u = $s.usage
                Add-Event $RunDir @{ type = "usage"; agent = "antigravity"; input = [int]$u.input_tokens; cached = [int]$u.cache_read_tokens; output = ([int]$u.output_tokens + [int]$u.thinking_tokens) }
            }
        }
        elseif ($ev.event -eq "result") { $script:res = $ev.result }
    }
    if ($script:res) { return @{ ok = ($script:res.status -eq "SUCCESS"); response = "$($script:res.response)" } }
    return @{ ok = $false; response = "" }
}

function Invoke-Codex {
    param([string]$Role, [string]$PromptFile, [string]$RunDir, [string]$Workdir, $Roles, [switch]$FullAuto, [int]$TimeoutSec)
    $exe = Get-AgentExe "codex"
    $model = Get-RoleSetting $Roles "codex" $Role "model"
    $effort = Get-RoleSetting $Roles "codex" $Role "effort"
    if (-not $effort) { $effort = if ($Role -eq "reviewer") { "low" } else { "medium" } }
    $outFile = Join-Path $RunDir "codex-$Role-last.md"
    if (Test-Path $outFile) { Remove-Item $outFile -Force }
    # slim Codex: no user config/plugins/MCP/browser tools
    $disable = 'apps','browser_use','browser_use_external','computer_use','image_generation','multi_agent','plugins','goals','skill_search','tool_suggest','sleep_tool','in_app_browser','remote_plugin','hooks'
    # --ignore-user-config also drops the Windows sandbox mode; without it every shell call fails (CreateProcess blocked)
    $a = @("exec", "--skip-git-repo-check", "--ephemeral", "--ignore-user-config", "--json", "-C", $Workdir,
        "-c", "model_reasoning_effort=$effort", "-c", 'windows.sandbox="unelevated"', "-o", $outFile)
    if ($Role -eq "reviewer") { $a += @("-s", "read-only") }
    elseif ($FullAuto) { $a += "--dangerously-bypass-approvals-and-sandbox" }
    else { $a += @("-s", "workspace-write") }
    foreach ($f in $disable) { $a += @("--disable", $f) }
    if ($model) { $a += @("-m", $model) }
    $a += "-"

    $prompt = Get-Content $PromptFile -Raw -Encoding UTF8
    try {
        $prompt | & $exe @a 2>$null | ForEach-Object {
            try { $ev = $_ | ConvertFrom-Json } catch { return }
            if ($ev.type -eq "item.started" -and $ev.item.type -eq "command_execution") {
                Add-Event $RunDir @{ type = "activity"; agent = "codex"; text = (Short "명령: $($ev.item.command)") }
            } elseif ($ev.type -eq "item.completed" -and $ev.item.type -eq "file_change") {
                $paths = @($ev.item.changes | ForEach-Object { $_.path }) -join ", "
                Add-Event $RunDir @{ type = "activity"; agent = "codex"; text = (Short "파일 수정: $paths") }
            } elseif ($ev.type -eq "item.completed" -and $ev.item.type -eq "agent_message") {
                Add-Event $RunDir @{ type = "activity"; agent = "codex"; text = "응답 작성" }
            } elseif ($ev.type -eq "turn.completed" -and $ev.usage) {
                $u = $ev.usage
                Add-Event $RunDir @{ type = "usage"; agent = "codex"; input = ([int]$u.input_tokens - [int]$u.cached_input_tokens); cached = [int]$u.cached_input_tokens; output = ([int]$u.output_tokens + [int]$u.reasoning_output_tokens) }
            }
        }
    } finally { }
    $code = $LASTEXITCODE
    $resp = if (Test-Path $outFile) { Get-Content $outFile -Raw -Encoding UTF8 } else { "" }
    return @{ ok = ($code -eq 0 -and $resp); response = "$resp" }
}

function Invoke-Claude {
    param([string]$Role, [string]$PromptFile, [string]$RunDir, [string]$Workdir, $Roles, [switch]$FullAuto, [int]$TimeoutSec)
    $exe = Get-AgentExe "claude"
    $model = Get-RoleSetting $Roles "claude" $Role "model"
    $effort = Get-RoleSetting $Roles "claude" $Role "effort"
    # slim Claude: no MCP servers, no skills/slash commands, no user settings/plugins, no saved session
    # (no saved session also keeps these tokens out of the operator's transcript-based count)
    $a = @("-p", "--output-format", "stream-json", "--verbose", "--no-session-persistence", "--strict-mcp-config",
        "--disable-slash-commands", "--setting-sources", "project", "--add-dir", $Workdir)
    if ($model) { $a += @("--model", $model) }
    if ($effort) { $a += @("--effort", $effort) }
    if ($Role -eq "reviewer") {
        $a += @("--allowedTools", "Read,Glob,Grep", "--disallowedTools", "Edit,Write,NotebookEdit,Bash")
    } elseif ($FullAuto) {
        $a += "--dangerously-skip-permissions"
    } else {
        $a += @("--permission-mode", "acceptEdits", "--allowedTools",
            "Read,Edit,Write,Glob,Grep,Bash(python *),Bash(py *),Bash(node *),Bash(npm test*),Bash(npm run *),Bash(git status*),Bash(git diff*)")
    }

    $prompt = Get-Content $PromptFile -Raw -Encoding UTF8
    $script:res = $null
    Push-Location $Workdir
    try {
        $prompt | & $exe @a 2>$null | ForEach-Object {
            try { $ev = $_ | ConvertFrom-Json } catch { return }
            if ($ev.type -eq "assistant" -and $ev.message.content) {
                foreach ($c in $ev.message.content) {
                    if ($c.type -eq "tool_use") {
                        $detail = ""
                        if ($c.input) { foreach ($p in $c.input.PSObject.Properties) { if ($p.Value -is [string] -and $p.Value) { $detail = $p.Value; break } } }
                        Add-Event $RunDir @{ type = "activity"; agent = "claude"; text = (Short "$($c.name): $detail") }
                    }
                }
            } elseif ($ev.type -eq "result") { $script:res = $ev }
        }
    } finally { Pop-Location }
    $r = $script:res
    if (-not $r) { return @{ ok = $false; response = "" } }
    $u = $r.usage
    if ($u) {
        Add-Event $RunDir @{ type = "usage"; agent = "claude"; input = ([int]$u.input_tokens + [int]$u.cache_creation_input_tokens); cached = [int]$u.cache_read_input_tokens; output = [int]$u.output_tokens }
    }
    return @{ ok = (-not $r.is_error); response = "$($r.result)" }
}

function Invoke-AgentRole {
    param([string]$Agent, [string]$Role, [string]$PromptFile, [string]$RunDir, [string]$Workdir, $Roles, [switch]$FullAuto, [switch]$Resume, [int]$TimeoutSec = 1800)
    switch ($Agent) {
        "antigravity" { return Invoke-Antigravity -Role $Role -PromptFile $PromptFile -RunDir $RunDir -Workdir $Workdir -Roles $Roles -FullAuto:$FullAuto -Resume:$Resume -TimeoutSec $TimeoutSec }
        "codex" { return Invoke-Codex -Role $Role -PromptFile $PromptFile -RunDir $RunDir -Workdir $Workdir -Roles $Roles -FullAuto:$FullAuto -TimeoutSec $TimeoutSec }
        "claude" { return Invoke-Claude -Role $Role -PromptFile $PromptFile -RunDir $RunDir -Workdir $Workdir -Roles $Roles -FullAuto:$FullAuto -TimeoutSec $TimeoutSec }
        default { throw "Unknown agent: $Agent" }
    }
}
