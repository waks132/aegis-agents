from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_end_to_end_agent_run(auth_client, seeded_tools):
    # Tools are visible.
    r = await auth_client.get("/api/v1/tools")
    assert r.status_code == 200
    assert any(t["key"] == "web_search" for t in r.json())

    # Create an agent bound to the low-risk search tool.
    r = await auth_client.post(
        "/api/v1/agents",
        json={"name": "Researcher", "tool_keys": ["web_search"]},
    )
    assert r.status_code == 201, r.text
    agent = r.json()

    # Run it with one tool step.
    r = await auth_client.post(
        "/api/v1/runs",
        json={
            "agent_id": agent["id"],
            "input_payload": {"goal": "find info"},
            "steps": [{"type": "tool", "input": {"tool_key": "web_search", "query": "aegis"}}],
        },
    )
    assert r.status_code == 201, r.text
    run = r.json()
    assert run["status"] == "completed"
    assert run["steps"][0]["status"] == "completed"
    assert run["steps"][0]["output_payload"]["query"] == "aegis"


@pytest.mark.asyncio
async def test_unknown_tool_key_rejected(auth_client):
    r = await auth_client.post(
        "/api/v1/agents", json={"name": "Bad", "tool_keys": ["does_not_exist"]}
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_requires_auth(client):
    # Missing bearer credentials -> 401 Unauthorized.
    assert (await client.get("/api/v1/agents")).status_code == 401
