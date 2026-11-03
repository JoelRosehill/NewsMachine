<#
.SYNOPSIS
  Run NewsMachine unattended: start at boot, restart if it stops.

.DESCRIPTION
  install    Registers the "NewsMachine" scheduled task and starts it. It runs scripts\supervise.ps1
             as you, whether or not you are logged in (no password stored), at startup and on a
             5-minute keep-alive check, so the server comes back after a reboot or a crash.
             Stops any NewsMachine already running by hand first.
  uninstall  Stops and removes the task.
  restart    Restarts the server (e.g. after an update). Waits for a running research run to finish.
  status     Shows the task, the server and the last supervisor log lines.

  install/uninstall need administrator rights; the script asks for them.

    powershell -ExecutionPolicy Bypass -File scripts\service.ps1 install
#>
param([Parameter(Position = 0)][ValidateSet("install", "uninstall", "restart", "status")][string]$Command = "status",
      [switch]$Elevated, [string]$ForUser)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$taskName = "NewsMachine"
$python = Join-Path $root ".venv\Scripts\python.exe"
$db = Join-Path $root "data\newsmachine.db"

function Test-Admin {
  ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Invoke-Elevated([string]$cmd) {
  if (Test-Admin) { return $false }
  $me = "$env:USERDOMAIN\$env:USERNAME"
  $p = Start-Process powershell -Verb RunAs -Wait -PassThru -ArgumentList @(
    "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
    "try { & '$PSCommandPath' $cmd -Elevated -ForUser '$me' } catch { Write-Host `$_ -ForegroundColor Red; Read-Host 'Failed (see above). Press Enter to close'; exit 1 }")
  if ($p.ExitCode -ne 0) { throw "$cmd did not finish." }
  return $true
}

function Wait-NoActiveRun {
  # No double quotes inside: Windows PowerShell mangles them when passing arguments to python.exe.
  $q = "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); print(c.execute('select count(*) from runs where status in (?,?)', ('queued','running')).fetchone()[0])"
  while ((& $python -c $q $db) -ne "0") {
    Write-Host "A research run is in progress; waiting for it to finish (checking every minute)..."
    Start-Sleep -Seconds 60
  }
}

function Stop-Server {
  # The supervisor first (so it doesn't restart the server), then whatever holds the port.
  Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" |
    Where-Object { $_.CommandLine -like "*supervise.ps1*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
  Get-NetTCPConnection -State Listen -LocalPort 8740 -ErrorAction SilentlyContinue |
    ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
  Get-Process newsmachine -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
  Start-Sleep -Seconds 2
}

function Get-ServerPid {
  $c = Get-NetTCPConnection -State Listen -LocalPort 8740 -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($c) { $c.OwningProcess } else { $null }
}

function Wait-NewServer($before, [int]$seconds) {
  # True once a different process answers on the port.
  for ($i = 0; $i -lt $seconds; $i += 3) {
    $now = Get-ServerPid
    if ($now -and $now -ne $before) {
      try { Invoke-RestMethod "http://127.0.0.1:8740/api/health" -TimeoutSec 3 | Out-Null; return $true } catch { }
    }
    Start-Sleep -Seconds 3
  }
  return $false
}

function Wait-Healthy {
  for ($i = 0; $i -lt 30; $i++) {
    try { Invoke-RestMethod "http://127.0.0.1:8740/api/health" -TimeoutSec 3 | Out-Null; return $true } catch { Start-Sleep 2 }
  }
  return $false
}

switch ($Command) {
  "install" {
    if (-not $Elevated -and (Invoke-Elevated "install")) { break }
    # The account that asked for the install, even if the elevated prompt ran as another administrator.
    $user = if ($ForUser) { $ForUser } else { "$env:USERDOMAIN\$env:USERNAME" }
    Wait-NoActiveRun
    Stop-Server
    $supervisor = Join-Path $PSScriptRoot "supervise.ps1"
    $action = New-ScheduledTaskAction -Execute "powershell.exe" -WorkingDirectory $root `
      -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$supervisor`""
    $triggers = @(
      (New-ScheduledTaskTrigger -AtStartup),
      # Keep-alive: if the supervisor isn't running, this starts it; if it is, the new instance is skipped.
      (New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 5) `
        -RepetitionDuration (New-TimeSpan -Days 3650))
    )
    $settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable `
      -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -DontStopOnIdleEnd `
      -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
    # S4U: runs as this user without them being logged in and without storing a password.
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType S4U -RunLevel Limited
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $triggers -Settings $settings `
      -Principal $principal -Description "NewsMachine news research server (keeps itself running)." -Force | Out-Null
    Start-ScheduledTask -TaskName $taskName
    if (Wait-Healthy) { Write-Host "NewsMachine is installed and running. It starts at boot and restarts itself." }
    else { Write-Host "The task is installed but the server didn't answer yet; see data\logs\supervisor.log." }
  }
  "uninstall" {
    if (-not $Elevated -and (Invoke-Elevated "uninstall")) { break }
    if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
      Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
      Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
    }
    Stop-Server
    Write-Host "NewsMachine task removed and server stopped."
  }
  "restart" {
    Wait-NoActiveRun
    $before = Get-ServerPid
    # Ask the server to exit; the supervisor then starts a fresh one. A plain Stop-Process doesn't work from a
    # normal window: the server runs in the startup task's own logon session, which Windows protects.
    $flag = Join-Path $root "data\restart-requested"
    Set-Content -Path $flag -Value (Get-Date -Format o)
    if (-not (Wait-NewServer $before 90)) {
      # A server too old to watch for the flag: stop it directly, which needs administrator rights.
      Remove-Item $flag -ErrorAction SilentlyContinue
      if ($Elevated -or (Test-Admin)) {
        if ($before) { Stop-Process -Id $before -Force -ErrorAction SilentlyContinue }
        # A server stuck while shutting down has already closed the port, so $before can't find it: stop the
        # server processes by name (the supervisor keeps running and starts a fresh one).
        Get-Process newsmachine -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
        Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
          Where-Object { $_.ExecutablePath -like "$root\.venv\*" -and $_.CommandLine -like "*newsmachine*" } |
          ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
      } elseif (Invoke-Elevated "restart") {
        break
      }
      if (-not (Wait-NewServer $before 90)) { throw "The server did not restart; see data\logs\supervisor.log." }
    }
    Write-Host "NewsMachine restarted (process $before -> $(Get-ServerPid))."
  }
  "status" {
    $task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    if ($task) {
      $info = Get-ScheduledTaskInfo -TaskName $taskName
      Write-Host "Task:   $($task.State) (last start $($info.LastRunTime), result $($info.LastTaskResult))"
    } else {
      Write-Host "Task:   not installed (run: scripts\service.ps1 install)"
    }
    try { Invoke-RestMethod "http://127.0.0.1:8740/api/health" -TimeoutSec 3 | Out-Null; Write-Host "Server: answering on port 8740" }
    catch { Write-Host "Server: not answering" }
    $sup = Join-Path $root "data\logs\supervisor.log"
    if (Test-Path $sup) { Write-Host "Supervisor log:"; Get-Content $sup -Tail 5 | ForEach-Object { Write-Host "  $_" } }
  }
}
