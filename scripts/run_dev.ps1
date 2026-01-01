# Helper to start Flask dev server from project root reliably
$project = Split-Path -Parent $MyInvocation.MyCommand.Definition
if (-not $project) { $project = Get-Location }
# run_dev.ps1 lives in scripts/; change to the project root (parent of scripts)
$root = Split-Path -Parent $project
Set-Location $root
$env:FLASK_APP = 'app.py'
$env:FLASK_ENV = 'development'
Write-Host "Starting flask run in $project"
.\.venv\Scripts\python.exe -m flask run --host=127.0.0.1 --port=5000
