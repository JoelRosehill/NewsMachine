# Run the app with auto-reload. Pass -NoReload to run like production.
param([switch]$NoReload)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$cliArgs = @("serve")
if (-not $NoReload) { $cliArgs += "--reload" }
& .\.venv\Scripts\newsmachine.exe @cliArgs
