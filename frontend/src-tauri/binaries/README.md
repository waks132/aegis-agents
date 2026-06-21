# Sidecar binaries

Tauri expects the bundled backend here, named with the Rust target triple, e.g.:

- `aegis-server-x86_64-pc-windows-msvc.exe` (Windows)
- `aegis-server-aarch64-apple-darwin` (macOS Apple Silicon)
- `aegis-server-x86_64-unknown-linux-gnu` (Linux)

Build it from the backend with PyInstaller — see [`desktop/build_sidecar.ps1`](../../../desktop/build_sidecar.ps1)
(Windows) or [`desktop/build_sidecar.sh`](../../../desktop/build_sidecar.sh) (macOS/Linux),
which compile `backend/desktop_server.py` and copy the result here with the correct suffix.

These binaries are build artifacts and are **git-ignored**.
