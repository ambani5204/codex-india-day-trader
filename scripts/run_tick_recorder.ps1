$ErrorActionPreference = 'Stop'
# Read-only Upstox tick + option-chain recorder (NO ORDERS). Full day in one process.
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$python = Join-Path $root 'venv\Scripts\python.exe'
$folder = Join-Path $root 'trader\ticks\logs'
New-Item -ItemType Directory -Force $folder | Out-Null
$log = Join-Path $folder ("recorder-" + (Get-Date -Format yyyy-MM-dd) + ".log")
try {
    if (!(Test-Path $python)) { throw 'VENV_MISSING' }
    $lines = @(Get-Content (Join-Path $root '.env') | Where-Object { $_ -match '^\s*UPSTOX_ACCESS_TOKEN\s*=' })
    if ($lines.Count -ne 1) { throw 'UPSTOX_TOKEN_CONFIG_INVALID' }
    $env:UPSTOX_ACCESS_TOKEN = ($lines[0] -split '=',2)[1].Trim()
    if ([string]::IsNullOrWhiteSpace($env:UPSTOX_ACCESS_TOKEN)) { throw 'UPSTOX_TOKEN_MISSING' }
    $until = if ($args.Count -ge 1) { $args[0] } else { '15:32' }
    & $python -u -m india_trader.tick_recorder --phase day --until $until --outdir trader\ticks >> $log 2>&1
    if ($LASTEXITCODE -ne 0) { throw 'RECORDER_FAILED' }
} catch {
    Add-Content $log ("ERROR " + (Get-Date -Format o) + " " + $_.Exception.Message)
    exit 1
} finally {
    Remove-Item Env:UPSTOX_ACCESS_TOKEN -ErrorAction SilentlyContinue
}
