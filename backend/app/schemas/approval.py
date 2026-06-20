from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ApprovalResponse(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID
    tool_key: str
    payload_summary: dict[str, Any]
    status: str
    reason: str | None
    result: dict[str, Any] | None
    expires_at: datetime
    decided_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class ApprovalDecision(BaseModel):
    decision: Literal["approve", "reject"]
    reason: str | None = Field(default=None, max_length=2000)
