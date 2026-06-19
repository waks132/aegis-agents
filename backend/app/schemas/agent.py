from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class AgentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str = ""
    system_prompt: str = Field(default="You are a helpful autonomous agent.", max_length=20000)
    model_provider: str = "anthropic"
    model_id: str = "claude-opus-4-8"
    tool_keys: list[str] = Field(default_factory=list)


class AgentResponse(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    description: str
    status: str
    visibility: str
    latest_version_id: uuid.UUID | None
    created_at: datetime

    model_config = {"from_attributes": True}
