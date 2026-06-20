"""Seed built-in tools so agents have something to bind to out of the box.

Usage:  python -m app.seed
"""
from __future__ import annotations

import asyncio

from sqlalchemy import select

from app.core.db import SessionLocal, init_db
from app.models.tool import Tool

BUILTIN_TOOLS = [
    {
        "key": "web_search",
        "name": "Web Search",
        "description": "Search the web and return ranked results.",
        "category": "search",
        "risk_level": "low",
        "is_builtin": True,
        "schema_json": {
            "input_schema": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            }
        },
        "egress_allowlist": [],
    },
    {
        "key": "http_fetch",
        "name": "HTTP Fetch",
        "description": "Fetch a public HTTPS URL (SSRF-hardened).",
        "category": "http",
        "risk_level": "medium",
        "is_builtin": True,
        "schema_json": {
            "input_schema": {
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"],
            }
        },
        "egress_allowlist": ["example.com"],
    },
    {
        "key": "send_message",
        "name": "Send Message",
        "description": "Send a message on the user's behalf (side-effecting; needs approval).",
        "category": "notify",
        # Approval is orthogonal to risk: a low-risk action can still demand a human gate.
        "risk_level": "low",
        "is_builtin": True,
        "requires_approval": True,
        "schema_json": {
            "input_schema": {
                "type": "object",
                "properties": {"to": {"type": "string"}, "message": {"type": "string"}},
                "required": ["message"],
            }
        },
        "egress_allowlist": [],
    },
]


async def seed() -> None:
    await init_db()
    async with SessionLocal() as db:
        for spec in BUILTIN_TOOLS:
            exists = await db.scalar(select(Tool).where(Tool.key == spec["key"]))
            if not exists:
                db.add(Tool(**spec))
        await db.commit()
    print(f"Seeded {len(BUILTIN_TOOLS)} built-in tools.")


if __name__ == "__main__":
    asyncio.run(seed())
