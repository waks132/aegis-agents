from __future__ import annotations

import hashlib
import re
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import WorkspaceContext, get_workspace_context
from app.core.db import get_db
from app.models.agent import Agent, AgentToolBinding, AgentVersion
from app.models.tool import Tool
from app.schemas.agent import AgentCreate, AgentResponse

router = APIRouter(prefix="/agents", tags=["agents"])

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify(value: str) -> str:
    return _SLUG_RE.sub("-", value.lower()).strip("-") or "agent"


@router.post("", response_model=AgentResponse, status_code=status.HTTP_201_CREATED)
async def create_agent(
    payload: AgentCreate,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
) -> Agent:
    agent = Agent(
        workspace_id=ctx.workspace.id,
        owner_id=ctx.user.id,
        name=payload.name,
        slug=f"{_slugify(payload.name)}-{uuid.uuid4().hex[:6]}",
        description=payload.description,
    )
    db.add(agent)
    await db.flush()

    checksum = hashlib.sha256(
        f"{payload.model_provider}{payload.model_id}{payload.system_prompt}".encode()
    ).hexdigest()
    version = AgentVersion(
        agent_id=agent.id,
        version_number=1,
        model_provider=payload.model_provider,
        model_id=payload.model_id,
        system_prompt=payload.system_prompt,
        checksum=checksum,
        created_by=ctx.user.id,
    )
    db.add(version)
    await db.flush()

    if payload.tool_keys:
        tools = (await db.scalars(select(Tool).where(Tool.key.in_(payload.tool_keys)))).all()
        missing = set(payload.tool_keys) - {t.key for t in tools}
        if missing:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Unknown tool keys: {sorted(missing)}",
            )
        for tool in tools:
            db.add(AgentToolBinding(agent_version_id=version.id, tool_id=tool.id))

    agent.latest_version_id = version.id
    await db.flush()
    return agent


@router.get("", response_model=list[AgentResponse])
async def list_agents(
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
) -> list[Agent]:
    rows = await db.scalars(
        select(Agent).where(Agent.workspace_id == ctx.workspace.id).order_by(Agent.created_at.desc())
    )
    return list(rows.all())


@router.get("/{agent_id}", response_model=AgentResponse)
async def get_agent(
    agent_id: uuid.UUID,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: AsyncSession = Depends(get_db),
) -> Agent:
    agent = await db.get(Agent, agent_id)
    if not agent or agent.workspace_id != ctx.workspace.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
    return agent
