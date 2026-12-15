$ErrorActionPreference = 'Stop'
# One-time setup: installs the Upstox SDK into the venv, runs the recorder tests,
# and registers a weekday 09:08 IST Windows task. Read only; no orders.
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$name = 'Algobani Tick Recorder'
$python = Join-Path $root 'venv\Scripts\python.exe'
if (!(Test-Path $python)) { throw 'VENV_MISSING' }
if ([TimeZoneInfo]::Local.Id -ne 'India Standard Time') { throw 'Scheduler requires IST Windows time zone' }
if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) { throw 'Task already exists; inspect before modifying.' }
& $python -m pip install --quiet upstox-python-sdk
if ($LASTEXITCODE -ne 0) { throw 'SDK_INSTALL_FAILED' }
& $python -m unittest tests.test_tick_recorder
if ($LASTEXITCODE -ne 0) { throw 'RECORDER_TESTS_FAILED' }
$script = Join-Path $PSScriptRoot 'run_tick_recorder.ps1'
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -ExecutionPolicy Bypass -File "' + $script + '"') -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At 9:08AM
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -MultipleInstances IgnoreNew -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 5) -ExecutionTimeLimit (New-TimeSpan -Hours 7) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -Description 'Read-only Upstox tick + option-chain recorder for ST1 research (no orders).' | Out-Null
Write-Output "Installed '$name' (weekdays 09:08 IST). Data: trader\ticks\  Logs: trader\ticks\logs\"
