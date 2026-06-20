from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import WorkspaceContext, get_redis, get_workspace_context
from app.core.db import get_db
from app.models.approval import ApprovalRequest
from app.models.run import Run
from app.models.run_step import RunStep
from app.schemas.approval import ApprovalDecision, ApprovalResponse
from app.services.audit_service import AuditService
from app.services.policy_service import PolicyService
from app.services.tool_broker_service import ToolBrokerService

router = APIRouter(tags=["approvals"])


@router.get("/runs/{run_id}/approvals", response_model=list[ApprovalResponse])
async def list_run_approvals(
    run_id: uuid.UUID,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
) -> list[ApprovalRequest]:
    run = await db.get(Run, run_id)
    if not run or run.workspace_id != ctx.workspace.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")
    rows = await db.scalars(
        select(ApprovalRequest).where(ApprovalRequest.run_id == run_id).order_by(ApprovalRequest.created_at)
    )
    return list(rows.all())


@router.post("/approvals/{approval_id}/decide", response_model=ApprovalResponse)
async def decide_approval(
    approval_id: uuid.UUID,
    payload: ApprovalDecision,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
) -> ApprovalRequest:
    approval = await db.get(ApprovalRequest, approval_id)
    if not approval or approval.workspace_id != ctx.workspace.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Approval not found")
    if approval.status != "pending":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Already {approval.status}")

    audit = AuditService(db, workspace_id=approval.workspace_id, actor_user_id=ctx.user.id)
    approval.approver_id = ctx.user.id
    approval.decided_at = datetime.now(UTC)
    approval.reason = payload.reason

    run = await db.get(Run, approval.run_id)

    if payload.decision == "reject":
        approval.status = "rejected"
        await audit.record(
            action="approval.rejected",
            metadata={"approval_id": str(approval.id), "tool": approval.tool_key},
        )
    else:
        # Approved: execute the held action now, through the same governed broker.
        broker = ToolBrokerService(db, PolicyService(redis))
        run_agent_version_id = str(run.agent_version_id)
        policy_context = {
            "user_role": ctx.role,
            "workspace_plan": ctx.workspace.plan,
            "human_approved": True,
        }
        try:
            result = await broker.execute(
                tool_key=approval.tool_key,
                payload=approval.payload_summary,
                agent_version_id=run_agent_version_id,
                policy_context=policy_context,
            )
            approval.status = "approved"
            approval.result = result
            db.add(
                RunStep(
                    run_id=run.id,
                    step_order=10_000,  # appended after the loop's steps
                    step_type="tool",
                    input_payload={"tool_key": approval.tool_key, **approval.payload_summary},
                    output_payload=result,
                    status="completed",
                    started_at=datetime.now(UTC),
                    completed_at=datetime.now(UTC),
                )
            )
            await audit.record(
                action="approval.approved_and_executed",
                metadata={"approval_id": str(approval.id), "tool": approval.tool_key},
            )
        except HTTPException as exc:
            approval.status = "approved"
            approval.result = {"error": str(exc.detail)}
            await audit.record(
                action="approval.execution_failed",
                metadata={"approval_id": str(approval.id), "detail": str(exc.detail)},
            )

    await db.flush()

    # If no approvals remain pending for this run, close it out.
    remaining = await db.scalar(
        select(ApprovalRequest)
        .where(ApprovalRequest.run_id == run.id, ApprovalRequest.status == "pending")
        .limit(1)
    )
    if not remaining and run.status == "waiting":
        run.status = "completed"
        run.completed_at = datetime.now(UTC)
    await db.flush()

    return approval
