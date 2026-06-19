from __future__ import annotations

import uuid

from sqlalchemy import JSON, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import GUID, Base
from app.models.base import TimestampMixin, UUIDMixin

DEFAULT_PLAN_LIMITS = {
    "max_agents": 5,
    "max_daily_runs": 100,
    "max_storage_mb": 1024,
    "max_team_members": 3,
    "max_daily_tool_calls": 1000,
}


class Workspace(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "workspaces"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    plan: Mapped[str] = mapped_column(String(50), default="free", nullable=False)
    plan_limits: Mapped[dict] = mapped_column(JSON, default=lambda: dict(DEFAULT_PLAN_LIMITS))
    settings: Mapped[dict] = mapped_column(JSON, default=dict)


class WorkspaceMembership(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "workspace_memberships"
    __table_args__ = (UniqueConstraint("workspace_id", "user_id", name="uq_membership"),)

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(50), nullable=False)  # owner|admin|developer|viewer|billing
