from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass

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


class PolicyService:
    def __init__(self, redis: Redis, opa_url: str | None = None):
        self.redis = redis
        self.opa_url = opa_url or settings.OPA_SIDECAR_URL.rstrip("/")

    async def evaluate(self, *, policy_path: str, input_data: dict, cache_ttl_seconds: int = 30) -> PolicyDecision:
        cache_key = self._cache_key(policy_path, input_data)
        cached = await self.redis.get(cache_key)
        if cached:
            data = json.loads(cached)
            return PolicyDecision(**data)

        url = f"{self.opa_url}/v1/data/{policy_path.replace('.', '/')}"
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                response = await client.post(url, json={"input": input_data})
                response.raise_for_status()
                raw = response.json().get("result", False)
                decision = PolicyDecision(allowed=bool(raw), reason="opa_decision", source="opa")
        except httpx.TimeoutException:
            logger.error("OPA timeout: deny by default")
            decision = PolicyDecision(allowed=False, reason="opa_timeout", source="fallback")
        except Exception as exc:
            logger.exception("OPA evaluation failed: %s", exc)
            decision = PolicyDecision(allowed=False, reason="opa_error", source="fallback")

        await self.redis.set(cache_key, json.dumps(decision.__dict__), ex=cache_ttl_seconds)
        return decision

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
