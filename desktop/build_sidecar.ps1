# Build the FastAPI backend into a single-file sidecar binary for Tauri (Windows).
# Usage:  pwsh desktop/build_sidecar.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$bin = Join-Path $root "frontend/src-tauri/binaries"

Push-Location $backend
& .\.venv\Scripts\python.exe -m pip install --quiet "pyinstaller>=6.10"
& .\.venv\Scripts\python.exe -m PyInstaller --noconfirm --onefile --name aegis-server `
    --collect-all app `
    --collect-submodules uvicorn `
    --collect-all fakeredis `
    --hidden-import aiosqlite `
    --hidden-import passlib.handlers.bcrypt `
    desktop_server.py
Pop-Location

# Tauri wants the binary suffixed with the target triple.
$triple = (& rustc -Vv | Select-String "host:").ToString().Split(" ")[1]
if (-not $triple) { $triple = "x86_64-pc-windows-msvc" }
New-Item -ItemType Directory -Force -Path $bin | Out-Null
Copy-Item (Join-Path $backend "dist/aegis-server.exe") (Join-Path $bin "aegis-server-$triple.exe") -Force
Write-Host "Sidecar -> frontend/src-tauri/binaries/aegis-server-$triple.exe"
