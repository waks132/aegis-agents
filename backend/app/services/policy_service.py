from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import asdict, dataclass

import httpx
from fastapi import HTTPException, status
from redis.asyncio import Redis

from app.core.config import settings

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class PolicyDecision:
    allowed: bool
    reason: str
    source: str


# Mirror of infra/aegis_agent.rego, used when no OPA sidecar is configured.
# Keeping both in sync gives identical decisions whether OPA is deployed or not.
def _evaluate_builtin(input_data: dict) -> bool:
    user = input_data.get("user", {})
    tool = input_data.get("tool", {})
    workspace = input_data.get("workspace", {})
    approval = input_data.get("approval", {})

    role = user.get("role")
    risk = tool.get("risk_level")
    plan = workspace.get("plan")

    # blocked_tool: critical tools require explicit human approval
    if risk == "critical" and not approval.get("human_approved", False):
        return False

    # role_can_use_tool
    if role in {"owner", "admin", "developer"} and risk in {"low", "medium"}:
        role_ok = True
    elif role in {"owner", "admin"} and risk == "high":
        role_ok = True
    elif role in {"owner", "admin"} and risk == "critical" and approval.get("human_approved"):
        role_ok = True
    else:
        role_ok = False

    # workspace_plan_allows
    if plan in {"pro", "enterprise"}:
        plan_ok = True
    elif plan in {"free", "starter"} and risk == "low":
        plan_ok = True
    else:
        plan_ok = False

    return role_ok and plan_ok


class PolicyService:
    """ABAC/RBAC authorization. Uses an OPA sidecar when configured, otherwise a
    built-in evaluator equivalent to the bundled Rego policy. Deny-by-default."""

    def __init__(self, redis: Redis, opa_url: str | None = None):
        configured = opa_url if opa_url is not None else settings.OPA_SIDECAR_URL
        self.opa_url = configured.rstrip("/") if configured else ""
        self.redis = redis

    async def evaluate(
        self, *, policy_path: str, input_data: dict, cache_ttl_seconds: int = 30
    ) -> PolicyDecision:
        cache_key = self._cache_key(policy_path, input_data)
        cached = await self.redis.get(cache_key)
        if cached:
            return PolicyDecision(**json.loads(cached))

        if not self.opa_url:
            decision = PolicyDecision(
                allowed=_evaluate_builtin(input_data), reason="builtin", source="builtin"
            )
        else:
            decision = await self._evaluate_opa(policy_path, input_data)

        await self.redis.set(cache_key, json.dumps(asdict(decision)), ex=cache_ttl_seconds)
        return decision

    async def _evaluate_opa(self, policy_path: str, input_data: dict) -> PolicyDecision:
        url = f"{self.opa_url}/v1/data/{policy_path.replace('.', '/')}"
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                response = await client.post(url, json={"input": input_data})
                response.raise_for_status()
                raw = response.json().get("result", False)
                return PolicyDecision(allowed=bool(raw), reason="opa_decision", source="opa")
        except httpx.TimeoutException:
            logger.error("OPA timeout: deny by default")
            return PolicyDecision(allowed=False, reason="opa_timeout", source="fallback")
        except Exception as exc:  # noqa: BLE001
            logger.exception("OPA evaluation failed: %s", exc)
            return PolicyDecision(allowed=False, reason="opa_error", source="fallback")

    async def authorize_tool_execution(
        self,
        *,
        user_role: str,
        tool_risk_level: str,
        tool_key: str,
        workspace_plan: str,
        human_approved: bool = False,
    ) -> None:
        decision = await self.evaluate(
            policy_path="aegis.agent.allow",
            input_data={
                "user": {"role": user_role},
                "tool": {"risk_level": tool_risk_level, "key": tool_key},
                "workspace": {"plan": workspace_plan},
                "approval": {"human_approved": human_approved},
            },
        )
        if not decision.allowed:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Policy denied tool execution")

    def _cache_key(self, policy_path: str, input_data: dict) -> str:
        digest = hashlib.sha256(json.dumps(input_data, sort_keys=True).encode("utf-8")).hexdigest()
        return f"policy:{policy_path}:{digest}"
