from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: Literal["ok", "ready", "not_ready"]
    dependencies: dict[str, str] = Field(default_factory=dict)
