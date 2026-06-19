from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class StepPlan(BaseModel):
    type: str = Field(examples=["tool"])
    input: dict[str, Any] = Field(default_factory=dict)


class RunCreate(BaseModel):
    agent_id: uuid.UUID
    input_payload: dict[str, Any] = Field(default_factory=dict)
    steps: list[StepPlan] = Field(default_factory=list)


class RunStepResponse(BaseModel):
    id: uuid.UUID
    step_order: int
    step_type: str
    status: str
    output_payload: dict[str, Any] | None
    latency_ms: int | None
    error_message: str | None

    model_config = {"from_attributes": True}


class RunResponse(BaseModel):
    id: uuid.UUID
    agent_id: uuid.UUID
    status: str
    input_payload: dict[str, Any]
    output_payload: dict[str, Any] | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class RunDetailResponse(RunResponse):
    steps: list[RunStepResponse] = Field(default_factory=list)
