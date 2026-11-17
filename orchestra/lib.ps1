# Shared helpers: progress events for the dashboard (orchestra/runs/<run>/events.jsonl).
$script:Utf8NoBom = New-Object System.Text.UTF8Encoding $false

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
    param([string]$RunDir, [string]$Agent)
    $path = Join-Path $RunDir "events.jsonl"
    if (-not (Test-Path $path)) { return 1 }
    $n = @(Get-Content $path -Encoding UTF8 | Where-Object { $_ -match "`"agent`":`"$Agent`"" -and $_ -match '"type":"stage"' -and $_ -match '"state":"start"' }).Count
    return $n + 1
}

function Short([string]$s, [int]$n = 90) {
    if (-not $s) { return "" }
    $s = ($s -replace "\s+", " ").Trim()
    if ($s.Length -gt $n) { return $s.Substring(0, $n) + "…" }
    return $s
}
