# Aegis Agents — Desktop (one-click) build

Package the whole stack as a **signed, one-click desktop installer** (Windows `.msi`/`.exe`,
macOS `.dmg`, Linux `.AppImage`) using **Tauri 2** with the FastAPI backend bundled as a
**PyInstaller sidecar**. The end user double-clicks the installer, launches the app, enters
their API key in the UI — no terminal, no Docker, no Python.

## Architecture

```
┌─────────────────────────── Aegis Agents.app ───────────────────────────┐
│  Tauri shell (Rust)  ──spawns──▶  aegis-server sidecar (PyInstaller)    │
│        │ loads                         FastAPI @ 127.0.0.1:8765         │
│        ▼                               SQLite + in-process Redis        │
│  WebView → static Next.js UI ──HTTP──▶ local backend (governed agent)   │
└─────────────────────────────────────────────────────────────────────────┘
```
- Backend already runs zero-dependency (SQLite + fakeredis + built-in policy), so nothing
  external is bundled. Data lives in the OS app-data dir; a per-install `JWT_SECRET` is
  generated on first launch (no shared secret across installs).
- The UI is a fully static export (`TAURI=1 next build` → `out/`), pointed at the sidecar.

## Prerequisites (one-time)

1. **Rust** — https://rustup.rs (`rustup` installs `cargo`/`rustc`).
2. **Tauri system deps** — see https://tauri.app/start/prerequisites (WebView2 on Windows
   is preinstalled on Win 11; macOS needs Xcode CLT; Linux needs `webkit2gtk`).
3. **Tauri CLI** — already wired as a devDependency (`@tauri-apps/cli`).
4. **App icons** — `cd frontend && npm run tauri icon path/to/source-1024.png`.

## Build

```bash
# 1) Build the backend sidecar binary (writes to frontend/src-tauri/binaries/)
pwsh desktop/build_sidecar.ps1        # Windows
bash  desktop/build_sidecar.sh        # macOS / Linux

# 2) Build the desktop app (also runs `npm run export:tauri` for the UI)
cd frontend
npm install
npm run tauri:build
```

Installers land in `frontend/src-tauri/target/release/bundle/`.

## Develop

```bash
cd frontend
npm run tauri:dev      # hot-reload UI + spawns the sidecar
```

## Notes
- `export:tauri` sets `NEXT_PUBLIC_API_BASE=http://127.0.0.1:8765/api/v1` so the UI targets
  the local sidecar.
- The sidecar binds **loopback only** (`127.0.0.1`).
- Code signing / notarization (macOS) and Authenticode (Windows) are configured in
  `tauri.conf.json` / CI secrets when you have certificates — unsigned builds run locally
  but show OS warnings.
