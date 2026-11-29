# Runs the DengueWatch daily job. Windows Task Scheduler calls this file.
# It activates the virtual environment, runs the job, and appends output to data\logs\run_daily.log
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location (Join-Path $root "backend")
New-Item -ItemType Directory -Force -Path (Join-Path $root "data\logs") | Out-Null
& (Join-Path $root ".venv\Scripts\python.exe") -m denguewatch run-daily *>> (Join-Path $root "data\logs\run_daily.log")
