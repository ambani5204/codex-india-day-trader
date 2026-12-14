$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$python = Join-Path $root 'venv\Scripts\python.exe'
$folder = Join-Path $root 'trader\market_data\logs'
New-Item -ItemType Directory -Force $folder | Out-Null
$log = Join-Path $folder ("collector-" + (Get-Date -Format yyyy-MM-dd) + ".log")
try {
    if (!(Test-Path $python)) { throw 'VENV_MISSING' }
    $lines = @(Get-Content (Join-Path $root '.env') | Where-Object { $_ -match '^\s*UPSTOX_ACCESS_TOKEN\s*=' })
    if ($lines.Count -ne 1) { throw 'UPSTOX_TOKEN_CONFIG_INVALID' }
    $env:UPSTOX_ACCESS_TOKEN = ($lines[0] -split '=',2)[1].Trim()
    if ([string]::IsNullOrWhiteSpace($env:UPSTOX_ACCESS_TOKEN)) { throw 'UPSTOX_TOKEN_MISSING' }
    & $python -u -m deploy.collect_minute_candles --watch >> $log
    if ($LASTEXITCODE -ne 0) { throw 'COLLECTOR_FAILED' }
    & $python -m deploy.minute_archive_ops >> $log
    if ($LASTEXITCODE -ne 0) { throw 'BACKUP_FAILED' }
} catch {
    Add-Content $log ("ERROR " + (Get-Date -Format o) + " " + $_.Exception.GetType().Name)
    exit 1
} finally {
    Remove-Item Env:UPSTOX_ACCESS_TOKEN -ErrorAction SilentlyContinue
}
