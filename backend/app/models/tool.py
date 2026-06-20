from __future__ import annotations

from sqlalchemy import JSON, Boolean, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDMixin


class Tool(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "tools"

    key: Mapped[str] = mapped_column(String(120), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False)  # search|http|...
    auth_type: Mapped[str] = mapped_column(String(50), default="none", nullable=False)
    risk_level: Mapped[str] = mapped_column(String(20), default="medium", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # When true, the autonomous loop will NOT auto-execute this tool; it raises a
    # human-in-the-loop approval request instead (irreversible / money / side effects).
    requires_approval: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    schema_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    egress_allowlist: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
