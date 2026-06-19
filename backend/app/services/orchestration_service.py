from __future__ import annotations

import asyncio
import random
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.run import Run
from app.models.run_step import RunStep
from app.services.circuit_breaker import RedisCircuitBreaker
from app.services.tool_broker_service import ToolBrokerService

MAX_RETRY = 3
BASE_DELAY_SECONDS = 0.5
TIMEOUT_SECONDS = 30.0
RETRYABLE_STATUS_CODES = {408, 409, 423, 425, 429, 500, 502, 503, 504}


class OrchestrationService:
    """Resilient step executor: bounded retries with exponential backoff + jitter,
    per-tool circuit breaker, timeouts, and non-retryable error short-circuiting."""

    def __init__(self, db: AsyncSession, tool_broker: ToolBrokerService):
        self.db = db
        self.tool_broker = tool_broker

    async def plan_and_start(self, *, run: Run, steps_plan: list[dict[str, Any]]) -> Run:
        existing = await self.db.scalar(select(Run).where(Run.id == run.id))
        if not existing:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")
        if existing.status not in {"queued", "planning"}:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Run already started")

        run.status = "planning"
        await self.db.flush()

        for idx, step_def in enumerate(steps_plan, start=1):
            step = RunStep(
                run_id=run.id,
                step_order=idx,
                step_type=step_def["type"],
                input_payload=step_def.get("input", {}),
                status="queued",
            )
            self.db.add(step)

        run.status = "running"
        run.started_at = datetime.now(UTC)
        await self.db.flush()
        return run

    async def execute_step_with_resilience(
        self,
        *,
        step: RunStep,
        agent_version_id: str,
        policy_context: dict[str, Any],
        breaker: RedisCircuitBreaker,
    ) -> dict[str, Any]:
        tool_key = step.input_payload.get("tool_key", "unknown")

        for attempt in range(1, MAX_RETRY + 1):
            if not await breaker.allow_request():
                await self._fail_step(step, f"Circuit breaker open for {tool_key}")
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Tool temporarily unavailable"
                )

            try:
                step.status = "running"
                step.started_at = datetime.now(UTC)
                await self.db.flush()

                result = await asyncio.wait_for(
                    self.tool_broker.execute(
                        tool_key=tool_key,
                        payload=step.input_payload,
                        agent_version_id=agent_version_id,
                        policy_context=policy_context,
                    ),
                    timeout=TIMEOUT_SECONDS,
                )

                step.output_payload = result
                step.status = "completed"
                step.completed_at = datetime.now(UTC)
                step.latency_ms = int((step.completed_at - step.started_at).total_seconds() * 1000)
                await breaker.record_success()
                await self.db.flush()
                return result

            except TimeoutError:
                await breaker.record_failure()
                if attempt == MAX_RETRY:
                    await self._fail_step(step, "Timeout after max retries")
                    raise HTTPException(
                        status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail="Step timeout"
                    ) from None
                await asyncio.sleep(self._backoff(attempt))

            except HTTPException as exc:
                if exc.status_code not in RETRYABLE_STATUS_CODES:
                    await self._fail_step(step, str(exc.detail))
                    raise
                await breaker.record_failure()
                if attempt == MAX_RETRY:
                    await self._fail_step(step, str(exc.detail))
                    raise
                await asyncio.sleep(self._backoff(attempt))

            except Exception as exc:  # noqa: BLE001
                await breaker.record_failure()
                if attempt == MAX_RETRY:
                    await self._fail_step(step, str(exc))
                    raise HTTPException(
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Step execution failed"
                    ) from exc
                await asyncio.sleep(self._backoff(attempt))

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Unexpected orchestration failure"
        )

    async def _fail_step(self, step: RunStep, message: str) -> None:
        step.status = "failed"
        step.error_message = message[:2000]
        step.completed_at = datetime.now(UTC)
        if step.started_at:
            step.latency_ms = int((step.completed_at - step.started_at).total_seconds() * 1000)
        await self.db.flush()

    def _backoff(self, attempt: int) -> float:
        jitter = random.uniform(0, 0.25)
        return BASE_DELAY_SECONDS * (2 ** (attempt - 1)) + jitter
