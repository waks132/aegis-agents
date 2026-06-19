from __future__ import annotations

import uuid

from pydantic import BaseModel


class ToolResponse(BaseModel):
    id: uuid.UUID
    key: str
    name: str
    description: str
    category: str
    risk_level: str
    is_active: bool

    model_config = {"from_attributes": True}
