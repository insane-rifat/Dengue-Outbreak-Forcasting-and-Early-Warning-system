# Registers a Windows scheduled task that runs the daily job every day at 10:00 and when you log in
# (so a day missed while the laptop was off is caught up). Run once in PowerShell:
#   powershell -ExecutionPolicy Bypass -File scripts\register_task.ps1
$script = Join-Path $PSScriptRoot "run_daily.ps1"
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$script`""
$daily = New-ScheduledTaskTrigger -Daily -At 10:00
$logon = New-ScheduledTaskTrigger -AtLogOn
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -DontStopIfGoingOnBatteries -AllowStartIfOnBatteries
Register-ScheduledTask -TaskName "DengueWatch daily job" -Action $action -Trigger @($daily, $logon) -Settings $settings -Force
Write-Host "Registered. See it in Task Scheduler under 'DengueWatch daily job'."
