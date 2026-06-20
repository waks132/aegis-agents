"""Aegis as a governed MCP (Model Context Protocol) server.

Speaks MCP's JSON-RPC 2.0 surface (`initialize`, `tools/list`, `tools/call`) so any MCP
client — Claude Desktop, IDEs, or OS-level agents — can use Aegis's tools. Unlike a raw
tool server, every `tools/call` here passes through the policy engine, JSON-Schema
validation and the tamper-evident audit log, and approval-gated tools are refused
(humans approve them in the Aegis UI, not over the wire).
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import __version__
from app.models.tool import Tool

# A widely-supported MCP protocol revision.
MCP_PROTOCOL_VERSION = "2025-06-18"


def tool_to_mcp(tool: Tool) -> dict[str, Any]:
    schema = (tool.schema_json or {}).get("input_schema", {"type": "object", "properties": {}})
    annotations = {
        "title": tool.name,
        "riskLevel": tool.risk_level,
        "requiresApproval": bool(tool.requires_approval) or tool.risk_level == "critical",
    }
    return {
        "name": tool.key,
        "description": tool.description or tool.name,
        "inputSchema": schema,
        "annotations": annotations,
    }


async def list_mcp_tools(db: AsyncSession) -> list[dict[str, Any]]:
    rows = await db.scalars(select(Tool).where(Tool.is_active.is_(True)).order_by(Tool.name))
    return [tool_to_mcp(t) for t in rows.all()]


def initialize_result() -> dict[str, Any]:
    return {
        "protocolVersion": MCP_PROTOCOL_VERSION,
        "capabilities": {"tools": {"listChanged": False}},
        "serverInfo": {"name": "aegis-agents", "version": __version__},
        "instructions": (
            "Aegis governed tool server. Every call is policy-checked and audited; "
            "tools marked requiresApproval must be approved by a human in the Aegis app."
        ),
    }
