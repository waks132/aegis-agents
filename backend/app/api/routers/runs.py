from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import WorkspaceContext, get_redis, get_workspace_context
from app.core.db import get_db
from app.models.agent import Agent
from app.models.run import Run
from app.models.run_step import RunStep
from app.schemas.run import RunCreate, RunDetailResponse, RunResponse, RunStepResponse
from app.services.circuit_breaker import RedisCircuitBreaker
from app.services.orchestration_service import OrchestrationService
from app.services.policy_service import PolicyService
from app.services.tool_broker_service import ToolBrokerService

router = APIRouter(prefix="/runs", tags=["runs"])


@router.post("", response_model=RunDetailResponse, status_code=status.HTTP_201_CREATED)
async def create_run(
    payload: RunCreate,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
) -> RunDetailResponse:
    agent = await db.get(Agent, payload.agent_id)
    if not agent or agent.workspace_id != ctx.workspace.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
    if not agent.latest_version_id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Agent has no published version")

    run = Run(
        workspace_id=ctx.workspace.id,
        agent_id=agent.id,
        agent_version_id=agent.latest_version_id,
        triggered_by=ctx.user.id,
        trigger_type="manual",
        input_payload=payload.input_payload,
        status="queued",
    )
    db.add(run)
    await db.flush()

    policy = PolicyService(redis)
    broker = ToolBrokerService(db, policy)
    orchestrator = OrchestrationService(db, broker)

    steps_plan = [s.model_dump() for s in payload.steps]
    await orchestrator.plan_and_start(run=run, steps_plan=steps_plan)

    policy_context = {"user_role": ctx.role, "workspace_plan": ctx.workspace.plan}
    steps = (
        await db.scalars(select(RunStep).where(RunStep.run_id == run.id).order_by(RunStep.step_order))
    ).all()

    last_output: dict | None = None
    failed = False
    for step in steps:
        breaker = RedisCircuitBreaker(redis, name=step.input_payload.get("tool_key", "unknown"))
        try:
            last_output = await orchestrator.execute_step_with_resilience(
                step=step,
                agent_version_id=str(agent.latest_version_id),
                policy_context=policy_context,
                breaker=breaker,
            )
        except HTTPException:
            failed = True
            break

    run.status = "failed" if failed else "completed"
    run.output_payload = last_output
    run.completed_at = datetime.now(UTC)
    await db.flush()

    return await _serialize_run(db, run)


@router.get("", response_model=list[RunResponse])
async def list_runs(
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
) -> list[Run]:
    rows = await db.scalars(
        select(Run).where(Run.workspace_id == ctx.workspace.id).order_by(Run.created_at.desc()).limit(100)
    )
    return list(rows.all())


@router.get("/{run_id}", response_model=RunDetailResponse)
async def get_run(
    run_id: uuid.UUID,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
) -> RunDetailResponse:
    run = await db.get(Run, run_id)
    if not run or run.workspace_id != ctx.workspace.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")
    return await _serialize_run(db, run)


async def _serialize_run(db: AsyncSession, run: Run) -> RunDetailResponse:
    steps = (
        await db.scalars(select(RunStep).where(RunStep.run_id == run.id).order_by(RunStep.step_order))
    ).all()
    detail = RunDetailResponse.model_validate(run)
    detail.steps = [RunStepResponse.model_validate(s) for s in steps]
    return detail
