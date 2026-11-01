# One-time setup: Python venv, backend install, .env.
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

& .\.venv\Scripts\newsmachine.exe migrate
Write-Host "Setup complete. Start with: .\scripts\dev.ps1"
