from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from typing import Any

from fastapi import HTTPException, status
from jsonschema import Draft202012Validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import redis_client
from app.models.agent import AgentToolBinding
from app.models.tool import Tool
from app.services.policy_service import PolicyService
from app.services.safe_fetch import SafeFetchConfig, SafeFetcher

CACHE_PREFIX = "tool:def"
CACHE_TTL_SECONDS = 300


@dataclass(slots=True)
class ToolDefinition:
    id: str
    key: str
    name: str
    category: str
    auth_type: str
    risk_level: str
    schema_json: dict[str, Any]
    egress_allowlist: list[str]
    requires_approval: bool = False


class ToolBrokerService:
    """Loads tool definitions (cached), enforces agent bindings + JSON-Schema input
    validation + policy authorization, then dispatches to a category executor."""

    def __init__(self, db: AsyncSession, policy: PolicyService):
        self.db = db
        self.policy = policy
        self.executors: dict[str, Callable[[dict[str, Any], ToolDefinition], Awaitable[dict[str, Any]]]] = {
            "search": self._execute_web_search,
            "http": self._execute_http_fetch,
            "notify": self._execute_notify,
        }

    async def requires_approval(self, tool_key: str) -> bool:
        tool = await self._load_tool(tool_key)
        if not tool:
            return False
        # Critical-risk tools always require approval; others opt in via requires_approval.
        return tool.requires_approval or tool.risk_level == "critical"

    async def execute(
        self,
        *,
        tool_key: str,
        payload: dict[str, Any],
        agent_version_id: str | None,
        policy_context: dict[str, Any],
        enforce_binding: bool = True,
    ) -> dict[str, Any]:
        tool = await self._load_tool(tool_key)
        if not tool:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tool not found or inactive")

        # Agent runs require the tool to be bound to the agent version; workspace-scoped
        # callers (e.g. the MCP server) skip binding but still pass policy + validation.
        if enforce_binding:
            await self._assert_binding(agent_version_id=agent_version_id, tool_id=tool.id)
        self._validate_input(tool, payload)
        await self.policy.authorize_tool_execution(
            user_role=policy_context["user_role"],
            tool_risk_level=tool.risk_level,
            tool_key=tool.key,
            workspace_plan=policy_context["workspace_plan"],
            human_approved=policy_context.get("human_approved", False),
        )

        executor = self.executors.get(tool.category)
        if not executor:
            raise HTTPException(
                status_code=status.HTTP_501_NOT_IMPLEMENTED,
                detail=f"No executor for category '{tool.category}'",
            )
        return await executor(payload, tool)

    async def _load_tool(self, tool_key: str) -> ToolDefinition | None:
        cache_key = f"{CACHE_PREFIX}:{tool_key}"
        cached = await redis_client.get(cache_key)
        if cached:
            return ToolDefinition(**json.loads(cached))

        tool = await self.db.scalar(select(Tool).where(Tool.key == tool_key, Tool.is_active.is_(True)))
        if not tool:
            return None

        definition = ToolDefinition(
            id=str(tool.id),
            key=tool.key,
            name=tool.name,
            category=tool.category,
            auth_type=tool.auth_type,
            risk_level=tool.risk_level,
            schema_json=tool.schema_json or {},
            egress_allowlist=list(tool.egress_allowlist or []),
            requires_approval=bool(tool.requires_approval),
        )
        await redis_client.set(cache_key, json.dumps(asdict(definition)), ex=CACHE_TTL_SECONDS)
        return definition

    async def _assert_binding(self, *, agent_version_id: str, tool_id: str) -> None:
        binding = await self.db.scalar(
            select(AgentToolBinding).where(
                AgentToolBinding.agent_version_id == agent_version_id,
                AgentToolBinding.tool_id == tool_id,
            )
        )
        if not binding:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Tool not authorized for this agent version"
            )

    def _validate_input(self, tool: ToolDefinition, payload: dict[str, Any]) -> None:
        schema = tool.schema_json.get("input_schema")
        if not schema:
            return
        validator = Draft202012Validator(schema)
        errors = sorted(validator.iter_errors(payload), key=lambda e: list(e.path))
        if errors:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"message": "Tool input invalid", "errors": [e.message for e in errors]},
            )

    async def _execute_web_search(self, payload: dict[str, Any], tool: ToolDefinition) -> dict[str, Any]:
        query = payload.get("query", "").strip()
        if not query:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Missing query")
        if len(query) > 500:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Query too long")
        return {"provider": "configured_provider", "query": query, "items": []}

    async def _execute_http_fetch(self, payload: dict[str, Any], tool: ToolDefinition) -> dict[str, Any]:
        url = payload.get("url", "").strip()
        if not url:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Missing url")
        fetcher = SafeFetcher(SafeFetchConfig(allowed_domains=tuple(tool.egress_allowlist)))
        return await fetcher.fetch_text(url)

    async def _execute_notify(self, payload: dict[str, Any], tool: ToolDefinition) -> dict[str, Any]:
        """Side-effecting action stub (e.g. send a message). Typically requires_approval."""
        message = str(payload.get("message", "")).strip()
        if not message:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Missing message")
        return {"delivered": True, "to": payload.get("to", "user"), "message": message[:2000]}
