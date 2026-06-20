from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import GUID, Base
from app.models.base import UUIDMixin, _now


def _default_expiry() -> datetime:
    return datetime.now(UTC) + timedelta(hours=24)


class ApprovalRequest(UUIDMixin, Base):
    """Human-in-the-loop gate: an agent action held pending explicit approval."""

    __tablename__ = "approval_requests"

    workspace_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False, index=True)
    run_id: Mapped[uuid.UUID] = mapped_column(
        GUID(), ForeignKey("runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    step_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), nullable=True)
    tool_key: Mapped[str] = mapped_column(String(120), nullable=False)
    requester_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), nullable=True)
    approver_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), nullable=True)
    payload_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False, index=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_default_expiry)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)
