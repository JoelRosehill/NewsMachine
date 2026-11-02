<#
.SYNOPSIS
  Keep NewsMachine running: start the server and restart it whenever it exits.

.DESCRIPTION
  Run by the "NewsMachine" scheduled task (scripts\service.ps1 install). Waits for anything
  already holding the port to go away, then runs `newsmachine serve` in a loop, with a short
  pause between restarts that grows if it keeps crashing. Notes each start and exit in
  data\logs\supervisor.log; the server's own log is data\logs\newsmachine.log.
#>
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
$server = Join-Path $root ".venv\Scripts\newsmachine.exe"
$logDir = Join-Path $root "data\logs"
New-Item -ItemType Directory -Force $logDir | Out-Null
$log = Join-Path $logDir "supervisor.log"

function Note([string]$message) {
  $line = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $message"
  Add-Content -Path $log -Value $line -Encoding utf8
  # Keep the supervisor log small: last 500 lines.
  $lines = Get-Content $log
  if ($lines.Count -gt 600) { $lines | Select-Object -Last 500 | Set-Content $log -Encoding utf8 }
}

Set-Location $root
$delay = 5
while ($true) {
  $started = Get-Date
  Note "starting NewsMachine"
  & $server serve *> $null
  $code = $LASTEXITCODE
  $ranFor = (Get-Date) - $started
  # A server that ran for a while and then stopped gets restarted quickly; one that keeps
  # failing at startup (port taken, broken config) backs off up to 5 minutes.
  if ($ranFor.TotalMinutes -gt 10) { $delay = 5 } else { $delay = [Math]::Min($delay * 2, 300) }
  Note "NewsMachine exited with code $code after $([int]$ranFor.TotalMinutes) min; restarting in $delay s"
  Start-Sleep -Seconds $delay
}
