from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator


class EpisodeCreate(BaseModel):
    patient_id: UUID
    opened_at: datetime | None = None

    @field_validator("opened_at")
    @classmethod
    def opened_at_must_be_timezone_aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("opened_at must include a timezone offset")
        return value


class EpisodeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_id: UUID
    status: str
    opened_at: datetime
    closed_at: datetime | None
    version: int
    created_at: datetime
