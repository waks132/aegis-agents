from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.db import get_db
from app.models.tool import Tool
from app.models.user import User
from app.schemas.tool import ToolResponse

router = APIRouter(prefix="/tools", tags=["tools"])


@router.get("", response_model=list[ToolResponse])
async def list_tools(
    _: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[Tool]:
    rows = await db.scalars(select(Tool).where(Tool.is_active.is_(True)).order_by(Tool.name))
    return list(rows.all())
