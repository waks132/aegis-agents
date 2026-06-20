from __future__ import annotations

import pytest

from app.core.db import SessionLocal
from app.mcp.client import MCPClient
from app.models.tool import Tool

MCP_URL = "/api/v1/mcp"


@pytest.mark.asyncio
async def test_initialize_and_tools_list(auth_client, seeded_tools):
    init = await auth_client.post(
        MCP_URL, json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
    )
    assert init.status_code == 200
    result = init.json()["result"]
    assert result["protocolVersion"]
    assert result["serverInfo"]["name"] == "aegis-agents"

    listed = await auth_client.post(
        MCP_URL, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
    )
    tools = listed.json()["result"]["tools"]
    assert any(t["name"] == "web_search" for t in tools)
    ws = next(t for t in tools if t["name"] == "web_search")
    assert "inputSchema" in ws and ws["annotations"]["riskLevel"] == "low"


@pytest.mark.asyncio
async def test_tools_call_is_governed_and_executes(auth_client, seeded_tools):
    resp = await auth_client.post(
        MCP_URL,
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "web_search", "arguments": {"query": "mcp"}},
        },
    )
    result = resp.json()["result"]
    assert result["isError"] is False
    assert "mcp" in result["content"][0]["text"]


@pytest.mark.asyncio
async def test_tools_call_blocks_approval_required(auth_client):
    async with SessionLocal() as db:
        db.add(
            Tool(
                key="send_message",
                name="Send Message",
                description="",
                category="notify",
                risk_level="low",
                requires_approval=True,
                schema_json={"input_schema": {"type": "object", "properties": {"message": {"type": "string"}}}},
                egress_allowlist=[],
            )
        )
        await db.commit()

    resp = await auth_client.post(
        MCP_URL,
        json={
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "send_message", "arguments": {"message": "hi"}},
        },
    )
    result = resp.json()["result"]
    assert result["isError"] is True
    assert "approval" in result["content"][0]["text"].lower()


@pytest.mark.asyncio
async def test_unknown_method_returns_jsonrpc_error(auth_client):
    resp = await auth_client.post(
        MCP_URL, json={"jsonrpc": "2.0", "id": 5, "method": "does/not/exist", "params": {}}
    )
    assert resp.json()["error"]["code"] == -32601


@pytest.mark.asyncio
async def test_host_client_against_own_server(auth_client, seeded_tools):
    """Aegis-as-host: the MCP client consumes our own governed MCP server end-to-end."""
    mcp = MCPClient(MCP_URL, headers=dict(auth_client.headers), client=auth_client)
    init = await mcp.initialize()
    assert init["serverInfo"]["name"] == "aegis-agents"
    tools = await mcp.list_tools()
    assert any(t["name"] == "web_search" for t in tools)
    called = await mcp.call_tool("web_search", {"query": "interop"})
    assert called["isError"] is False
