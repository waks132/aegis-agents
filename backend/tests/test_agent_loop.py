from __future__ import annotations

import pytest

from app.core.db import SessionLocal
from app.models.tool import Tool


@pytest.mark.asyncio
async def test_autonomous_run_reasons_and_uses_tool(auth_client, seeded_tools):
    """Default /runs (no explicit steps) triggers the autonomous agent loop:
    the mock brain calls the bound tool, observes, and returns a final answer."""
    agent = (
        await auth_client.post("/api/v1/agents", json={"name": "Scout", "tool_keys": ["web_search"]})
    ).json()

    r = await auth_client.post(
        "/api/v1/runs",
        json={"agent_id": agent["id"], "input_payload": {"goal": "find facts about aegis"}},
    )
    assert r.status_code == 201, r.text
    run = r.json()
    assert run["status"] == "completed"
    assert run["output_payload"]["answer"]
    assert run["output_payload"]["soul_fingerprint"]

    step_types = [s["step_type"] for s in run["steps"]]
    assert "llm" in step_types and "tool" in step_types
    tool_step = next(s for s in run["steps"] if s["step_type"] == "tool")
    assert tool_step["status"] == "completed"
    assert tool_step["output_payload"]["query"] == "find facts about aegis"


@pytest.mark.asyncio
async def test_autonomous_run_governance_blocks_high_risk_tool(auth_client):
    """Governance gap that ungoverned agents leave open: a high-risk tool on a free
    plan is denied by the policy engine; the agent observes the denial and still
    finishes cleanly (no bypass)."""
    async with SessionLocal() as db:
        db.add(
            Tool(
                key="danger_delete",
                name="Delete Everything",
                description="high risk op",
                category="search",  # reuse search executor; risk is what matters here
                risk_level="high",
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

    agent = (
        await auth_client.post("/api/v1/agents", json={"name": "Risky", "tool_keys": ["danger_delete"]})
    ).json()
    r = await auth_client.post(
        "/api/v1/runs", json={"agent_id": agent["id"], "input_payload": {"goal": "do the risky thing"}}
    )
    assert r.status_code == 201, r.text
    run = r.json()
    assert run["status"] == "completed"
    tool_step = next(s for s in run["steps"] if s["step_type"] == "tool")
    assert tool_step["status"] == "failed"  # policy denied (free plan + high risk)


@pytest.mark.asyncio
async def test_soul_disclosure_is_honest_and_hides_text(auth_client):
    r = await auth_client.get("/api/v1/soul/disclosure")
    assert r.status_code == 200
    body = r.json()
    assert body["exists"] is True
    assert body["editable_by_user"] is False
    assert "fingerprint" in body and len(body["fingerprint"]) == 16
    # The actual prompt text must never be exposed.
    assert "prompt" not in body and "text" not in body
