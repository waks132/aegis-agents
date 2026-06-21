"""Sidecar entrypoint for the desktop (Tauri) app.

Runs the FastAPI backend on a loopback port with the local-first defaults (SQLite +
in-process Redis + built-in policy), seeds built-in tools on first launch, and stores its
data under the user's OS app-data dir. PyInstaller bundles this into a single binary that
the Tauri shell spawns.

Env:
  AEGIS_PORT   port to bind (default 8765)
  AEGIS_HOST   host to bind (default 127.0.0.1 — loopback only)
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path


def _app_data_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    d = base / "AegisAgents"
    d.mkdir(parents=True, exist_ok=True)
    return d


def main() -> None:
    data_dir = _app_data_dir()
    # Local-first defaults; keep the DB next to the user's app data, not the binary.
    os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{(data_dir / 'aegis.db').as_posix()}")
    os.environ.setdefault("REDIS_URL", "memory://")
    os.environ.setdefault("ENVIRONMENT", "desktop")
    # A per-install secret so bundles don't share a signing key.
    secret_file = data_dir / "jwt_secret"
    if not secret_file.exists():
        secret_file.write_text(os.urandom(32).hex(), encoding="utf-8")
    os.environ.setdefault("JWT_SECRET", secret_file.read_text(encoding="utf-8").strip())

    import uvicorn

    from app.seed import seed

    asyncio.run(seed())  # idempotent: create schema + built-in tools

    host = os.environ.get("AEGIS_HOST", "127.0.0.1")
    port = int(os.environ.get("AEGIS_PORT", "8765"))
    uvicorn.run("app.main:app", host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
