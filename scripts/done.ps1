<#
.SYNOPSIS
  Finish the setup that needs you: HTTPS for iPhone notifications, then restart NewsMachine.

.DESCRIPTION
  1. Runs scripts\https.ps1 as administrator (Windows asks for permission). It adds
     news.<your-ip>.sslip.io to the existing Caddy and sets NM_PUBLIC_URL in .env.
  2. Waits until no research run is in progress, then restarts NewsMachine in the
     background so it picks up the new address.
  3. Prints the steps to finish on the iPhone.

    powershell -ExecutionPolicy Bypass -File scripts\done.ps1
#>
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
$server = Join-Path $root ".venv\Scripts\newsmachine.exe"
$logs = Join-Path $root "data\logs"

Write-Host "1/3  HTTPS setup (approve the administrator prompt)..."
$https = Join-Path $PSScriptRoot "https.ps1"
$proc = Start-Process powershell -Verb RunAs -Wait -PassThru -ArgumentList @(
  "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
  "try { & '$https' } catch { Write-Host `$_ -ForegroundColor Red; Read-Host 'HTTPS setup failed (see above). Press Enter to close'; exit 1 }; exit 0"
)
if ($proc.ExitCode -ne 0) { throw "HTTPS setup did not finish. Nothing else was changed." }

$publicUrl = (Get-Content (Join-Path $root ".env") | Where-Object { $_ -match "^\s*NM_PUBLIC_URL\s*=" } |
  Select-Object -Last 1) -replace "^\s*NM_PUBLIC_URL\s*=\s*", ""

Write-Host "2/3  Restarting NewsMachine..."
# No double quotes inside: Windows PowerShell mangles them when passing arguments to python.exe.
$activeRuns = "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); print(c.execute('select count(*) from runs where status in (?,?)', ('queued','running')).fetchone()[0])"
$db = Join-Path $root "data\newsmachine.db"
while ((& $python -c $activeRuns $db) -ne "0") {
  Write-Host "     A research run is in progress; waiting for it to finish (checking every minute)..."
  Start-Sleep -Seconds 60
}
Get-NetTCPConnection -State Listen -LocalPort 8740 -ErrorAction SilentlyContinue |
  ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
Start-Sleep -Seconds 2
New-Item -ItemType Directory -Force $logs | Out-Null
Start-Process -FilePath $server -ArgumentList "serve" -WorkingDirectory $root -WindowStyle Hidden `
  -RedirectStandardOutput (Join-Path $logs "server.out.log") -RedirectStandardError (Join-Path $logs "server.err.log")
Start-Sleep -Seconds 6
try {
  Invoke-RestMethod "http://127.0.0.1:8740/api/health" -TimeoutSec 10 | Out-Null
  Write-Host "     NewsMachine is running."
} catch {
  throw "NewsMachine did not start; see $logs\server.err.log"
}

$code = (Get-Content (Join-Path $root "access-code.txt") -TotalCount 1).Trim()
Write-Host ""
Write-Host "3/3  On your iPhone:"
Write-Host "     1. Open $publicUrl in Safari and enter the code $code"
Write-Host "     2. Tap Share, then Add to Home Screen"
Write-Host "     3. Open NewsMachine from the home screen (if it asks for a code again, the new one is under Settings in Safari)"
Write-Host "     4. Settings > Turn on notifications, then Send a test"
