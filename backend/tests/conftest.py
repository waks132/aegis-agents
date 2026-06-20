from __future__ import annotations

import os
import tempfile

# Configure an isolated environment BEFORE importing the app/engine.
_DB_FD, _DB_PATH = tempfile.mkstemp(suffix=".db")
os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{_DB_PATH}")
os.environ.setdefault("REDIS_URL", "memory://")
os.environ.setdefault("OPA_SIDECAR_URL", "")
os.environ.setdefault("JWT_SECRET", "test-secret-0123456789abcdef0123456789abcdef")

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

from app.core.cache import redis_client  # noqa: E402
from app.core.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models.tool import Tool  # noqa: E402


@pytest_asyncio.fixture(autouse=True)
async def _schema():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    # The fake Redis is a process-wide singleton; flush it so cached tool/policy
    # entries from a previous test (with now-stale UUIDs) don't leak across tests.
    await redis_client.flushall()
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest_asyncio.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def seeded_tools():
    async with SessionLocal() as db:
        db.add(
            Tool(
                key="web_search",
                name="Web Search",
                description="",
                category="search",
                risk_level="low",
                is_builtin=True,
                schema_json={
                    "input_schema": {
                        "type": "object",
                        "properties": {"query": {"type": "string"}},
                        "required": ["query"],
                    }
                },
                egress_allowlist=[],
            )
        )
        await db.commit()


@pytest_asyncio.fixture
async def auth_client(client):
    await client.post(
        "/api/v1/auth/register",
        json={"email": "alice@example.com", "password": "Sup3rSecret!", "full_name": "Alice"},
    )
    resp = await client.post(
        "/api/v1/auth/login", json={"email": "alice@example.com", "password": "Sup3rSecret!"}
    )
    token = resp.json()["access_token"]
    client.headers["Authorization"] = f"Bearer {token}"
    return client


@pytest.fixture(scope="session", autouse=True)
def _cleanup():
    yield
    try:
        os.close(_DB_FD)
        os.unlink(_DB_PATH)
    except OSError:
        pass
