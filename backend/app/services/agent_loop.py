"""Autonomous agent loop: reason -> call tool -> observe -> repeat -> answer.

This is the KAIROS-Claw "brain". It mirrors the proven agent-loop pattern (model turn,
tool execution, feed results back) but routes every tool call through the governed
ToolBrokerService (policy engine + JSON-Schema validation + SSRF hardening), records each
turn in the tamper-evident audit log, enforces a per-run spend ceiling, and holds
irreversible/critical actions for human approval — closing the governance gaps left open
by ungoverned local agents.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.pricing import estimate_cost_cents
from app.core.soul import soul
from app.llm.base import LLMProvider, ToolSpec
from app.models.agent import AgentVersion
from app.models.approval import ApprovalRequest
from app.models.run import Run
from app.models.run_step import RunStep
from app.services.audit_service import AuditService
from app.services.tool_broker_service import ToolBrokerService


class AgentLoopService:
    def __init__(
        self,
        db: AsyncSession,
        broker: ToolBrokerService,
        provider: LLMProvider,
        *,
        audit: AuditService | None = None,
        max_steps: int | None = None,
        max_tool_calls: int | None = None,
        max_cost_cents: int | None = None,
    ):
        self.db = db
        self.broker = broker
        self.provider = provider
        self.audit = audit
        self.max_steps = max_steps or settings.AGENT_MAX_STEPS
        self.max_tool_calls = max_tool_calls or settings.AGENT_MAX_TOOL_CALLS
        self.max_cost_cents = max_cost_cents if max_cost_cents is not None else settings.AGENT_MAX_COST_CENTS

    async def run(
        self,
        *,
        run: Run,
        agent_version: AgentVersion,
        tools: list[ToolSpec],
        policy_context: dict[str, Any],
    ) -> dict[str, Any]:
        goal = run.input_payload.get("goal") or json.dumps(run.input_payload)
        system = soul.compose(role=agent_version.system_prompt)  # soul stays hidden; never returned
        messages: list[dict[str, Any]] = [{"role": "user", "content": goal}]

        order = 0
        tool_calls_made = 0
        total_tokens = 0
        total_cost = 0.0
        pending_approvals: list[str] = []
        final_text: str | None = None
        iterations = 0

        for iterations in range(1, self.max_steps + 1):
            resp = await self.provider.complete(system=system, messages=messages, tools=tools)

            # --- cost tracking + spend cap -------------------------------------
            in_tok = resp.usage.get("input_tokens", 0)
            out_tok = resp.usage.get("output_tokens", 0)
            total_tokens += in_tok + out_tok
            total_cost += estimate_cost_cents(settings.LLM_MODEL, in_tok, out_tok)
            run.total_tokens = int(total_tokens)
            run.total_cost_cents = int(round(total_cost))

            order += 1
            self.db.add(
                RunStep(
                    run_id=run.id,
                    step_order=order,
                    step_type="llm",
                    input_payload={"iteration": iterations},
                    output_payload={
                        "text": resp.text,
                        "tool_calls": [tc.name for tc in resp.tool_calls],
                        "usage": resp.usage,
                        "cost_cents": round(total_cost, 4),
                    },
                    status="completed",
                    started_at=datetime.now(UTC),
                    completed_at=datetime.now(UTC),
                )
            )
            await self.db.flush()
            await self._audit("agent.llm_turn", {"iteration": iterations, "cost_cents": run.total_cost_cents})

            # A negative ceiling disables the cap; 0 means "no spend allowed".
            if self.max_cost_cents >= 0 and total_cost > self.max_cost_cents:
                final_text = (
                    f"Stopped: spend ceiling reached (~{run.total_cost_cents}¢ > {self.max_cost_cents}¢)."
                )
                await self._audit(
                    "agent.guardrail_tripped", {"reason": "max_cost", "cost_cents": run.total_cost_cents}
                )
                return self._result(
                    final_text, iterations, tool_calls_made, total_tokens, total_cost,
                    pending_approvals, capped=True,
                )

            if not resp.wants_tools:
                final_text = resp.text or ""
                break

            messages.append({"role": "assistant", "content": resp.text, "tool_calls": resp.tool_calls})

            for tc in resp.tool_calls:
                if tool_calls_made >= self.max_tool_calls:
                    final_text = "Stopped: reached the maximum number of tool calls (guardrail)."
                    await self._audit("agent.guardrail_tripped", {"reason": "max_tool_calls"})
                    return self._result(
                        final_text, iterations, tool_calls_made, total_tokens, total_cost,
                        pending_approvals, capped=True,
                    )

                order += 1
                tool_calls_made += 1
                step = RunStep(
                    run_id=run.id,
                    step_order=order,
                    step_type="tool",
                    input_payload={"tool_key": tc.name, **tc.arguments},
                    status="running",
                    started_at=datetime.now(UTC),
                )
                self.db.add(step)
                await self.db.flush()

                observation = await self._handle_tool_call(
                    run=run, step=step, tc=tc, agent_version=agent_version,
                    policy_context=policy_context, pending_approvals=pending_approvals,
                )
                messages.append(
                    {"role": "tool", "tool_call_id": tc.id, "name": tc.name, "content": observation}
                )

        if final_text is None:
            final_text = "Reached the maximum number of reasoning steps without a final answer."
            await self._audit("agent.guardrail_tripped", {"reason": "max_steps"})

        return self._result(
            final_text, iterations, tool_calls_made, total_tokens, total_cost,
            pending_approvals, capped=False,
        )

    async def _handle_tool_call(
        self, *, run: Run, step: RunStep, tc, agent_version: AgentVersion,
        policy_context: dict[str, Any], pending_approvals: list[str],
    ) -> str:
        """Execute a tool, OR hold it for human approval. Returns the observation text."""
        try:
            if await self.broker.requires_approval(tc.name):
                approval = ApprovalRequest(
                    workspace_id=run.workspace_id,
                    run_id=run.id,
                    step_id=step.id,
                    tool_key=tc.name,
                    requester_id=run.triggered_by,
                    payload_summary=dict(tc.arguments),
                    status="pending",
                )
                self.db.add(approval)
                await self.db.flush()
                step.status = "waiting"
                step.output_payload = {"approval_id": str(approval.id), "status": "pending_approval"}
                pending_approvals.append(str(approval.id))
                await self._audit(
                    "agent.approval_requested", {"tool": tc.name, "approval_id": str(approval.id)}
                )
                return (
                    f"BLOCKED: '{tc.name}' requires human approval "
                    f"(approval_id={approval.id}). Not executed."
                )

            result = await self.broker.execute(
                tool_key=tc.name,
                payload=tc.arguments,
                agent_version_id=str(agent_version.id),
                policy_context=policy_context,
            )
            step.status = "completed"
            step.output_payload = result
            await self._audit("agent.tool_executed", {"tool": tc.name})
            return json.dumps(result)
        except HTTPException as exc:
            step.status = "failed"
            step.error_message = str(exc.detail)[:2000]
            await self._audit("agent.tool_blocked", {"tool": tc.name, "detail": str(exc.detail)})
            return f"ERROR ({exc.status_code}): {exc.detail}"
        finally:
            step.completed_at = datetime.now(UTC)
            if step.started_at:
                step.latency_ms = int((step.completed_at - step.started_at).total_seconds() * 1000)
            await self.db.flush()

    def _result(
        self, answer: str, iterations: int, tool_calls: int, total_tokens: float,
        total_cost: float, pending_approvals: list[str], *, capped: bool,
    ) -> dict[str, Any]:
        return {
            "answer": answer,
            "iterations": iterations,
            "tool_calls": tool_calls,
            "total_tokens": int(total_tokens),
            "total_cost_cents": round(total_cost, 4),
            "pending_approvals": pending_approvals,
            "capped": capped,
            "soul_fingerprint": soul.fingerprint(),
        }

    async def _audit(self, action: str, metadata: dict) -> None:
        if self.audit:
            await self.audit.record(action=action, metadata=metadata)
