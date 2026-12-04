from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class EpisodeCreate(BaseModel):
    patient_id: UUID
    opened_at: datetime | None = None

    @field_validator("opened_at")
    @classmethod
    def opened_at_must_be_timezone_aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("opened_at must include a timezone offset")
        return value


class EpisodeClose(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    outcome: str = Field(min_length=1, max_length=1000)
    recorded_by: str = Field(min_length=1, max_length=160)


class EpisodeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_id: UUID
    status: str
    opened_at: datetime
    closed_at: datetime | None
    closure_outcome: str | None
    version: int
    created_at: datetime
