from __future__ import annotations

import fakeredis.aioredis as fakeredis
import pytest

from app.services.policy_service import PolicyService, _evaluate_builtin


def test_builtin_free_plan_allows_low_risk():
    assert _evaluate_builtin(
        {"user": {"role": "developer"}, "tool": {"risk_level": "low"}, "workspace": {"plan": "free"}}
    )


def test_builtin_free_plan_denies_high_risk():
    assert not _evaluate_builtin(
        {"user": {"role": "admin"}, "tool": {"risk_level": "high"}, "workspace": {"plan": "free"}}
    )


def test_builtin_critical_requires_human_approval():
    base = {"user": {"role": "owner"}, "tool": {"risk_level": "critical"}, "workspace": {"plan": "enterprise"}}
    assert not _evaluate_builtin({**base, "approval": {"human_approved": False}})
    assert _evaluate_builtin({**base, "approval": {"human_approved": True}})


def test_builtin_viewer_denied():
    assert not _evaluate_builtin(
        {"user": {"role": "viewer"}, "tool": {"risk_level": "low"}, "workspace": {"plan": "pro"}}
    )


@pytest.mark.asyncio
async def test_policy_service_authorize_raises_on_deny():
    redis = fakeredis.FakeRedis(decode_responses=True)
    policy = PolicyService(redis, opa_url="")
    # high risk on free plan -> denied
    with pytest.raises(Exception):
        await policy.authorize_tool_execution(
            user_role="admin",
            tool_risk_level="high",
            tool_key="x",
            workspace_plan="free",
        )
