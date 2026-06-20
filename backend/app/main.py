from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.db import init_db

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("aegis")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.is_sqlite:
        # Auto-create schema for the zero-dependency SQLite dev mode.
        await init_db()
    logger.info("Aegis Agents API started (env=%s)", settings.ENVIRONMENT)
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        version="0.1.0",
        description="Verifiable autonomous-agent platform.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    from app.api.routers import agents, approvals, auth, health, mcp, runs, soul, tools

    app.include_router(health.router, prefix=settings.API_PREFIX)
    app.include_router(auth.router, prefix=settings.API_PREFIX)
    app.include_router(agents.router, prefix=settings.API_PREFIX)
    app.include_router(runs.router, prefix=settings.API_PREFIX)
    app.include_router(tools.router, prefix=settings.API_PREFIX)
    app.include_router(soul.router, prefix=settings.API_PREFIX)
    app.include_router(approvals.router, prefix=settings.API_PREFIX)
    app.include_router(mcp.router, prefix=settings.API_PREFIX)

    return app


app = create_app()
