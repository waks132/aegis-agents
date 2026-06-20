"""Minimal MCP client (host side): consume tools from a remote MCP server.

Lets Aegis act as an MCP *host* — discovering and calling tools exposed by external
MCP servers (other agents, OS agent stacks). Speaks JSON-RPC 2.0 over Streamable HTTP.
"""
from __future__ import annotations

import itertools
from typing import Any

import httpx

from app.mcp.server import MCP_PROTOCOL_VERSION


class MCPClient:
    def __init__(
        self,
        base_url: str,
        *,
        headers: dict[str, str] | None = None,
        client: httpx.AsyncClient | None = None,
    ):
        self.base_url = base_url
        self.headers = headers or {}
        self._client = client
        self._ids = itertools.count(1)

    async def _rpc(self, method: str, params: dict[str, Any] | None = None) -> Any:
        body = {"jsonrpc": "2.0", "id": next(self._ids), "method": method, "params": params or {}}
        if self._client is not None:
            resp = await self._client.post(self.base_url, json=body, headers=self.headers)
        else:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(self.base_url, json=body, headers=self.headers)
        resp.raise_for_status()
        data = resp.json()
        if "error" in data:
            raise RuntimeError(f"MCP error {data['error'].get('code')}: {data['error'].get('message')}")
        return data.get("result")

    async def initialize(self) -> dict[str, Any]:
        return await self._rpc(
            "initialize",
            {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "aegis-host"},
            },
        )

    async def list_tools(self) -> list[dict[str, Any]]:
        return (await self._rpc("tools/list")).get("tools", [])

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return await self._rpc("tools/call", {"name": name, "arguments": arguments})
