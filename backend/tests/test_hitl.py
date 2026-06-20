from __future__ import annotations

import pytest

import app.core.config as cfg
from app.core.db import SessionLocal
from app.models.tool import Tool


async def _seed_send_message():
    async with SessionLocal() as db:
        db.add(
            Tool(
                key="send_message",
                name="Send Message",
                description="side-effecting",
                category="notify",
                risk_level="low",
                requires_approval=True,
                schema_json={
                    "input_schema": {
                        "type": "object",
                        "properties": {"to": {"type": "string"}, "message": {"type": "string"}},
                        "required": ["message"],
                    }
                },
                egress_allowlist=[],
            )
        )
        await db.commit()


@pytest.mark.asyncio
async def test_human_in_the_loop_gate(auth_client):
    await _seed_send_message()
    agent = (
        await auth_client.post("/api/v1/agents", json={"name": "Messenger", "tool_keys": ["send_message"]})
    ).json()

    # Autonomous run: the agent tries to send a message -> held for approval, run waits.
    run = (
        await auth_client.post(
            "/api/v1/runs", json={"agent_id": agent["id"], "input_payload": {"goal": "say hello"}}
        )
    ).json()
    assert run["status"] == "waiting", run
    assert len(run["output_payload"]["pending_approvals"]) == 1
    waiting_step = next(s for s in run["steps"] if s["step_type"] == "tool")
    assert waiting_step["status"] == "waiting"

    # The action was NOT executed yet.
    approvals = (await auth_client.get(f"/api/v1/runs/{run['id']}/approvals")).json()
    assert len(approvals) == 1 and approvals[0]["status"] == "pending"
    approval_id = approvals[0]["id"]

    # Approve -> the held action executes through the governed broker.
    decided = (
        await auth_client.post(
            f"/api/v1/approvals/{approval_id}/decide", json={"decision": "approve"}
        )
    ).json()
    assert decided["status"] == "approved"
    assert decided["result"]["delivered"] is True

    # Run is now closed out.
    refreshed = (await auth_client.get(f"/api/v1/runs/{run['id']}")).json()
    assert refreshed["status"] == "completed"


@pytest.mark.asyncio
async def test_reject_keeps_action_unexecuted(auth_client):
    await _seed_send_message()
    agent = (
        await auth_client.post("/api/v1/agents", json={"name": "Messenger2", "tool_keys": ["send_message"]})
    ).json()
    run = (
        await auth_client.post(
            "/api/v1/runs", json={"agent_id": agent["id"], "input_payload": {"goal": "say hi"}}
        )
    ).json()
    approval_id = run["output_payload"]["pending_approvals"][0]

    decided = (
        await auth_client.post(
            f"/api/v1/approvals/{approval_id}/decide", json={"decision": "reject", "reason": "no"}
        )
    ).json()
    assert decided["status"] == "rejected"
    assert decided["result"] is None  # never executed


@pytest.mark.asyncio
async def test_spend_cap_aborts_run(auth_client, seeded_tools, monkeypatch):
    # Force a non-zero token price and a zero ceiling so the first turn trips the cap.
    monkeypatch.setattr(cfg.settings, "AGENT_MAX_COST_CENTS", 0)
    monkeypatch.setattr(cfg.settings, "LLM_MODEL", "claude-opus-4-8")

    agent = (
        await auth_client.post("/api/v1/agents", json={"name": "Spender", "tool_keys": ["web_search"]})
    ).json()
    run = (
        await auth_client.post(
            "/api/v1/runs", json={"agent_id": agent["id"], "input_payload": {"goal": "spend"}}
        )
    ).json()
    assert run["status"] == "completed"
    assert run["output_payload"]["capped"] is True
    assert "spend ceiling" in run["output_payload"]["answer"].lower()
    assert run["output_payload"]["tool_calls"] == 0
