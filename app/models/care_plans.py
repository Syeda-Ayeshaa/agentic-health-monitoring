from datetime import date, datetime, time
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class MedicationInstruction(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    medication_name: str = Field(min_length=1, max_length=160)
    strength: str | None = Field(default=None, max_length=100)
    dose: str | None = Field(default=None, max_length=100)
    route: str | None = Field(default=None, max_length=100)
    schedule: str | None = Field(default=None, max_length=240)
    duration: str | None = Field(default=None, max_length=160)
    reminder_schedule: "RecurringReminderSchedule | None" = None
    unresolved_fields: list[str] = Field(default_factory=list, max_length=26)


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
    schedule_spec: "RecurringReminderSchedule | None" = None
    unresolved_fields: list[str] = Field(default_factory=list, max_length=20)


class RecurringReminderSchedule(BaseModel):
    """Clinician-confirmed local reminder times; never inferred from free text."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    frequency: Literal["daily", "weekly"]
    local_times: list[str] = Field(min_length=1, max_length=8)
    timezone: str = Field(min_length=1, max_length=80)
    weekdays: list[int] = Field(default_factory=list, max_length=7)
    start_date: date | None = None
    end_date: date | None = None
    quiet_hours_start: str | None = None
    quiet_hours_end: str | None = None

    @field_validator("timezone")
    @classmethod
    def timezone_must_exist(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("timezone must be a valid IANA timezone") from exc
        return value

    @field_validator("local_times")
    @classmethod
    def local_times_must_be_hhmm(cls, values: list[str]) -> list[str]:
        parsed = []
        for value in values:
            try:
                parsed.append(time.fromisoformat(value))
            except ValueError as exc:
                raise ValueError("local_times must use HH:MM") from exc
            if len(value) != 5:
                raise ValueError("local_times must use HH:MM")
        if len(set(parsed)) != len(parsed):
            raise ValueError("local_times cannot contain duplicates")
        return values

    @field_validator("weekdays")
    @classmethod
    def weekdays_must_be_unique_weekdays(cls, values: list[int]) -> list[int]:
        if any(value < 0 or value > 6 for value in values) or len(set(values)) != len(values):
            raise ValueError("weekdays must be unique values from 0 through 6")
        return values

    @field_validator("quiet_hours_start", "quiet_hours_end")
    @classmethod
    def quiet_time_must_be_hhmm(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                time.fromisoformat(value)
            except ValueError as exc:
                raise ValueError("quiet-hour values must use HH:MM") from exc
            if len(value) != 5:
                raise ValueError("quiet-hour values must use HH:MM")
        return value

    @model_validator(mode="after")
    def validate_recurrence(self):
        if self.frequency == "weekly" and not self.weekdays:
            raise ValueError("weekly schedules require at least one weekday")
        if self.frequency == "daily" and self.weekdays:
            raise ValueError("daily schedules cannot specify weekdays")
        if (self.quiet_hours_start is None) != (self.quiet_hours_end is None):
            raise ValueError("provide both quiet-hour boundaries")
        if self.quiet_hours_start == self.quiet_hours_end and self.quiet_hours_start is not None:
            raise ValueError("quiet hours cannot have identical start and end times")
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date must not precede start_date")
        return self


class CarePlanContent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    medications: list[MedicationInstruction] = Field(default_factory=list, max_length=50)
    monitoring_goals: list[MonitoringGoal] = Field(default_factory=list, max_length=50)
    reminders: list[ReminderInstruction] = Field(default_factory=list, max_length=50)
    review_window: str | None = Field(default=None, max_length=240)
    prerequisites: list[str] = Field(default_factory=list, max_length=50)
    unresolved_fields: list[str] = Field(default_factory=list, max_length=1000)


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
