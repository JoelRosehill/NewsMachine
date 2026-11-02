# One-time setup: Python venv, backend install, .env, web app build, Tor.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path ".venv")) {
    Write-Host "Creating virtual environment..."
    python -m venv .venv
}
& .\.venv\Scripts\python.exe -m pip install --upgrade pip --quiet
& .\.venv\Scripts\python.exe -m pip install -e "backend[dev]" --quiet

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example. Add your DEEPSEEK_API_KEY there."
}

if (Get-Command npm -ErrorAction SilentlyContinue) {
    Write-Host "Building the web app..."
    Push-Location frontend
    npm ci --no-fund --no-audit
    npm run build
    Pop-Location
} else {
    Write-Host "Node.js is not installed; install it (https://nodejs.org) and rerun this script to build the web app."
}

$tor = Join-Path $root "ops\tor\bundle\tor\tor.exe"
if (-not (Test-Path $tor)) {
    Write-Host ""
    Write-Host "Tor is not installed. Russian, Chinese and North Korean outlets need it."
    Write-Host "Download the 'Tor Expert Bundle' for Windows x86_64 from https://www.torproject.org/download/tor/,"
    Write-Host "verify its signature, and extract it so that this file exists:"
    Write-Host "  $tor"
    Write-Host "(or point NM_TOR_PATH in .env at an existing tor.exe)"
}

& .\.venv\Scripts\newsmachine.exe migrate
Write-Host "Setup complete. Start with: .\scripts\dev.ps1"
