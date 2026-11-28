from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

ObservationType = Literal["glucose", "insulin_delivery", "meal"]


class ObservationInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    source_event_id: str = Field(min_length=1, max_length=200)
    observation_type: ObservationType
    observed_at: datetime
    value: float = Field(gt=0, allow_inf_nan=False)
    unit: str = Field(min_length=1, max_length=32)

    @field_validator("observed_at")
    @classmethod
    def observed_at_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("observed_at must include a timezone offset")
        return value


class ObservationBatch(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    source: str = Field(min_length=1, max_length=100)
    observations: list[ObservationInput] = Field(min_length=1, max_length=1000)


class ObservationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_id: UUID
    episode_id: UUID
    source: str
    source_event_id: str
    observation_type: ObservationType
    observed_at: datetime
    received_at: datetime
    value: float
    unit: str


class ObservationBatchResponse(BaseModel):
    created_count: int
    duplicate_count: int
    observations: list[ObservationResponse]
