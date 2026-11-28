from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class MedicationInstruction(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    medication_name: str = Field(min_length=1, max_length=160)
    strength: str | None = Field(default=None, max_length=100)
    dose: str | None = Field(default=None, max_length=100)
    route: str | None = Field(default=None, max_length=100)
    schedule: str | None = Field(default=None, max_length=240)
    duration: str | None = Field(default=None, max_length=160)
    unresolved_fields: list[str] = Field(default_factory=list, max_length=20)


class MonitoringGoal(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    target: str | None = Field(default=None, max_length=240)
    schedule: str | None = Field(default=None, max_length=240)
    unresolved_fields: list[str] = Field(default_factory=list, max_length=20)


class ReminderInstruction(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    instruction: str = Field(min_length=1, max_length=500)
    schedule: str | None = Field(default=None, max_length=240)
    unresolved_fields: list[str] = Field(default_factory=list, max_length=20)


class CarePlanContent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    medications: list[MedicationInstruction] = Field(default_factory=list, max_length=50)
    monitoring_goals: list[MonitoringGoal] = Field(default_factory=list, max_length=50)
    reminders: list[ReminderInstruction] = Field(default_factory=list, max_length=50)
    review_window: str | None = Field(default=None, max_length=240)
    prerequisites: list[str] = Field(default_factory=list, max_length=50)
    unresolved_fields: list[str] = Field(default_factory=list, max_length=50)


class CarePlanCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: str = Field(min_length=1, max_length=160)
    author_ref: str | None = Field(default=None, min_length=1, max_length=128)
    content: CarePlanContent = Field(default_factory=CarePlanContent)


class CarePlanDraftUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=160)
    content: CarePlanContent | None = None

    @model_validator(mode="after")
    def require_a_change(self):
        if self.title is None and self.content is None:
            raise ValueError("Provide a title or content update")
        return self


class CarePlanVersionCreate(CarePlanCreate):
    expected_latest_version: int = Field(ge=1)


class CarePlanApproval(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    version_number: int = Field(ge=1)
    expected_active_version: int = Field(ge=0)
    approved_by: str = Field(min_length=1, max_length=128)
    effective_at: datetime | None = None

    @field_validator("effective_at")
    @classmethod
    def effective_at_must_be_timezone_aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("effective_at must include a timezone offset")
        return value


class CarePlanVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    care_plan_id: UUID
    version_number: int
    status: Literal["draft", "approved", "superseded"]
    title: str
    content: CarePlanContent
    source: str
    author_ref: str | None
    created_at: datetime
    approved_by: str | None
    approved_at: datetime | None
    effective_at: datetime | None
    effective_until: datetime | None


class CarePlanResponse(BaseModel):
    id: UUID
    episode_id: UUID
    versions: list[CarePlanVersionResponse]


class CarePlanListItem(BaseModel):
    id: UUID
    episode_id: UUID
    latest_version: CarePlanVersionResponse
