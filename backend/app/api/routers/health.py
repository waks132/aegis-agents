from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import text

from app.core.cache import redis_client
from app.core.db import engine

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@router.get("/health/ready")
async def readiness() -> dict:
    checks = {"database": False, "cache": False}
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        checks["database"] = True
    except Exception:  # noqa: BLE001
        pass
    try:
        await redis_client.set("health:ping", "1", ex=5)
        checks["cache"] = bool(await redis_client.get("health:ping"))
    except Exception:  # noqa: BLE001
        pass
    return {"status": "ok" if all(checks.values()) else "degraded", "checks": checks}
