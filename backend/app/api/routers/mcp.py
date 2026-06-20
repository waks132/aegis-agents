from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import WorkspaceContext, get_redis, get_workspace_context
from app.core.db import get_db
from app.mcp.server import initialize_result, list_mcp_tools
from app.services.audit_service import AuditService
from app.services.policy_service import PolicyService
from app.services.tool_broker_service import ToolBrokerService

router = APIRouter(prefix="/mcp", tags=["mcp"])


def _ok(rpc_id: Any, result: Any) -> dict:
    return {"jsonrpc": "2.0", "id": rpc_id, "result": result}


def _err(rpc_id: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": code, "message": message}}


@router.post("")
async def mcp_endpoint(
    request: Request,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
):
    """MCP Streamable-HTTP endpoint (JSON-RPC 2.0). Authenticated + workspace-scoped."""
    try:
        message = await request.json()
    except Exception:  # noqa: BLE001
        return _err(None, -32700, "Parse error")

    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return _err(None, -32600, "Invalid Request")

    method = message.get("method")
    rpc_id = message.get("id")
    params = message.get("params") or {}

    # Notifications (no id) get no response body.
    if rpc_id is None and isinstance(method, str) and method.startswith("notifications/"):
        return Response(status_code=202)

    if method == "initialize":
        return _ok(rpc_id, initialize_result())
    if method == "ping":
        return _ok(rpc_id, {})
    if method == "tools/list":
        return _ok(rpc_id, {"tools": await list_mcp_tools(db)})
    if method == "tools/call":
        return _ok(rpc_id, await _call_tool(db, redis, ctx, params))

    return _err(rpc_id, -32601, f"Method not found: {method}")


async def _call_tool(db: AsyncSession, redis, ctx: WorkspaceContext, params: dict) -> dict:
    name = params.get("name")
    arguments = params.get("arguments") or {}
    broker = ToolBrokerService(db, PolicyService(redis))
    audit = AuditService(db, workspace_id=ctx.workspace.id, actor_user_id=ctx.user.id, actor_type="system")

    # Approval-gated tools cannot be auto-run over MCP; a human approves them in-app.
    if await broker.requires_approval(name):
        await audit.record(action="mcp.tool_blocked_approval", metadata={"tool": name})
        return {
            "content": [{"type": "text", "text": f"'{name}' requires human approval in the Aegis app."}],
            "isError": True,
        }

    try:
        result = await broker.execute(
            tool_key=name,
            payload=arguments,
            agent_version_id=None,
            policy_context={"user_role": ctx.role, "workspace_plan": ctx.workspace.plan},
            enforce_binding=False,
        )
        await audit.record(action="mcp.tool_executed", metadata={"tool": name})
        return {"content": [{"type": "text", "text": json.dumps(result)}], "isError": False}
    except Exception as exc:  # noqa: BLE001 - tool errors are reported in-band per MCP
        detail = getattr(exc, "detail", str(exc))
        await audit.record(action="mcp.tool_error", metadata={"tool": name, "detail": str(detail)})
        return {"content": [{"type": "text", "text": f"Error: {detail}"}], "isError": True}
