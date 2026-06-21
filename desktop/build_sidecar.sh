#!/usr/bin/env bash
# Build the FastAPI backend into a single-file sidecar binary for Tauri (macOS/Linux).
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
backend="$root/backend"
bin="$root/frontend/src-tauri/binaries"

cd "$backend"
python -m pip install --quiet "pyinstaller>=6.10"
python -m PyInstaller --noconfirm --onefile --name aegis-server \
  --collect-all app \
  --collect-submodules uvicorn \
  --collect-all fakeredis \
  --hidden-import aiosqlite \
  --hidden-import passlib.handlers.bcrypt \
  desktop_server.py

triple="$(rustc -Vv | awk '/host:/ {print $2}')"
mkdir -p "$bin"
cp "$backend/dist/aegis-server" "$bin/aegis-server-$triple"
echo "Sidecar -> frontend/src-tauri/binaries/aegis-server-$triple"
