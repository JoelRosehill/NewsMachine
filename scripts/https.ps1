<#
.SYNOPSIS
  Publish NewsMachine over HTTPS (needed for iPhone notifications).

.DESCRIPTION
  Adds a site block for NewsMachine to the Caddy that already serves ports 80/443 on this
  server (the RawBoard HTTPS proxy), validates and reloads it, and sets NM_PUBLIC_URL in .env.
  Caddy then gets a Let's Encrypt certificate for the hostname by itself.

  The default hostname is news.<your-public-ip-with-dashes>.sslip.io, which resolves to this
  server without any DNS setup. Pass -Hostname to use your own domain instead.

  Run from an elevated PowerShell (the Caddy config lives in C:\ProgramData and is admin-only):
    powershell -ExecutionPolicy Bypass -File scripts\https.ps1

  -StandaloneCaddyfile writes ops\caddy\Caddyfile instead, for a server without a Caddy yet.
#>
param(
  [string]$Hostname = "",
  [string]$CaddyDir = "C:\ProgramData\RawBoardHTTPS",
  [int]$Port = 0,
  [switch]$StandaloneCaddyfile
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $root ".env"

function Get-EnvValue([string]$name, [string]$default) {
  if (Test-Path $envFile) {
    $line = Get-Content $envFile | Where-Object { $_ -match "^\s*$name\s*=" } | Select-Object -Last 1
    if ($line) { return ($line -split "=", 2)[1].Trim() }
  }
  return $default
}

function Write-Utf8([string]$path, [string[]]$lines) {
  # Set-Content -Encoding utf8 adds a BOM on Windows PowerShell, which breaks the first .env key.
  [IO.File]::WriteAllLines($path, $lines, (New-Object Text.UTF8Encoding $false))
}

function Set-EnvValue([string]$name, [string]$value) {
  $lines = @()
  if (Test-Path $envFile) { $lines = @(Get-Content $envFile) }
  $found = $false
  $lines = $lines | ForEach-Object {
    if ($_ -match "^\s*#?\s*$name\s*=") { $found = $true; "$name=$value" } else { $_ }
  }
  if (-not $found) { $lines += "$name=$value" }
  Write-Utf8 $envFile $lines
}

if ($Port -eq 0) { $Port = [int](Get-EnvValue "NM_PORT" "8740") }
if (-not $Hostname) {
  $ip = (Invoke-RestMethod -Uri "https://api.ipify.org" -TimeoutSec 15).Trim()
  if ($ip -notmatch '^\d+\.\d+\.\d+\.\d+$') { throw "Could not determine the public IPv4 address (got '$ip')." }
  $Hostname = "news.$($ip -replace '\.', '-').sslip.io"
}
$block = @"

# NewsMachine (added by NewsMachine\scripts\https.ps1)
$Hostname {
	header Strict-Transport-Security "max-age=31536000"
	encode zstd gzip
	reverse_proxy 127.0.0.1:$Port
}
"@

if ($StandaloneCaddyfile) {
  $out = Join-Path $root "ops\caddy\Caddyfile"
  New-Item -ItemType Directory -Force (Split-Path $out) | Out-Null
  Write-Utf8 $out @($block.TrimStart())
  Set-EnvValue "NM_PUBLIC_URL" "https://$Hostname"
  Write-Host "Wrote $out. Run it with: caddy run --config `"$out`" --adapter caddyfile"
  Write-Host "Ports 80 and 443 must reach this machine (router + Windows firewall)."
  exit 0
}

$caddyfile = Join-Path $CaddyDir "Caddyfile"
$caddy = Join-Path $CaddyDir "caddy.exe"
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
  [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { throw "Run this from an elevated PowerShell (Run as administrator)." }
if (-not (Test-Path $caddyfile) -or -not (Test-Path $caddy)) {
  throw "No Caddy found in $CaddyDir. Use -CaddyDir, or -StandaloneCaddyfile to set up a new one."
}

$current = Get-Content $caddyfile -Raw
if ($current -match "(?m)^\s*$([regex]::Escape($Hostname))\s*\{") {
  Write-Host "$Hostname is already in $caddyfile; leaving it as is."
} else {
  $backup = "$caddyfile.bak-$(Get-Date -Format yyyyMMdd-HHmmss)"
  Copy-Item $caddyfile $backup
  [IO.File]::AppendAllText($caddyfile, $block + "`r`n", (New-Object Text.UTF8Encoding $false))
  & $caddy validate --config $caddyfile --adapter caddyfile
  if ($LASTEXITCODE -ne 0) {
    Copy-Item $backup $caddyfile -Force
    throw "Caddy rejected the new config; restored the backup ($backup)."
  }
  & $caddy reload --config $caddyfile --adapter caddyfile
  if ($LASTEXITCODE -ne 0) {
    Copy-Item $backup $caddyfile -Force
    throw "Caddy reload failed; restored the backup ($backup). The running config was not changed."
  }
  Write-Host "Added $Hostname to $caddyfile (backup: $backup)."
}

Set-EnvValue "NM_PUBLIC_URL" "https://$Hostname"
Write-Host "Set NM_PUBLIC_URL=https://$Hostname in .env. Restart NewsMachine to pick it up."

Write-Host "Waiting for the certificate..."
for ($i = 0; $i -lt 12; $i++) {
  try {
    $health = Invoke-RestMethod -Uri "https://$Hostname/api/health" -TimeoutSec 10
    if ($health.ok) { Write-Host "OK: https://$Hostname is live."; exit 0 }
  } catch { Start-Sleep -Seconds 5 }
}
Write-Host "Not reachable yet. Is NewsMachine running on port $Port? Caddy may still be getting the certificate; try https://$Hostname in a minute."
