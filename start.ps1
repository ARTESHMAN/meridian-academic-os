# Meridian Academic OS — One-Command Windows Launcher
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "Starting Meridian Academic OS..." -ForegroundColor Cyan

# Ensure Node is available if building frontend
$DistIndex = Join-Path $Root "frontend\dist\index.html"
if (-not (Test-Path $DistIndex)) {
    Write-Host "Building React frontend..." -ForegroundColor Yellow
    $env:Path = "C:\Program Files\nodejs;" + $env:Path
    Push-Location (Join-Path $Root "frontend")
    & "C:\Program Files\nodejs\npm.cmd" run build
    Pop-Location
}

$Python = Join-Path $Root "backend\.venv\Scripts\python.exe"
Set-Location (Join-Path $Root "backend")
Write-Host "Serving Meridian on http://127.0.0.1:8000 (and LAN Wi-Fi port 8000)" -ForegroundColor Green
Write-Host "API Docs available at http://127.0.0.1:8000/docs" -ForegroundColor DarkGray
& $Python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
