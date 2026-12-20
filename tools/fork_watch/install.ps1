$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$python = (Get-Command py.exe).Source
$action = New-ScheduledTaskAction -Execute $python -Argument '-3.10 tools\fork_watch\watch.py' -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Daily -At '09:00'
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 2)
$principal = New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'Quiddity-ForkWatch' -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'Read public Quiddity changes and run local STEP regressions. No merge.' -Force
